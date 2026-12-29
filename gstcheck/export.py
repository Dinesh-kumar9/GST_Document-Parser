"""Makes the Excel file. (Phase 4)"""

import sqlite3


def to_excel(invoices: list[sqlite3.Row]) -> bytes:
    """Return an .xlsx file with fields, status and reasons.

    Write supplier text as text, so a name starting with '=' cannot run as a formula.
    """
    raise NotImplementedError("Phase 4")
