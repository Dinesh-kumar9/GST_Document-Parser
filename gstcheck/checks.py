"""The 13 GST checks, and the Passed or Needs review decision. (Phase 1)

Rules for this file:
- Ordinary code only: no AI, network or database.
- Money is Decimal, never float.
- Every result has a reason in plain words.
"""

import csv
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from gstcheck.config import REFERENCE_DIR
from gstcheck.models import CheckContext, CheckResult, Decision, Invoice, RateRow

TOLERANCE = Decimal("1.00")  # rupees, for rounding


# --- Turning printed text into values ----------------------------------------


def parse_amount(text: str | None) -> Decimal | None:
    """Turn '\u20b91,00,000.00' into Decimal('100000.00'). None if unreadable."""
    raise NotImplementedError("Phase 1")


def parse_date(text: str | None) -> date | None:
    """Turn a printed date into a date, day first. None if unreadable."""
    raise NotImplementedError("Phase 1")


def financial_year(day: date) -> str:
    """Return the April to March year, such as '2026-27'."""
    raise NotImplementedError("Phase 1")


# --- Reference tables --------------------------------------------------------


def load_state_codes() -> dict[str, str]:
    with open(REFERENCE_DIR / "state_codes.csv", encoding="utf-8", newline="") as file:
        return {row["code"]: row["state"] for row in csv.DictReader(file)}


def load_rates() -> tuple[RateRow, ...]:
    with open(REFERENCE_DIR / "gst_rates.csv", encoding="utf-8", newline="") as file:
        return tuple(
            RateRow(
                rate=Decimal(row["rate"]),
                valid_from=date.fromisoformat(row["valid_from"]),
                valid_to=date.fromisoformat(row["valid_to"]) if row["valid_to"] else None,
            )
            for row in csv.DictReader(file)
        )


# --- The 13 checks -----------------------------------------------------------


def check_required_fields(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C1: Every required field in PRD section 7 is present."""
    raise NotImplementedError("Phase 1")


def check_gstin_format(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C2: Both GSTINs have the right format and check digit."""
    raise NotImplementedError("Phase 1")


def check_state(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C3: Each GSTIN starts with a real state code that matches the printed state."""
    raise NotImplementedError("Phase 1")


def check_right_client(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C4: The buyer's GSTIN belongs to the selected client."""
    raise NotImplementedError("Phase 1")


def check_invoice_number(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C5: At most 16 characters: letters, numbers, - and /."""
    raise NotImplementedError("Phase 1")


def check_invoice_date(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C6: A valid date that is not in the future."""
    raise NotImplementedError("Phase 1")


def check_line_maths(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C7: Quantity x price - discount = taxable value."""
    raise NotImplementedError("Phase 1")


def check_tax_maths(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C8: Taxable value x GST rate = tax amount."""
    raise NotImplementedError("Phase 1")


def check_total(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C9: Taxable values + tax + other charges + round-off = invoice total."""
    raise NotImplementedError("Phase 1")


def check_tax_type(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C10: Same state: equal CGST and SGST. Different state: IGST."""
    raise NotImplementedError("Phase 1")


def check_gst_rate(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C11: The rate was in force on the invoice date."""
    raise NotImplementedError("Phase 1")


def check_hsn_code(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C12: Present, numeric, and 4, 6 or 8 digits long."""
    raise NotImplementedError("Phase 1")


def check_duplicate(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C13: No other invoice has the same supplier, number and financial year."""
    raise NotImplementedError("Phase 1")


Check = Callable[[Invoice, CheckContext], CheckResult]

ALL_CHECKS: dict[str, Check] = {
    "C1": check_required_fields,
    "C2": check_gstin_format,
    "C3": check_state,
    "C4": check_right_client,
    "C5": check_invoice_number,
    "C6": check_invoice_date,
    "C7": check_line_maths,
    "C8": check_tax_maths,
    "C9": check_total,
    "C10": check_tax_type,
    "C11": check_gst_rate,
    "C12": check_hsn_code,
    "C13": check_duplicate,
}


def run_checks(invoice: Invoice, context: CheckContext) -> list[CheckResult]:
    """Run every check, in order."""
    return [check(invoice, context) for check in ALL_CHECKS.values()]


# --- Comparing and deciding --------------------------------------------------


def compare_reads(read_a: Invoice, read_b: Invoice) -> list[str]:
    """Name the fields where the two reads differ, after parsing.

    '1,00,000.00' and '100000' count as the same value. (Phase 2)
    """
    raise NotImplementedError("Phase 2")


def decide(invoice: Invoice, results: list[CheckResult], differences: list[str]) -> Decision:
    """Passed only if there is no doubt at all. Otherwise Needs review.

    Any of these means Needs review: a check that fails or cannot run, two reads
    that differ, or an invoice that is handwritten, reverse charge, export or SEZ.
    """
    raise NotImplementedError("Phase 1")
