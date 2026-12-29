"""Matches invoices with GSTR-2B, to show how much tax credit is at risk.

GSTR-2B is the monthly statement of what suppliers reported. A buyer can generally
claim credit only for invoices that are in it (section 16(2)(aa) of the CGST Act).

Rules for this file, as in checks.py: ordinary code only, no AI, network or database.
A possible match is shown to a person. It is never counted as a match.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from gstcheck.checks import (
    TOLERANCE,
    ZERO,
    clean_gstin,
    clean_number,
    financial_year,
    parse_amount,
    parse_date,
    rupees,
)
from gstcheck.models import CheckResult, Invoice, Outcome, Status

MAX_ENTRIES = 20_000
MAX_AMOUNT = Decimal(10) ** 13  # rupees; anything larger is a broken file
TAXES = ("igst", "cgst", "sgst")


class BadStatementError(Exception):
    """The file cannot be used. The message is shown to the user."""


# --- Reading the file ----------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One invoice, as the supplier reported it."""

    supplier_gstin: str
    supplier_name: str
    number: str
    day: date
    taxable: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    reverse_charge: bool
    available: bool      # what GSTR-2B says about the credit
    reason: str          # why it is not available

    @property
    def tax(self) -> Decimal:
        return self.igst + self.cgst + self.sgst


@dataclass(frozen=True)
class Statement:
    gstin: str
    period: str          # "2026-11"
    entries: tuple[Entry, ...]


_REASONS = {
    "P": "the place of supply is the supplier's state, but the buyer is in another state",
    "C": "the supplier filed the return after the yearly deadline",
}


def read_statement(content: bytes) -> Statement:
    """Read the JSON file that the GST portal gives for one GSTIN and one month."""
    try:
        file = json.loads(content.decode("utf-8-sig"), parse_float=Decimal, parse_int=Decimal)
        data = file.get("data", file)
        month, year = data["rtnprd"][:2], data["rtnprd"][2:]
        period = date(int(year), int(month), 1).strftime("%Y-%m")
        documents = data["docdata"]
        entries = {_key(entry): entry for entry in _entries(documents.get("b2b") or [])}
        # An amended invoice takes the place of the first one.
        for supplier in documents.get("b2ba") or []:
            for item in supplier["inv"]:
                old = (_gstin(supplier["ctin"]), _number(item["oinum"]), financial_year(_day(item["oidt"])))
                entries.pop(old, None)
        entries |= {_key(entry): entry for entry in _entries(documents.get("b2ba") or [])}
        statement = Statement(_gstin(data["gstin"]), period, tuple(entries.values()))
    except (ValueError, KeyError, TypeError, AttributeError, InvalidOperation, RecursionError) as error:
        raise BadStatementError("This is not a GSTR-2B JSON file from the GST portal.") from error
    if len(statement.entries) > MAX_ENTRIES:
        raise BadStatementError(f"The file has more than {MAX_ENTRIES:,} invoices.")
    return statement


def _entries(suppliers: list[dict]) -> Iterable[Entry]:
    for supplier in suppliers:
        for item in supplier["inv"]:
            available = item.get("itcavl", "Y") != "N"
            yield Entry(
                supplier_gstin=_gstin(supplier["ctin"]), supplier_name=str(supplier.get("trdnm") or "")[:200],
                number=_number(item["inum"]), day=_day(item["dt"]),
                taxable=_amount(item, "txval"), **{name: _amount(item, name) for name in TAXES},
                reverse_charge=item.get("rev") == "Y", available=available,
                reason="" if available else _REASONS.get(item.get("rsn"), "no reason is given"),
            )


def _amount(item: dict, name: str) -> Decimal:
    """The invoice's amount, or the sum of its lines in files that give only those."""
    values = [item[name]] if name in item else [line.get(name, ZERO) for line in item.get("items", [])]
    if name == "txval" and not values:
        raise KeyError(name)
    total = sum((Decimal(value) for value in values), ZERO)
    if not total.is_finite() or abs(total) > MAX_AMOUNT:
        raise ValueError(name)
    return total


def _gstin(text: str) -> str:
    gstin = clean_gstin(text)
    if not gstin or not re.fullmatch(r"[0-9A-Z]{15}", gstin):
        raise ValueError("GSTIN")
    return gstin


def _number(text: str) -> str:
    number = clean_number(text)
    if not number or len(number) > 50:
        raise ValueError("invoice number")
    return number


def _day(text: str) -> date:
    day = parse_date(text)
    if day is None:
        raise ValueError("date")
    return day


def _key(entry: Entry) -> tuple[str, str, str]:
    return entry.supplier_gstin, entry.number, financial_year(entry.day)


