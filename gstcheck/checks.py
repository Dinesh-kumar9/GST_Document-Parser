"""The 13 GST checks, and the Passed or Needs review decision.

Rules for this file:
- Ordinary code only: no AI, network or database.
- Money is Decimal, never float.
- Every result has a reason in plain words.
"""

import csv
import logging
import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal

from gstcheck.config import REFERENCE_DIR
from gstcheck.models import (
    REQUIRED_FIELDS,
    REQUIRED_LINE_FIELDS,
    CheckContext,
    CheckResult,
    Decision,
    Invoice,
    InvoiceLine,
    Outcome,
    RateRow,
    Status,
    field_label,
)

log = logging.getLogger(__name__)

TOLERANCE = Decimal("1.00")  # rupees, for rounding
ZERO = Decimal(0)

PASS, FAIL = Outcome.PASS, Outcome.FAIL
NOT_APPLICABLE, CANNOT_CHECK = Outcome.NOT_APPLICABLE, Outcome.CANNOT_CHECK


# --- Turning printed text into values ----------------------------------------

_AMOUNT = re.compile(r"^(\d[\d,]*(\.\d+)?|\.\d+)$")
_DATE_FORMATS = (
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y",
    "%Y-%m-%d", "%Y/%m/%d",
    "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y", "%d-%b-%y", "%d %b %y",
    "%b %d %Y", "%B %d %Y", "%d/%b/%Y",
)


def parse_amount(text: str | None) -> Decimal | None:
    """Turn '₹1,00,000.00' into Decimal('100000.00'). None if unreadable."""
    if text is None:
        return None
    value = re.sub(r"₹|rs\.?|inr|/-|\s", "", text, flags=re.IGNORECASE)
    negative = False
    if value.startswith("(") and value.endswith(")"):
        negative, value = True, value[1:-1]
    elif value[:1] in "+-−" and value:
        negative, value = value[0] != "+", value[1:]
    if not _AMOUNT.match(value) or not value.isascii():
        return None
    amount = Decimal(value.replace(",", ""))
    return -amount if negative else amount


def parse_rate(text: str | None) -> Decimal | None:
    """Turn '18 %' into Decimal('18')."""
    return parse_amount(text.replace("%", "")) if text else None


def parse_date(text: str | None) -> date | None:
    """Turn a printed date into a date, day first. None if unreadable."""
    if not text:
        return None
    value = " ".join(text.replace(",", " ").split())
    for pattern in _DATE_FORMATS:
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


