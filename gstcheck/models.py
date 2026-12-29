"""The shapes of the data that moves between the steps.

Values the AI reads stay as text, exactly as printed. None means "not found".
Code, not AI, turns them into dates and amounts (see checks.py).
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, field_validator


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


class _AsPrinted(BaseModel):
    # AI models sometimes send a number where text was asked for.
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_not_found(cls, value: object) -> object:
        if isinstance(value, str) and value.strip().lower() in ("", "not found", "null", "none", "n/a", "-"):
            return None
        return value


class InvoiceLine(_AsPrinted):

    description: str | None = None
    hsn_code: str | None = None
    quantity: str | None = None
    unit: str | None = None
    price: str | None = None
    discount: str | None = None
    taxable_value: str | None = None
    gst_rate: str | None = None
    tax_amount: str | None = None


class Invoice(_AsPrinted):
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

    # These can send the invoice to a person (see decide in checks.py).
    reverse_charge: bool | None = None   # None means the invoice does not say
    handwritten: bool | None = None      # None means unclear
    export_or_sez: bool | None = None    # None means unclear
    single_invoice: bool | None = None   # the file holds exactly one tax invoice

    lines: list[InvoiceLine] = []


# PRD section 7: fields that must be present (used by C1).
REQUIRED_FIELDS = (
    "supplier_name", "supplier_gstin", "buyer_name", "buyer_gstin",
    "invoice_number", "invoice_date", "total_taxable_value", "invoice_total",
)
REQUIRED_LINE_FIELDS = ("description", "hsn_code", "taxable_value", "gst_rate")

YES_NO_FIELDS = ("reverse_charge", "handwritten", "export_or_sez", "single_invoice")

# Fields used to measure accuracy. Total tax is added up from CGST, SGST and IGST.
KEY_FIELDS = (
    "supplier_gstin", "buyer_gstin", "invoice_number", "invoice_date",
    "total_taxable_value", "total_tax", "invoice_total",
)


# --- Reaching one field by name, such as "lines[0].gst_rate" -------------------

_LINE_FIELD = re.compile(r"^lines\[(\d+)\]\.(\w+)$")


def get_field(invoice: Invoice, name: str) -> str | bool | None:
    """Return a field's value. Raises KeyError if there is no such field."""
    match = _LINE_FIELD.match(name)
    if match:
        index, field = int(match[1]), match[2]
        if index < len(invoice.lines) and field in InvoiceLine.model_fields:
            return getattr(invoice.lines[index], field)
    elif name != "lines" and name in Invoice.model_fields:
        return getattr(invoice, name)
    raise KeyError(name)


def with_field(invoice: Invoice, name: str, value: str | None) -> Invoice:
    """Return a copy with one text field changed. The original is untouched."""
    get_field(invoice, name)  # raises KeyError if there is no such field
    if name in YES_NO_FIELDS:
        raise KeyError(name)
    copy = invoice.model_copy(deep=True)
    match = _LINE_FIELD.match(name)
    if match:
        setattr(copy.lines[int(match[1])], match[2], value)
    else:
        setattr(copy, name, value)
    return copy


def field_label(name: str) -> str:
    """'lines[0].hsn_code' becomes 'Line 1: HSN code'."""
    match = _LINE_FIELD.match(name)
    prefix, field = (f"Line {int(match[1]) + 1}: ", match[2]) if match else ("", name)
    words = [
        {"gstin": "GSTIN", "hsn": "HSN", "gst": "GST", "cgst": "CGST", "sgst": "SGST", "igst": "IGST",
         "sez": "SEZ"}.get(word, word)
        for word in field.split("_")
    ]
    text = " ".join(words)
    return prefix + text[0].upper() + text[1:]


# --- What the checks use and return ------------------------------------------


@dataclass(frozen=True)
class RateRow:
    rate: Decimal
    valid_from: date
    valid_to: date | None  # None means still in force
    hsn_prefixes: tuple[str, ...] = ()  # empty means any goods or services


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