def entries_json(statement: Statement) -> str:
    return json.dumps([asdict(entry) for entry in statement.entries], default=str, ensure_ascii=False)


def entries_from_json(text: str) -> tuple[Entry, ...]:
    return tuple(
        Entry(**{**item, "day": date.fromisoformat(item["day"]),
                 **{name: Decimal(item[name]) for name in ("taxable", *TAXES)}})
        for item in json.loads(text)
    )


# --- Matching ------------------------------------------------------------------


class Match(StrEnum):
    MATCHED = "Matches"
    AMOUNTS_DIFFER = "Amounts differ"
    DETAILS_DIFFER = "Details differ"      # probably the same invoice, but a person must look
    NOT_REPORTED = "Not in GSTR-2B"
    NOT_AVAILABLE = "Credit not available"
    DUPLICATE = "Duplicate"
    NO_STATEMENT = "No GSTR-2B yet"
    SEPARATE = "Check separately"          # reverse charge, another buyer, or unreadable


@dataclass(frozen=True)
class Bill:
    """An invoice that is already in the app."""

    id: int
    filename: str
    status: Status
    invoice: Invoice
    checks: tuple[CheckResult, ...] = ()

    def failed(self, *check_ids: str) -> bool:
        return any(check.check_id in check_ids and check.outcome == Outcome.FAIL for check in self.checks)


@dataclass(frozen=True)
class Line:
    """What was found for one bill."""

    bill: Bill
    match: Match
    message: str
    tax: Decimal | None = None             # on the bill
    reported: Decimal | None = None        # in GSTR-2B
    matched: Decimal = ZERO
    at_risk: Decimal = ZERO
    ask: str | None = None                 # what to ask the supplier


@dataclass(frozen=True)
class Report:
    lines: tuple[Line, ...]
    no_bill: tuple[Entry, ...]             # in GSTR-2B, but the invoice is not here

    def total(self, name: str) -> Decimal:
        return sum((getattr(line, name) for line in self.lines), ZERO)

    @property
    def unknown(self) -> Decimal:
        return sum((line.tax or ZERO for line in self.lines if line.match == Match.NO_STATEMENT), ZERO)


def claim_by(day: date) -> date:
    """The last day to claim: 30 November after the financial year ends (section 16(4)).

    It is earlier if the yearly return is filed first, which this app cannot know.
    """
    return date(int(financial_year(day)[:4]) + 1, 11, 30)


# If one of these fails, the bill itself is wrong, whatever the supplier reported.
_BILL_CHECKS = ("C2", "C3", "C5", "C7", "C8", "C9", "C10", "C11")


def match_all(bills: list[Bill], statements: list[Statement], client_gstins: frozenset[str]) -> Report:
    """Match every bill that was not rejected. Each entry in GSTR-2B is used at most once."""
    left = {(statement.gstin, *_key(entry)): entry for statement in statements for entry in statement.entries}
    seen: dict[tuple[str, str, str], Bill] = {}
    lines: dict[int, Line] = {}
    unmatched: list[tuple[Bill, tuple, dict[str, Decimal]]] = []

    for bill in sorted((bill for bill in bills if bill.status != Status.REJECTED), key=lambda bill: bill.id):
        problem = _cannot_match(bill, client_gstins)
        if problem:
            lines[bill.id] = Line(bill, Match.SEPARATE, problem, tax=_tax(bill.invoice))
            # A reverse-charge invoice is here, so its entry is not a missing bill.
            left.pop((clean_gstin(bill.invoice.buyer_gstin), *(_bill_key(bill.invoice) or ())), None)
            continue
        key, taxes = _bill_key(bill.invoice), _taxes(bill.invoice)
        if first := seen.get(key):
            lines[bill.id] = Line(
                bill, Match.DUPLICATE, f"This is a second copy of {first.filename}. Its credit is counted once.",
                tax=sum(taxes.values()),
            )
            continue
        seen[key] = bill
        buyer = clean_gstin(bill.invoice.buyer_gstin)
        # The client's own GSTIN first, then its GSTINs in other states.
        found = next((gstin for gstin in (buyer, *sorted(client_gstins - {buyer})) if (gstin, *key) in left), None)
        if found:
            lines[bill.id] = _compare(bill, taxes, left.pop((found, *key)), None if found == buyer else found)
        else:
            unmatched.append((bill, key, taxes))

    # Only now look for near matches, so they cannot take an entry that belongs to another bill.
    for bill, key, taxes in unmatched:
        buyer = clean_gstin(bill.invoice.buyer_gstin)
        near = [place for place, entry in left.items() if place[0] == buyer and _is_near(bill, key, taxes, entry)]
        if len(near) == 1:
            lines[bill.id] = _near_line(bill, taxes, left.pop(near[0]))
        else:
            lines[bill.id] = _absent(bill, taxes, buyer, statements)
    return Report(tuple(lines[key] for key in sorted(lines)), tuple(sorted(left.values(), key=lambda e: e.day)))