def financial_year(day: date) -> str:
    """Return the April to March year, such as '2026-27'."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def clean_gstin(text: str | None) -> str | None:
    return re.sub(r"\s", "", text).upper() if text else None


def clean_number(text: str | None) -> str | None:
    """An invoice number in the form used to compare and find duplicates."""
    return text.strip().upper() if text and text.strip() else None


def rupees(amount: Decimal) -> str:
    """Format with Indian commas: ₹1,00,000 or ₹1,080.50."""
    whole, _, paise = f"{abs(amount):.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"{'-' if amount < 0 else ''}₹{tail}" + (f".{paise}" if paise != "00" else "")


def percent(rate: Decimal) -> str:
    return f"{rate.normalize():f}%"


def total_tax(invoice: Invoice) -> Decimal | None:
    """CGST + SGST + IGST. None if none is printed or one is unreadable."""
    printed = [text for text in (invoice.cgst, invoice.sgst, invoice.igst) if text is not None]
    amounts = [parse_amount(text) for text in printed]
    if not amounts or None in amounts:
        return None
    return sum(amounts, ZERO)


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
                hsn_prefixes=tuple(filter(None, row["hsn_prefixes"].split("|"))),
            )
            for row in csv.DictReader(file)
        )


# Other spellings seen on invoices, and names that changed.
_STATE_ALIASES = {
    "orissa": "21", "tamilnadu": "33", "pondicherry": "34", "uttaranchal": "05",
    "new delhi": "07", "nct of delhi": "07", "chattisgarh": "22", "jammu kashmir": "01",
    "andaman and nicobar islands": "35", "telengana": "36",
    "dadra and nagar haveli and daman and diu": "26",
}


def state_code(text: str | None, state_codes: dict[str, str]) -> str | None:
    """Find the code in 'Karnataka', '29', '29-Karnataka' or 'Karnataka (29)'.

    None if it is not recognised, or if the name and the number disagree.
    """
    if not text:
        return None
    numbers = re.findall(r"\d+", text)
    letters = re.sub(r"[^a-z ]", " ", text.lower().replace("&", " and "))
    name = " ".join(word for word in letters.split() if word not in ("state", "code"))
    by_name = {state.lower(): code for code, state in state_codes.items()} | _STATE_ALIASES
    found = {number.zfill(2) for number in numbers}
    if name:
        found.add(by_name.get(name, "unknown"))
    code = found.pop() if len(found) == 1 else None
    return code if code in state_codes else None


# --- GSTIN -------------------------------------------------------------------

_GSTIN_CHARACTERS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def gstin_check_character(first_14: str) -> str:
    """Work out the last character from the first 14 (PRD section 6)."""
    total = 0
    for position, character in enumerate(first_14):
        product = _GSTIN_CHARACTERS.index(character) * (1 + position % 2)
        total += product // 36 + product % 36
    return _GSTIN_CHARACTERS[(36 - total % 36) % 36]


def gstin_problem(gstin: str) -> str | None:
    """Say what is wrong with a cleaned GSTIN, or None if it is well formed."""
    if len(gstin) != 15:
        return f"has {len(gstin)} characters, not 15"
    if not _GSTIN.fullmatch(gstin):
        return "does not follow the GSTIN pattern"
    if gstin_check_character(gstin[:14]) != gstin[14]:
        return "has a wrong check digit, so at least one character is wrong"
    return None


# --- The 13 checks -----------------------------------------------------------


def _summary(
    check_id: str,
    failed: list[tuple[str, str]],
    unclear: list[tuple[str, str]],
    ok_message: str,
) -> CheckResult:
    """Join (field, message) pairs. A failure outranks something unreadable."""
    problems = failed + unclear
    if not problems:
        return CheckResult(check_id, PASS, ok_message)
    return CheckResult(
        check_id,
        FAIL if failed else CANNOT_CHECK,
        " ".join(dict.fromkeys(message for _, message in problems)),
        tuple(dict.fromkeys(field for field, _ in problems)),
    )


def _missing(name: str) -> tuple[str, str]:
    return name, f"{field_label(name)} was not found."


def _unreadable(name: str, value: str) -> tuple[str, str]:
    return name, f"{field_label(name)} “{value}” could not be understood."


def check_required_fields(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C1: Every required field in PRD section 7 is present."""
    names = [name for name in REQUIRED_FIELDS if not (getattr(invoice, name) or "").strip()]
    for index, line in enumerate(invoice.lines):
        names += [
            f"lines[{index}].{name}"
            for name in REQUIRED_LINE_FIELDS
            if not (getattr(line, name) or "").strip()
        ]
    failed = [_missing(name) for name in names]
    if not invoice.lines:
        failed.append(("lines", "No invoice lines were found."))
    return _summary("C1", failed, [], "All required fields are present.")


