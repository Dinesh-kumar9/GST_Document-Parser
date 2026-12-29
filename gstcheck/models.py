"""The shapes of the data that moves between the steps.

Values the AI reads stay as text, exactly as printed. None means "not found".
Code, not AI, turns them into dates and amounts (see checks.py).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Status(StrEnum):
    PASSED = "Passed"
    NEEDS_REVIEW = "Needs review"
    APPROVED = "Approved"
    CORRECTED = "Corrected and approved"
    REJECTED = "Rejected"


class Outcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_APPLICABLE = "not applicable"  # e.g. line maths when no quantity is printed
    CANNOT_CHECK = "cannot check"      # e.g. tax maths when the rate is unreadable


# --- What the AI returns -----------------------------------------------------


class InvoiceLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    hsn_code: str | None = None
    quantity: str | None = None
    unit: str | None = None
    price: str | None = None
    discount: str | None = None
    taxable_value: str | None = None
    gst_rate: str | None = None
    tax_amount: str | None = None


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_name: str | None = None
    supplier_gstin: str | None = None
    supplier_state: str | None = None
    buyer_name: str | None = None
    buyer_gstin: str | None = None
    buyer_state: str | None = None

    invoice_number: str | None = None
    invoice_date: str | None = None
    place_of_supply: str | None = None

    total_taxable_value: str | None = None
    cgst: str | None = None
    sgst: str | None = None  # also UTGST
    igst: str | None = None
    cess: str | None = None
    other_charges: str | None = None
    round_off: str | None = None
    invoice_total: str | None = None

    # Any of these sends the invoice to a person. None means unclear.
    reverse_charge: bool | None = None
    handwritten: bool | None = None
    export_or_sez: bool | None = None

    lines: list[InvoiceLine] = []


# PRD section 7: fields that must be present (used by C1).
REQUIRED_FIELDS = (
    "supplier_name", "supplier_gstin", "buyer_name", "buyer_gstin",
    "invoice_number", "invoice_date", "total_taxable_value", "invoice_total",
)
REQUIRED_LINE_FIELDS = ("description", "hsn_code", "taxable_value", "gst_rate")

# Fields used to measure accuracy. Total tax is added up from CGST, SGST and IGST.
KEY_FIELDS = (
    "supplier_gstin", "buyer_gstin", "invoice_number", "invoice_date",
    "total_taxable_value", "total_tax", "invoice_total",
)


# --- What the checks use and return ------------------------------------------


@dataclass(frozen=True)
class RateRow:
    rate: Decimal
    valid_from: date
    valid_to: date | None  # None means still in force


@dataclass(frozen=True)
class CheckContext:
    """Everything the checks need from outside, so they need no database or AI."""

    today: date
    client_gstins: frozenset[str]
    state_codes: dict[str, str]       # {"29": "Karnataka"}
    rates: tuple[RateRow, ...]
    duplicate_of: str | None = None   # name of an earlier matching invoice


@dataclass(frozen=True)
class CheckResult:
    check_id: str                     # "C8"
    outcome: Outcome
    message: str                      # plain words, shown to the user
    fields: tuple[str, ...] = ()      # what the screen should mark


@dataclass(frozen=True)
class Decision:
    status: Status                    # only PASSED or NEEDS_REVIEW
    reasons: tuple[str, ...] = ()


# --- What each AI call returns -----------------------------------------------


@dataclass(frozen=True)
class ReadResult:
    model: str
    prompt_version: str
    seconds: float
    invoice: Invoice | None = None    # None when the read failed
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


@dataclass(frozen=True)
class Suggestion:
    """The agent's advice to the reviewer. It never changes the invoice."""

    field: str
    value: str | None
    reason: str
    steps: tuple[str, ...] = ()
