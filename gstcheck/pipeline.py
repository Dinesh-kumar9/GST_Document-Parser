"""Joins the steps: read twice, compare, check, decide, save.

Both backend/ and evaluate.py use this file, so the scores describe the real product.
"""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace

from gstcheck import store
from gstcheck.agent import AGENT_PROMPT_VERSION, AgentTools, GeminiAgent, second_look
from gstcheck.checks import compare_reads, decide, load_rates, load_state_codes, run_checks
from gstcheck.config import today_in_india
from gstcheck.files import to_pages
from gstcheck.gstr2b import BadStatementError, Report, Statement, match_all, read_statement
from gstcheck.models import CheckContext, CheckResult, Decision, Invoice, ReadResult, Status, Suggestion, with_field
from gstcheck.readers.base import Reader


@dataclass(frozen=True)
class PipelineResult:
    invoice: Invoice | None          # read A, or read B if A failed
    reads: tuple[ReadResult, ...]
    differences: tuple[str, ...]
    checks: tuple[CheckResult, ...]
    decision: Decision


class AlreadyAdded(Exception):
    """The same file is already there. The message is shown to the user."""


def file_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_all(connection: sqlite3.Connection, content: bytes, readers: list[Reader]) -> list[ReadResult]:
    """Read one file with every reader, using saved answers where there are any."""
    key = file_hash(content)
    reads = [store.saved_read(connection, key, reader.model, reader.prompt_version) for reader in readers]
    missing = [index for index, read in enumerate(reads) if read is None]
    if missing:
        pages = to_pages(content)
        with ThreadPoolExecutor(len(missing)) as pool:
            waiting = {index: pool.submit(readers[index].read, pages) for index in missing}
        stopped = None
        for index, future in waiting.items():
            if future.exception():
                stopped = future.exception()
                continue
            reads[index] = future.result()
            store.save_read(connection, key, reads[index])  # kept even if the other reader stopped
        if stopped:
            raise stopped
    return reads


def judge(
    reads: list[ReadResult], context: CheckContext, find_duplicate: Callable[[Invoice], str | None]
) -> PipelineResult:
    """Compare the reads, run the checks and decide. A failed read always means Needs review."""
    good = [read.invoice for read in reads if read.invoice is not None]
    failed = tuple(f"{read.model} could not read this invoice. {read.error}" for read in reads if read.invoice is None)
    if not good:
        return PipelineResult(None, tuple(reads), (), (), Decision(Status.NEEDS_REVIEW, failed))
    invoice = good[0]
    differences = compare_reads(*good, context.state_codes) if len(good) == 2 else []
    checks = run_checks(invoice, replace(context, duplicate_of=find_duplicate(invoice)))
    decision = decide(invoice, checks, differences)
    if failed:
        decision = Decision(Status.NEEDS_REVIEW, failed + decision.reasons)
    return PipelineResult(invoice, tuple(reads), tuple(differences), tuple(checks), decision)


def build_context(connection: sqlite3.Connection, client_id: int) -> CheckContext:
    return CheckContext(
        today=today_in_india(),
        client_gstins=store.client_gstins(connection, client_id),
        state_codes=load_state_codes(),
        rates=load_rates(),
    )


def process_and_save(
    connection: sqlite3.Connection,
    client_id: int,
    filename: str,
    content: bytes,
    reader_a: Reader,
    reader_b: Reader,
) -> int:
    """Take one file through every step, save everything and return the invoice id."""
    key = file_hash(content)
    if same := store.find_same_file(connection, client_id, key):
        raise AlreadyAdded(f"This file was already added as {same}.")
    reads = read_all(connection, content, [reader_a, reader_b])
    result = judge(
        reads, build_context(connection, client_id), lambda invoice: store.find_duplicate(connection, invoice)
    )
    return store.add_invoice(
        connection, client_id, filename, key, content, result.invoice, list(result.checks), result.decision,
        models=" + ".join(read.model for read in reads),
    )


def recheck(connection: sqlite3.Connection, invoice_id: int, corrected: Invoice) -> list[CheckResult]:
    """Run the checks again on corrected values."""
    row = store.get_invoice(connection, invoice_id)
    duplicate = store.find_duplicate(connection, corrected, except_id=invoice_id)
    return run_checks(corrected, replace(build_context(connection, row["client_id"]), duplicate_of=duplicate))


def approve(connection: sqlite3.Connection, invoice_id: int, person: str, values: Invoice) -> Status:
    """Approve with the values on screen. They are checked again if a person changed them."""
    changed = values != store.fields_of(store.get_invoice(connection, invoice_id))
    status = Status.CORRECTED if changed else Status.APPROVED
    if changed:
        store.save_decision(connection, invoice_id, person, status, values, recheck(connection, invoice_id, values))
    else:
        store.save_decision(connection, invoice_id, person, status)
    return status


def add_statement(connection: sqlite3.Connection, client_id: int, content: bytes) -> Statement:
    """Save one GSTR-2B file, if it belongs to this client."""
    statement = read_statement(content)
    if statement.gstin not in store.client_gstins(connection, client_id):
        raise BadStatementError(f"This GSTR-2B is for {statement.gstin}, which is not one of this client's GSTINs.")
    store.save_statement(connection, client_id, statement)
    return statement


def credit_report(connection: sqlite3.Connection, client_id: int) -> Report:
    """Match the invoices with GSTR-2B. This changes nothing, so it is worked out afresh each time."""
    return match_all(
        store.list_bills(connection, client_id), store.list_statements(connection, client_id),
        store.client_gstins(connection, client_id),
    )


def reject(connection: sqlite3.Connection, invoice_id: int, person: str) -> None:
    store.save_decision(connection, invoice_id, person, Status.REJECTED)


def ask_agent(
    connection: sqlite3.Connection, content: bytes, invoice: Invoice, problems: tuple[str, ...],
    tools: AgentTools, agent: GeminiAgent,
) -> list[Suggestion]:
    """Run the second look on one file, or return the answer saved earlier."""
    key = file_hash(content)
    saved = store.saved_agent_answer(connection, key, agent.model, AGENT_PROMPT_VERSION)
    if saved is not None:
        return saved
    report = second_look(to_pages(content), invoice, problems, tools, agent)
    store.save_ai_call(
        connection, key, "agent", agent.model, AGENT_PROMPT_VERSION,
        json.dumps([asdict(item) for item in report.suggestions], ensure_ascii=False),
        round(agent.seconds, 2), agent.input_tokens, agent.output_tokens,
    )
    return report.suggestions


def second_look_and_save(connection: sqlite3.Connection, invoice_id: int, agent: GeminiAgent) -> list[Suggestion]:
    """Get suggestions for an invoice that already needs review. Its status stays the same."""
    row = store.get_invoice(connection, invoice_id)
    if row["status"] != Status.NEEDS_REVIEW or row["fields"] is None:
        raise ValueError("A second look is only for a readable invoice that needs review.")
    invoice = store.fields_of(row)
    tools = AgentTools(
        past_invoices=lambda: store.past_invoices(
            connection, row["client_id"], row["supplier_gstin"], invoice.supplier_name, invoice_id
        ),
        try_value=lambda name, value: recheck(connection, invoice_id, with_field(invoice, name, value)),
    )
    suggestions = ask_agent(connection, row["content"], invoice, tuple(json.loads(row["reasons"])), tools, agent)
    store.save_suggestions(connection, invoice_id, suggestions, agent.model)
    return suggestions
