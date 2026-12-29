"""Joins the steps: read twice, compare, check, decide, save. (Phases 2 and 3)

Both app.py and evaluate.py use this file, so the scores describe the real product.
"""

import sqlite3
from dataclasses import dataclass

from gstcheck.models import CheckContext, CheckResult, Decision, Invoice, ReadResult
from gstcheck.readers.base import Reader


@dataclass(frozen=True)
class PipelineResult:
    invoice: Invoice | None          # read A, or read B if A failed
    reads: tuple[ReadResult, ...]
    differences: tuple[str, ...]
    checks: tuple[CheckResult, ...]
    decision: Decision


def process(
    content: bytes, context: CheckContext, reader_a: Reader, reader_b: Reader
) -> PipelineResult:
    """Take one file through every step. A failed read always means Needs review."""
    raise NotImplementedError("Phase 2")


def process_and_save(
    connection: sqlite3.Connection,
    client_id: int,
    filename: str,
    content: bytes,
    reader_a: Reader,
    reader_b: Reader,
) -> int:
    """Process a file for a client, save everything and return the invoice id."""
    raise NotImplementedError("Phase 3")