def _taxes(invoice: Invoice) -> dict[str, Decimal] | None:
    """IGST, CGST and SGST on the bill. None if one cannot be read."""
    taxes = {name: parse_amount(getattr(invoice, name)) if getattr(invoice, name) else ZERO for name in TAXES}
    return None if None in taxes.values() else taxes


def _tax(invoice: Invoice) -> Decimal | None:
    taxes = _taxes(invoice)
    return None if taxes is None else sum(taxes.values())


def _bill_key(invoice: Invoice) -> tuple[str, str, str] | None:
    gstin, number, day = (
        clean_gstin(invoice.supplier_gstin), clean_number(invoice.invoice_number), parse_date(invoice.invoice_date)
    )
    return (gstin, number, financial_year(day)) if gstin and number and day else None


def _cannot_match(bill: Bill, client_gstins: frozenset[str]) -> str | None:
    invoice = bill.invoice
    if clean_gstin(invoice.buyer_gstin) not in client_gstins:
        return "It is not addressed to this client, so it is not this client's credit."
    if invoice.reverse_charge:
        return "Under reverse charge the buyer pays the tax first, so this credit follows other rules."
    if _bill_key(invoice) is None or _taxes(invoice) is None or parse_amount(invoice.total_taxable_value) is None:
        return "The supplier GSTIN, number, date and amounts are needed to match it. Review the invoice first."
    return None


def _month(day: date) -> str:
    return f"{day:%B %Y}"


def _compare(bill: Bill, taxes: dict[str, Decimal], entry: Entry, other_gstin: str | None) -> Line:
    tax = sum(taxes.values())
    base = {"bill": bill, "tax": tax, "reported": entry.tax}
    if other_gstin:
        return Line(
            **base, match=Match.DETAILS_DIFFER, at_risk=tax,
            message=f"The supplier reported it for your other GSTIN, {other_gstin}, not the one on the bill.",
            ask=f"It is reported for our GSTIN {other_gstin}, but the invoice shows "
                f"{clean_gstin(bill.invoice.buyer_gstin)}. Please correct whichever is wrong.",
        )
    if not entry.available:
        return Line(**base, match=Match.NOT_AVAILABLE, at_risk=tax,
                    message=f"GSTR-2B says this credit is not available: {entry.reason}.")
    differences = {name: taxes[name] - getattr(entry, name) for name in TAXES}
    printed_taxable, day = parse_amount(bill.invoice.total_taxable_value), parse_date(bill.invoice.invoice_date)
    if all(abs(gap) <= TOLERANCE for gap in differences.values()):
        # The tax agrees, so nothing is at risk, but the rest may still need fixing.
        if abs(printed_taxable - entry.taxable) > TOLERANCE:
            detail = f"the taxable value is {rupees(printed_taxable)} on the bill and {rupees(entry.taxable)} in GSTR-2B"
        elif day != entry.day:
            detail = f"the date is {day:%d %b %Y} on the bill and {entry.day:%d %b %Y} in GSTR-2B"
        else:
            return Line(**base, match=Match.MATCHED, matched=tax, message="The bill and GSTR-2B agree.")
        return Line(**base, match=Match.DETAILS_DIFFER, matched=tax, message=f"The tax agrees, but {detail}.",
                    ask=_for_supplier(f"{detail[0].upper()}{detail[1:]}.", bill))

    matched = sum((min(taxes[name], getattr(entry, name)) for name in TAXES), ZERO)
    at_risk = tax - matched
    if abs(tax - entry.tax) <= TOLERANCE:
        detail = f"The bill charges {_names(taxes)}, but the supplier reported {_names(asdict(entry))}."
    else:
        detail = f"The bill shows {rupees(tax)} of GST, but the supplier reported {rupees(entry.tax)}."
    return Line(**base, match=Match.AMOUNTS_DIFFER, matched=matched, at_risk=at_risk, message=detail,
                ask=_for_supplier(detail, bill))


def _names(amounts: dict) -> str:
    return " and ".join(name.upper() for name in TAXES if amounts[name])


def _for_supplier(detail: str, bill: Bill) -> str:
    """The same fact in words that suit a message to the supplier."""
    return f"{detail.replace('the supplier reported', 'GSTR-2B shows').replace('bill', 'invoice')} {_who(bill)}"