def check_gstin_format(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C2: Both GSTINs have the right format and check digit."""
    failed, unclear = [], []
    for name in ("supplier_gstin", "buyer_gstin"):
        gstin = clean_gstin(getattr(invoice, name))
        if not gstin:
            unclear.append(_missing(name))
        elif problem := gstin_problem(gstin):
            failed.append((name, f"{field_label(name)} {gstin} {problem}."))
    return _summary("C2", failed, unclear, "Both GSTINs are well formed.")


def check_state(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C3: Each GSTIN starts with a real state code that matches the printed state."""
    failed, unclear = [], []
    for party in ("supplier", "buyer"):
        gstin, printed = clean_gstin(getattr(invoice, f"{party}_gstin")), getattr(invoice, f"{party}_state")
        if not gstin:
            unclear.append(_missing(f"{party}_gstin"))
            continue
        code = gstin[:2]
        if code not in context.state_codes:
            failed.append((f"{party}_gstin", f"The {party}'s GSTIN starts with {code}, which is not a state code."))
        elif printed:
            printed_code = state_code(printed, context.state_codes)
            if printed_code is None:
                unclear.append(_unreadable(f"{party}_state", printed))
            elif printed_code != code and {printed_code, code} != {"25", "26"}:  # merged in 2020
                failed.append((
                    f"{party}_state",
                    f"The {party}'s GSTIN is from {context.state_codes[code]}, but the invoice says {printed}.",
                ))
    return _summary("C3", failed, unclear, "The state codes are real and match any printed state.")


def check_right_client(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C4: The buyer's GSTIN belongs to the selected client."""
    gstin = clean_gstin(invoice.buyer_gstin)
    if not gstin:
        return _summary("C4", [], [_missing("buyer_gstin")], "")
    failed = []
    if gstin not in context.client_gstins:
        failed.append(("buyer_gstin", f"The buyer's GSTIN {gstin} does not belong to the selected client."))
    return _summary("C4", failed, [], "The invoice is addressed to the selected client.")


def check_invoice_number(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C5: At most 16 characters: letters, numbers, - and /."""
    number = (invoice.invoice_number or "").strip()
    if not number:
        return _summary("C5", [], [_missing("invoice_number")], "")
    failed = []
    if len(number) > 16:
        failed.append(("invoice_number", f"The invoice number has {len(number)} characters. The limit is 16."))
    if not re.fullmatch(r"[A-Za-z0-9/-]+", number):
        failed.append(("invoice_number", f"The invoice number “{number}” may use only letters, numbers, - and /."))
    return _summary("C5", failed, [], "The invoice number follows the rules.")


def check_invoice_date(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C6: A valid date that is not in the future."""
    if not invoice.invoice_date:
        return _summary("C6", [], [_missing("invoice_date")], "")
    day = parse_date(invoice.invoice_date)
    if day is None:
        return _summary("C6", [("invoice_date", f"“{invoice.invoice_date}” is not a valid date.")], [], "")
    failed = []
    if day > context.today:
        failed.append(("invoice_date", f"The invoice date, {day:%d %b %Y}, is in the future."))
    elif day < date(2017, 7, 1):
        failed.append(("invoice_date", f"The invoice date, {day:%d %b %Y}, is before GST began."))
    return _summary("C6", failed, [], "The invoice date is valid.")


def _discount(line: InvoiceLine, gross: Decimal) -> Decimal | None:
    if line.discount is None:
        return ZERO
    if "%" in line.discount:
        rate = parse_rate(line.discount)
        return None if rate is None else gross * rate / 100
    return parse_amount(line.discount)


def check_line_maths(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C7: Quantity x price - discount = taxable value."""
    failed, unclear, checked = [], [], 0
    for index, line in enumerate(invoice.lines):
        if line.quantity is None or line.price is None:
            continue
        checked += 1
        where = f"lines[{index}]"
        quantity, price, taxable = map(parse_amount, (line.quantity, line.price, line.taxable_value))
        for name, value in (("quantity", quantity), ("price", price), ("taxable_value", taxable)):
            if value is None:
                printed = getattr(line, name)
                unclear.append(
                    _missing(f"{where}.{name}") if printed is None else _unreadable(f"{where}.{name}", printed)
                )
        if quantity is None or price is None or taxable is None:
            continue
        discount = _discount(line, quantity * price)
        if discount is None:
            unclear.append(_unreadable(f"{where}.discount", line.discount))
            continue
        expected = quantity * price - abs(discount)
        if abs(expected - taxable) > TOLERANCE:
            less = f" less {rupees(abs(discount))}" if discount else ""
            failed.append((
                f"{where}.taxable_value",
                f"Line {index + 1} looks wrong. {quantity.normalize():f} × {rupees(price)}{less} is "
                f"{rupees(expected)}, but the invoice shows {rupees(taxable)}.",
            ))
    if not checked:
        return CheckResult("C7", NOT_APPLICABLE, "No quantity and price are printed, so there is nothing to multiply.")
    return _summary("C7", failed, unclear, "Quantity × price − discount is right on every line.")


def check_tax_maths(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C8: Taxable value x GST rate = tax amount."""
    if invoice.reverse_charge:
        return CheckResult("C8", NOT_APPLICABLE, "Under reverse charge the buyer pays the tax, so a person checks it.")
    failed, unclear, values = [], [], []
    for index, line in enumerate(invoice.lines):
        where = f"lines[{index}]"
        taxable, rate = parse_amount(line.taxable_value), parse_rate(line.gst_rate)
        if taxable is None:
            unclear.append((f"{where}.taxable_value", f"Line {index + 1} has no readable taxable value."))
        if rate is None:
            unclear.append((f"{where}.gst_rate", f"Line {index + 1} has no readable GST rate."))
        if taxable is None or rate is None:
            continue
        values.append((taxable, rate))
        if line.tax_amount is None:
            continue
        tax, expected = parse_amount(line.tax_amount), taxable * rate / 100
        if tax is None:
            unclear.append(_unreadable(f"{where}.tax_amount", line.tax_amount))
        elif abs(expected - tax) > TOLERANCE:
            failed.append((
                f"{where}.tax_amount",
                f"Tax on line {index + 1} looks wrong. {percent(rate)} of {rupees(taxable)} is "
                f"{rupees(expected)}, but the invoice shows {rupees(tax)}.",
            ))
    if not invoice.lines:
        unclear.append(("lines", "No invoice lines were found."))

    if invoice.lines and len(values) == len(invoice.lines):
        expected = sum((taxable * rate / 100 for taxable, rate in values), ZERO)
        shown = total_tax(invoice)
        tax_fields = [name for name in ("cgst", "sgst", "igst") if getattr(invoice, name) is not None]
        if shown is None:
            if tax_fields:
                unclear.append((tax_fields[0], "The tax amounts could not be read."))
            elif expected:
                unclear.append(("igst", "No tax amounts were found."))
        elif abs(expected - shown) > TOLERANCE:
            rates = {rate for _, rate in values}
            base = sum((taxable for taxable, _ in values), ZERO)
            sum_text = (
                f"{percent(rates.pop())} of {rupees(base)} is {rupees(expected)}"
                if len(rates) == 1
                else f"The lines add up to {rupees(expected)} of tax"
            )
            message = f"Tax looks wrong. {sum_text}, but the invoice shows {rupees(shown)}."
            failed += [(name, message) for name in tax_fields]
    return _summary("C8", failed, unclear, "The tax amounts match the rates.")


def check_total(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C9: Taxable values + tax + other charges + round-off = invoice total."""
    failed, unclear = [], []
    taxable, total = parse_amount(invoice.total_taxable_value), parse_amount(invoice.invoice_total)
    if taxable is None:
        unclear.append(("total_taxable_value", "The total taxable value could not be read."))
    if total is None:
        unclear.append(("invoice_total", "The invoice total could not be read."))

    line_values = [parse_amount(line.taxable_value) for line in invoice.lines]
    if not line_values or None in line_values:
        unclear.append(("lines", "The line values could not all be read."))
    elif taxable is not None and abs(sum(line_values, ZERO) - taxable) > TOLERANCE:
        failed.append((
            "total_taxable_value",
            f"The lines add up to {rupees(sum(line_values, ZERO))}, but the total taxable value is {rupees(taxable)}.",
        ))

    extras = ZERO
    names = ("cess", "other_charges", "round_off")
    for name in names if invoice.reverse_charge else ("cgst", "sgst", "igst", *names):
        text = getattr(invoice, name)
        amount = parse_amount(text) if text is not None else ZERO
        if amount is None:
            unclear.append(_unreadable(name, text))
        else:
            extras += amount
    if taxable is not None and total is not None and not unclear and abs(taxable + extras - total) > TOLERANCE:
        failed.append((
            "invoice_total",
            f"The total looks wrong. The amounts add up to {rupees(taxable + extras)}, "
            f"but the invoice shows {rupees(total)}.",
        ))
    return _summary("C9", failed, unclear, "The amounts add up to the invoice total.")


def check_tax_type(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C10: Same state: equal CGST and SGST. Different state: IGST."""
    if invoice.reverse_charge:
        return CheckResult("C10", NOT_APPLICABLE, "Under reverse charge the buyer pays the tax, so a person checks it.")
    unclear, amounts = [], {}
    for name in ("cgst", "sgst", "igst"):
        text = getattr(invoice, name)
        amounts[name] = parse_amount(text) if text is not None else ZERO
        if amounts[name] is None:
            unclear.append(_unreadable(name, text))
    supplier = (clean_gstin(invoice.supplier_gstin) or "")[:2]
    if supplier not in context.state_codes:
        unclear.append(("supplier_gstin", "The supplier's state is not clear."))
    if invoice.place_of_supply:
        place, source = state_code(invoice.place_of_supply, context.state_codes), "place_of_supply"
    else:
        place, source = (clean_gstin(invoice.buyer_gstin) or "")[:2], "buyer_gstin"
    if place not in context.state_codes:
        unclear.append((source, "The place of supply is not clear."))
    if unclear:
        return _summary("C10", [], unclear, "")
    cgst, sgst, igst = amounts["cgst"], amounts["sgst"], amounts["igst"]
    if not (cgst or sgst or igst):
        return CheckResult("C10", NOT_APPLICABLE, "No tax is charged on this invoice.")

    failed = []
    if supplier == place:
        if igst:
            failed.append(("igst", f"Both sides are in {context.state_codes[place]}, so CGST and SGST apply, not IGST."))
        elif abs(cgst - sgst) > TOLERANCE:
            failed += [(name, f"CGST ({rupees(cgst)}) and SGST ({rupees(sgst)}) should be equal.")
                       for name in ("cgst", "sgst")]
    elif cgst or sgst:
        failed += [(name, f"The supply is from {context.state_codes[supplier]} to {context.state_codes[place]}, "
                          "so IGST applies, not CGST and SGST.") for name in ("cgst", "sgst")]
    return _summary("C10", failed, [], "The right type of tax is charged.")


def check_gst_rate(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C11: The rate was in force on the invoice date."""
    day = parse_date(invoice.invoice_date)
    if day is None:
        return _summary("C11", [], [("invoice_date", "The invoice date is needed to check the rate.")], "")
    failed, unclear = [], []
    if not invoice.lines:
        unclear.append(("lines", "No invoice lines were found."))
    for index, line in enumerate(invoice.lines):
        name, rate = f"lines[{index}].gst_rate", parse_rate(line.gst_rate)
        if rate is None:
            unclear.append((name, f"Line {index + 1} has no readable GST rate."))
            continue
        in_force = [
            row for row in context.rates
            if row.rate == rate and row.valid_from <= day and (row.valid_to is None or day <= row.valid_to)
        ]
        hsn = re.sub(r"\s", "", line.hsn_code or "")
        if not in_force:
            failed.append((name, f"{percent(rate)} is not in our table of GST rates for {day:%d %b %Y}."))
        elif not any(not row.hsn_prefixes or hsn.startswith(row.hsn_prefixes) for row in in_force):
            failed.append((
                name,
                f"On {day:%d %b %Y}, {percent(rate)} applied only to a few goods, and HSN code "
                f"{hsn or '(not found)'} is not one of them.",
            ))
    return _summary("C11", failed, unclear, "Every GST rate was in force on the invoice date.")


def check_hsn_code(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C12: Present, numeric, and 4, 6 or 8 digits long."""
    failed, unclear = [], []
    if not invoice.lines:
        unclear.append(("lines", "No invoice lines were found."))
    for index, line in enumerate(invoice.lines):
        name, code = f"lines[{index}].hsn_code", re.sub(r"\s", "", line.hsn_code or "")
        if not code:
            unclear.append(_missing(name))
        elif not re.fullmatch(r"[0-9]{4}|[0-9]{6}|[0-9]{8}", code):
            failed.append((name, f"HSN code “{code}” on line {index + 1} should have 4, 6 or 8 digits."))
    return _summary("C12", failed, unclear, "Every HSN or SAC code has a valid length.")


def check_duplicate(invoice: Invoice, context: CheckContext) -> CheckResult:
    """C13: No other invoice has the same supplier, number and financial year."""
    if duplicate_key(invoice) is None:
        return _summary("C13", [], [("invoice_number", "The supplier GSTIN, number and date are needed "
                                                       "to look for duplicates.")], "")
    failed = []
    if context.duplicate_of:
        failed.append(("invoice_number", f"This looks like a duplicate of {context.duplicate_of}."))
    return _summary("C13", failed, [], "No duplicate was found.")


def duplicate_key(invoice: Invoice) -> tuple[str, str, str] | None:
    """Supplier GSTIN, invoice number and financial year. None if any is unclear."""
    gstin, number = clean_gstin(invoice.supplier_gstin), clean_number(invoice.invoice_number)
    day = parse_date(invoice.invoice_date)
    return (gstin, number, financial_year(day)) if gstin and number and day else None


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

CHECK_NAMES = {
    "C1": "Required fields", "C2": "GSTIN format", "C3": "State", "C4": "Right client",
    "C5": "Invoice number", "C6": "Date", "C7": "Line maths", "C8": "Tax maths", "C9": "Total",
    "C10": "Tax type", "C11": "GST rate", "C12": "HSN/SAC code", "C13": "Duplicate",
}


def run_checks(invoice: Invoice, context: CheckContext) -> list[CheckResult]:
    """Run every check, in order. A check that breaks can never count as a pass."""
    results = []
    for check_id, check in ALL_CHECKS.items():
        try:
            results.append(check(invoice, context))
        except Exception:
            log.exception("Check %s stopped with an error", check_id)
            results.append(CheckResult(check_id, CANNOT_CHECK, "This check stopped with an error."))
    return results


# --- Comparing and deciding --------------------------------------------------

_AMOUNT_FIELDS = ("total_taxable_value", "invoice_total")
_OPTIONAL_AMOUNTS = ("cgst", "sgst", "igst", "cess", "other_charges", "round_off")
_LINE_AMOUNTS = ("quantity", "price", "taxable_value", "tax_amount")


def _same_amount(a: str | None, b: str | None, blank_is_zero: bool = False) -> bool:
    if blank_is_zero:
        a, b = a or "0", b or "0"
    if a is None or b is None:
        return a is b
    left, right = parse_amount(a), parse_amount(b)
    return a.strip() == b.strip() if left is None or right is None else left == right


def compare_reads(read_a: Invoice, read_b: Invoice, state_codes: dict[str, str]) -> list[str]:
    """Name the fields where the two reads differ, for every field a check uses.

    '1,00,000.00' and '100000' count as the same. Names and descriptions are not
    compared, because no check depends on their exact spelling.
    """
    different = []

    def compare(name: str, same: bool) -> None:
        if not same:
            different.append(name)

    for name in ("supplier_gstin", "buyer_gstin"):
        compare(name, clean_gstin(getattr(read_a, name)) == clean_gstin(getattr(read_b, name)))
    for name in ("supplier_state", "buyer_state", "place_of_supply"):
        a, b = getattr(read_a, name), getattr(read_b, name)
        compare(name, a == b or (state_code(a, state_codes) or a) == (state_code(b, state_codes) or b))
    compare("invoice_number", clean_number(read_a.invoice_number) == clean_number(read_b.invoice_number))
    dates = parse_date(read_a.invoice_date), parse_date(read_b.invoice_date)
    compare("invoice_date", dates[0] == dates[1] if any(dates) else read_a.invoice_date == read_b.invoice_date)
    for name in _AMOUNT_FIELDS:
        compare(name, _same_amount(getattr(read_a, name), getattr(read_b, name)))
    for name in _OPTIONAL_AMOUNTS:
        compare(name, _same_amount(getattr(read_a, name), getattr(read_b, name), blank_is_zero=True))
    for name in ("reverse_charge", "handwritten", "export_or_sez"):
        compare(name, bool(getattr(read_a, name)) == bool(getattr(read_b, name)))

    if len(read_a.lines) != len(read_b.lines):
        return [*different, "lines"]
    for index, (a, b) in enumerate(zip(read_a.lines, read_b.lines)):
        where = f"lines[{index}]"
        compare(f"{where}.hsn_code", re.sub(r"\s", "", a.hsn_code or "") == re.sub(r"\s", "", b.hsn_code or ""))
        compare(f"{where}.gst_rate", _same_amount((a.gst_rate or "").replace("%", ""), (b.gst_rate or "").replace("%", "")))
        for name in _LINE_AMOUNTS:
            compare(f"{where}.{name}", _same_amount(getattr(a, name), getattr(b, name)))
        compare(
            f"{where}.discount",
            ("%" in (a.discount or "")) == ("%" in (b.discount or ""))
            and _same_amount((a.discount or "0").replace("%", ""), (b.discount or "0").replace("%", "")),
        )
    return different


def decide(invoice: Invoice, results: list[CheckResult], differences: list[str]) -> Decision:
    """Passed only if there is no doubt at all. Otherwise Needs review."""
    reasons = []
    if invoice.single_invoice is not True:
        reasons.append("The file may not be one single tax invoice.")
    if invoice.reverse_charge:
        reasons.append("The invoice is under reverse charge.")
    if invoice.handwritten is not False:
        reasons.append("The invoice may be handwritten.")
    if invoice.export_or_sez is not False:
        reasons.append("The invoice may be for an export or SEZ supply.")
    if differences:
        reasons.append("The two AI reads differ on: " + ", ".join(map(field_label, differences)) + ".")
    reasons += [r.message for r in results if r.outcome in (FAIL, CANNOT_CHECK)]
    if {r.check_id for r in results} != set(ALL_CHECKS):
        reasons.append("Not every check was run.")
    return Decision(Status.NEEDS_REVIEW if reasons else Status.PASSED, tuple(dict.fromkeys(reasons)))
