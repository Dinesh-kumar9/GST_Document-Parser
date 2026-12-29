"""The SQLite database."""

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from gstcheck.checks import duplicate_key
from gstcheck.gstr2b import Bill, Statement, entries_from_json, entries_json
from gstcheck.models import CheckResult, Decision, Invoice, ReadResult, Status, Suggestion

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL UNIQUE,
    gstins  TEXT NOT NULL              -- JSON list: one client can have several
);

CREATE TABLE IF NOT EXISTS invoices (
    id              INTEGER PRIMARY KEY,
    client_id       INTEGER NOT NULL REFERENCES clients(id),
    filename        TEXT NOT NULL,
    file_hash       TEXT NOT NULL,
    content         BLOB NOT NULL,
    status          TEXT NOT NULL,
    reasons         TEXT NOT NULL,     -- JSON list
    fields          TEXT,              -- JSON: final values, after corrections
    checks          TEXT NOT NULL,     -- JSON list of check results
    suggestions     TEXT NOT NULL DEFAULT '[]',
    -- For finding duplicates (C13)
    supplier_gstin  TEXT,
    invoice_number  TEXT,
    financial_year  TEXT,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS invoices_duplicates
    ON invoices (supplier_gstin, invoice_number, financial_year);

CREATE TABLE IF NOT EXISTS ai_calls (
    id              INTEGER PRIMARY KEY,
    file_hash       TEXT NOT NULL,
    purpose         TEXT NOT NULL CHECK (purpose IN ('read', 'agent')),
    model           TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    answer          TEXT,              -- JSON
    seconds         REAL NOT NULL,
    input_tokens    INTEGER NOT NULL,
    output_tokens   INTEGER NOT NULL,
    error           TEXT,
    created_at      TEXT NOT NULL
);
-- One saved answer per file, model and prompt. Failed calls may repeat.
CREATE UNIQUE INDEX IF NOT EXISTS ai_calls_saved_answer
    ON ai_calls (file_hash, model, prompt_version)
    WHERE purpose = 'read' AND error IS NULL;

CREATE TABLE IF NOT EXISTS audit (
    id          INTEGER PRIMARY KEY,
    invoice_id  INTEGER NOT NULL REFERENCES invoices(id),
    person      TEXT NOT NULL,
    action      TEXT NOT NULL,
    field       TEXT,
    old_value   TEXT,
    new_value   TEXT,
    model       TEXT,
    created_at  TEXT NOT NULL
);

-- GSTR-2B: what suppliers reported, for one GSTIN and one month
CREATE TABLE IF NOT EXISTS statements (
    id          INTEGER PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES clients(id),
    gstin       TEXT NOT NULL,
    period      TEXT NOT NULL,         -- 2026-11
    entries     TEXT NOT NULL,         -- JSON list
    created_at  TEXT NOT NULL,
    UNIQUE (client_id, gstin, period)
);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    """Open the database and create any missing tables."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    # The backend may open and use a connection on different threads.
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    return connection


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- Clients -----------------------------------------------------------------


def add_client(connection: sqlite3.Connection, name: str, gstins: list[str]) -> int:
    with connection:
        return connection.execute(
            "INSERT INTO clients (name, gstins) VALUES (?, ?)", (name, json.dumps(gstins))
        ).lastrowid


def list_clients(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute("SELECT * FROM clients ORDER BY name").fetchall()


def client_gstins(connection: sqlite3.Connection, client_id: int) -> frozenset[str]:
    row = connection.execute("SELECT gstins FROM clients WHERE id = ?", (client_id,)).fetchone()
    return frozenset(json.loads(row["gstins"]))


# --- Invoices ----------------------------------------------------------------


def add_invoice(
    connection: sqlite3.Connection,
    client_id: int,
    filename: str,
    file_hash: str,
    content: bytes,
    invoice: Invoice | None,
    checks: list[CheckResult],
    decision: Decision,
    models: str,
) -> int:
    key = (invoice and duplicate_key(invoice)) or (None, None, None)
    with connection:
        invoice_id = connection.execute(
            "INSERT INTO invoices (client_id, filename, file_hash, content, status, reasons, fields, checks,"
            " supplier_gstin, invoice_number, financial_year, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (client_id, filename, file_hash, content, decision.status, json.dumps(decision.reasons),
             invoice.model_dump_json() if invoice else None, _checks_json(checks), *key, _now()),
        ).lastrowid
        _audit(connection, invoice_id, "App", f"Read and checked: {decision.status}", model=models)
    return invoice_id


def get_invoice(connection: sqlite3.Connection, invoice_id: int) -> sqlite3.Row:
    row = connection.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    if row is None:
        raise KeyError(invoice_id)
    return row


def list_invoices(
    connection: sqlite3.Connection, client_id: int, status: Status | None = None
) -> list[sqlite3.Row]:
    query, values = "SELECT * FROM invoices WHERE client_id = ?", [client_id]
    if status:
        query, values = query + " AND status = ?", [*values, status]
    return connection.execute(query + " ORDER BY id", values).fetchall()


def fields_of(row: sqlite3.Row) -> Invoice:
    return Invoice.model_validate_json(row["fields"]) if row["fields"] else Invoice()


def suggestions_of(row: sqlite3.Row) -> list[Suggestion]:
    return [Suggestion(**{**item, "steps": tuple(item["steps"])}) for item in json.loads(row["suggestions"])]


def checks_of(row: sqlite3.Row) -> list[CheckResult]:
    return [CheckResult(**{**item, "fields": tuple(item["fields"])}) for item in json.loads(row["checks"])]


def _checks_json(checks: list[CheckResult]) -> str:
    return json.dumps([asdict(check) for check in checks], ensure_ascii=False)


def find_same_file(connection: sqlite3.Connection, client_id: int, file_hash: str) -> str | None:
    """Return the name of the same file if it was already added and not rejected."""
    row = connection.execute(
        "SELECT filename FROM invoices WHERE client_id = ? AND file_hash = ? AND status != ?",
        (client_id, file_hash, Status.REJECTED),
    ).fetchone()
    return row["filename"] if row else None


def find_duplicate(
    connection: sqlite3.Connection, invoice: Invoice, except_id: int | None = None
) -> str | None:
    """Return the name of another matching invoice. Rejected ones do not count."""
    key = duplicate_key(invoice)
    if key is None:
        return None
    row = connection.execute(
        "SELECT filename FROM invoices WHERE supplier_gstin = ? AND invoice_number = ?"
        " AND financial_year = ? AND status != ? AND id != ? ORDER BY id",
        (*key, Status.REJECTED, except_id or 0),
    ).fetchone()
    return row["filename"] if row else None


def past_invoices(
    connection: sqlite3.Connection, client_id: int, supplier_gstin: str | None, supplier_name: str | None,
    except_id: int, limit: int = 5,
) -> list[Invoice]:
    """Accepted invoices from the same supplier, for the agent to compare with."""
    rows = connection.execute(
        "SELECT fields FROM invoices WHERE client_id = ? AND id != ? AND status IN (?, ?, ?)"
        " AND (supplier_gstin = ? OR lower(json_extract(fields, '$.supplier_name')) = lower(?))"
        " ORDER BY id DESC LIMIT ?",
        (client_id, except_id, Status.PASSED, Status.APPROVED, Status.CORRECTED, supplier_gstin, supplier_name, limit),
    )
    return [Invoice.model_validate_json(row["fields"]) for row in rows]


# --- AI calls ----------------------------------------------------------------


def saved_read(
    connection: sqlite3.Connection, file_hash: str, model: str, prompt_version: str
) -> ReadResult | None:
    """Return an earlier answer, so the same question is never sent twice."""
    row = connection.execute(
        "SELECT * FROM ai_calls WHERE purpose = 'read' AND error IS NULL"
        " AND file_hash = ? AND model = ? AND prompt_version = ?",
        (file_hash, model, prompt_version),
    ).fetchone()
    if row is None:
        return None
    return ReadResult(
        model=model, prompt_version=prompt_version, seconds=row["seconds"],
        invoice=Invoice.model_validate_json(row["answer"]),
        input_tokens=row["input_tokens"], output_tokens=row["output_tokens"],
    )


def save_read(connection: sqlite3.Connection, file_hash: str, read: ReadResult) -> None:
    save_ai_call(
        connection, file_hash, "read", read.model, read.prompt_version,
        read.invoice.model_dump_json() if read.invoice else None,
        read.seconds, read.input_tokens, read.output_tokens, read.error,
    )


def save_ai_call(
    connection: sqlite3.Connection, file_hash: str, purpose: str, model: str, prompt_version: str,
    answer: str | None, seconds: float, input_tokens: int, output_tokens: int, error: str | None = None,
) -> None:
    with connection:
        connection.execute(
            "INSERT OR IGNORE INTO ai_calls (file_hash, purpose, model, prompt_version, answer, seconds,"
            " input_tokens, output_tokens, error, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (file_hash, purpose, model, prompt_version, answer, seconds, input_tokens, output_tokens, error, _now()),
        )


def saved_agent_answer(
    connection: sqlite3.Connection, file_hash: str, model: str, prompt_version: str
) -> list[Suggestion] | None:
    row = connection.execute(
        "SELECT answer FROM ai_calls WHERE purpose = 'agent' AND error IS NULL"
        " AND file_hash = ? AND model = ? AND prompt_version = ? ORDER BY id DESC",
        (file_hash, model, prompt_version),
    ).fetchone()
    if row is None:
        return None
    return [Suggestion(**{**item, "steps": tuple(item["steps"])}) for item in json.loads(row["answer"])]


def ai_calls(connection: sqlite3.Connection, file_hash: str) -> list[sqlite3.Row]:
    return connection.execute("SELECT * FROM ai_calls WHERE file_hash = ? ORDER BY id", (file_hash,)).fetchall()


# --- GSTR-2B -------------------------------------------------------------------


def save_statement(connection: sqlite3.Connection, client_id: int, statement: Statement) -> None:
    """A newer file for the same GSTIN and month takes the place of the old one."""
    with connection:
        connection.execute(
            "INSERT INTO statements (client_id, gstin, period, entries, created_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (client_id, gstin, period)"
            " DO UPDATE SET entries = excluded.entries, created_at = excluded.created_at",
            (client_id, statement.gstin, statement.period, entries_json(statement), _now()),
        )


def list_statements(connection: sqlite3.Connection, client_id: int) -> list[Statement]:
    rows = connection.execute("SELECT * FROM statements WHERE client_id = ? ORDER BY period, gstin", (client_id,))
    return [Statement(row["gstin"], row["period"], entries_from_json(row["entries"])) for row in rows]


def list_bills(connection: sqlite3.Connection, client_id: int) -> list[Bill]:
    return [
        Bill(row["id"], row["filename"], Status(row["status"]), fields_of(row), tuple(checks_of(row)))
        for row in list_invoices(connection, client_id)
    ]


# --- Decisions and the audit record ------------------------------------------


def save_decision(
    connection: sqlite3.Connection,
    invoice_id: int,
    person: str,
    status: Status,
    corrected: Invoice | None = None,
    checks: list[CheckResult] | None = None,
) -> None:
    """Save a person's decision, and each changed value, in the audit table."""
    if not person.strip():
        raise ValueError("A decision needs a person's name.")
    if status not in (Status.APPROVED, Status.CORRECTED, Status.REJECTED):
        raise ValueError(f"{status} is not a decision a person can make.")
    row = get_invoice(connection, invoice_id)
    if row["status"] != Status.NEEDS_REVIEW:
        raise ValueError("Only an invoice that needs review can be decided.")
    with connection:
        connection.execute("UPDATE invoices SET status = ? WHERE id = ?", (status, invoice_id))
        _audit(connection, invoice_id, person, str(status))
        if corrected is not None:
            before, after = _flat(fields_of(row)), _flat(corrected)
            for name in dict.fromkeys([*before, *after]):
                if before.get(name) != after.get(name):
                    _audit(connection, invoice_id, person, "Changed a value", name, before.get(name), after.get(name))
            connection.execute(
                "UPDATE invoices SET fields = ?, checks = ?, supplier_gstin = ?, invoice_number = ?,"
                " financial_year = ? WHERE id = ?",
                (corrected.model_dump_json(), _checks_json(checks or []),
                 *(duplicate_key(corrected) or (None, None, None)), invoice_id),
            )


def send_to_review(connection: sqlite3.Connection, invoice_id: int, person: str) -> None:
    """Reopen an invoice, for example after a wrong click."""
    if not person.strip():
        raise ValueError("Reopening needs a person's name.")
    with connection:
        connection.execute("UPDATE invoices SET status = ? WHERE id = ?", (Status.NEEDS_REVIEW, invoice_id))
        _audit(connection, invoice_id, person, "Sent back to review")


def save_suggestions(
    connection: sqlite3.Connection, invoice_id: int, suggestions: list[Suggestion], model: str
) -> None:
    """Store the agent's advice. This touches nothing else."""
    with connection:
        connection.execute(
            "UPDATE invoices SET suggestions = ? WHERE id = ?",
            (json.dumps([asdict(item) for item in suggestions], ensure_ascii=False), invoice_id),
        )
        _audit(connection, invoice_id, "AI", f"Second look: {len(suggestions)} suggestion(s)", model=model)


def audit_of(connection: sqlite3.Connection, invoice_id: int) -> list[sqlite3.Row]:
    return connection.execute("SELECT * FROM audit WHERE invoice_id = ? ORDER BY id", (invoice_id,)).fetchall()


def _audit(
    connection: sqlite3.Connection, invoice_id: int, person: str, action: str,
    field: str | None = None, old: str | None = None, new: str | None = None, model: str | None = None,
) -> None:
    connection.execute(
        "INSERT INTO audit (invoice_id, person, action, field, old_value, new_value, model, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (invoice_id, person, action, field, old, new, model, _now()),
    )


def _flat(invoice: Invoice) -> dict[str, str | None]:
    values = invoice.model_dump()
    lines = values.pop("lines")
    for index, line in enumerate(lines):
        values |= {f"lines[{index}].{name}": value for name, value in line.items()}
    return {name: None if value is None else str(value) for name, value in values.items()}