def _who(bill: Bill) -> str:
    """The bill's own checks show which side is probably wrong."""
    if bill.failed(*_BILL_CHECKS):
        return "The invoice did not pass our checks, so please check it and send a corrected one."
    return "The invoice passed our checks, so please check your GSTR-1 and correct it if needed."


def _is_near(bill: Bill, key: tuple[str, str, str], taxes: dict[str, Decimal], entry: Entry) -> bool:
    """The same amounts and year, with either the same supplier or the same number."""
    gstin, number, year = key
    return (
        financial_year(entry.day) == year
        and (entry.supplier_gstin == gstin or entry.number == number)
        and abs(parse_amount(bill.invoice.total_taxable_value) - entry.taxable) <= TOLERANCE
        and all(abs(taxes[name] - getattr(entry, name)) <= TOLERANCE for name in TAXES)
    )


def _near_line(bill: Bill, taxes: dict[str, Decimal], entry: Entry) -> Line:
    tax = sum(taxes.values())
    if entry.supplier_gstin == clean_gstin(bill.invoice.supplier_gstin):
        what, on_bill, reported = "invoice number", clean_number(bill.invoice.invoice_number), entry.number
    else:
        what, on_bill, reported = "supplier GSTIN", clean_gstin(bill.invoice.supplier_gstin), entry.supplier_gstin
    return Line(
        bill, Match.DETAILS_DIFFER, tax=tax, reported=entry.tax, at_risk=tax,
        message=f"GSTR-2B has the same amounts with another {what}: {reported}. The bill shows {on_bill}.",
        ask=f"The {what} is {on_bill} on the invoice and {reported} in GSTR-2B. {_who(bill)}",
    )


def _absent(bill: Bill, taxes: dict[str, Decimal], buyer: str, statements: list[Statement]) -> Line:
    tax, day = sum(taxes.values()), parse_date(bill.invoice.invoice_date)
    if not any(item.gstin == buyer and item.period == f"{day:%Y-%m}" for item in statements):
        return Line(bill, Match.NO_STATEMENT, f"Add the GSTR-2B for {_month(day)}, GSTIN {buyer}, to check it.", tax=tax)
    return Line(
        bill, Match.NOT_REPORTED, tax=tax, at_risk=tax,
        message=f"The supplier has not reported it in the GSTR-2B for {_month(day)}, or in any later one added here.",
        ask=f"It is not in our GSTR-2B for {_month(day)}. Please report it in your GSTR-1, "
            "or tell us when you did.",
    )


# --- Money stopped before payment ------------------------------------------------


def stopped(bill: Bill) -> Decimal:
    """Money that would be paid by mistake: a duplicate bill, or a total above the sum of its parts."""
    if bill.status not in (Status.NEEDS_REVIEW, Status.REJECTED):
        return ZERO
    invoice = bill.invoice
    total = parse_amount(invoice.invoice_total)
    if total is None:
        return ZERO
    if bill.failed("C13"):
        return total
    if bill.failed("C9"):
        parts = [parse_amount(getattr(invoice, name) or "0") for name in (
            "total_taxable_value", "cgst", "sgst", "igst", "cess", "other_charges", "round_off")]
        if None not in parts:
            return max(total - sum(parts, ZERO), ZERO)
    return ZERO


# --- Messages to suppliers -------------------------------------------------------


@dataclass(frozen=True)
class Message:
    supplier: str
    at_risk: Decimal
    text: str
    unreviewed: int      # invoices that a person has not checked yet, so a value may be misread


def messages(report: Report, client_name: str) -> list[Message]:
    """One draft for each supplier. Every fact comes from the match, and a person sends it."""
    groups: dict[str, list[Line]] = {}
    for line in report.lines:
        if line.ask:
            groups.setdefault(line.bill.invoice.supplier_name or "Supplier", []).append(line)
    drafts = []
    for supplier, lines in groups.items():
        items = "\n".join(
            f"{index}. Invoice {line.bill.invoice.invoice_number}, {line.bill.invoice.invoice_date}, "
            f"GST {rupees(line.tax)}\n   {line.ask}"
            for index, line in enumerate(lines, start=1)
        )
        drafts.append(Message(supplier, sum((line.at_risk for line in lines), ZERO), (
            f"Dear {supplier},\n\nWe compared your invoices with our GSTR-2B and need your help with the "
            f"following:\n\n{items}\n\nPlease let us know once this is corrected, or if you see it "
            f"differently.\n\nRegards,\n{client_name}"
        ), sum(line.bill.status == Status.NEEDS_REVIEW for line in lines)))
    return sorted(drafts, key=lambda draft: -draft.at_risk)
