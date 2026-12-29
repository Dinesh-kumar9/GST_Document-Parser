"""The SQLite database. The tables are ready; the functions come in Phase 3."""

import sqlite3
from pathlib import Path

from gstcheck.models import Invoice, ReadResult, Status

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
"""


def connect(path: Path | str) -> sqlite3.Connection:
    """Open the database and create any missing tables."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    return connection


def add_client(connection: sqlite3.Connection, name: str, gstins: list[str]) -> int:
    raise NotImplementedError("Phase 3")


def list_clients(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    raise NotImplementedError("Phase 3")


def list_invoices(
    connection: sqlite3.Connection, client_id: int, status: Status | None = None
) -> list[sqlite3.Row]:
    raise NotImplementedError("Phase 3")


def find_duplicate(
    connection: sqlite3.Connection, supplier_gstin: str, invoice_number: str, financial_year: str
) -> str | None:
    """Return the name of an earlier matching invoice. Rejected ones do not count."""
    raise NotImplementedError("Phase 3")


def saved_read(
    connection: sqlite3.Connection, file_hash: str, model: str, prompt_version: str
) -> ReadResult | None:
    """Return an earlier answer, so the same question is never sent twice."""
    raise NotImplementedError("Phase 3")


def save_read(connection: sqlite3.Connection, file_hash: str, read: ReadResult) -> None:
    raise NotImplementedError("Phase 3")


def save_decision(
    connection: sqlite3.Connection,
    invoice_id: int,
    person: str,
    status: Status,
    corrected: Invoice | None = None,
) -> None:
    """Save a person's decision, and each changed value, in the audit table."""
    raise NotImplementedError("Phase 3")
