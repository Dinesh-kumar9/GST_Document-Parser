"""Makes the Excel file."""

import io
import json
import sqlite3
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from gstcheck import store
from gstcheck.checks import CHECK_NAMES, parse_amount
from gstcheck.gstr2b import Report
from gstcheck.models import Invoice, InvoiceLine, field_label

NOTE = ("“Passed” is not tax advice. This file does not show that a GSTIN is active, that the right rate or HSN "
        "code was used, or that tax credit can be claimed.")
AMOUNTS = {
    "total_taxable_value", "cgst", "sgst", "igst", "cess", "other_charges", "round_off", "invoice_total",
    "quantity", "price", "taxable_value", "tax_amount",
}
YES_NO = {True: "Yes", False: "No", None: ""}


def to_excel(invoices: list[sqlite3.Row], credit: Report | None = None) -> bytes:
    """Return an .xlsx file with fields, status, reasons and the match with GSTR-2B."""
    book = Workbook()
    summary, lines, checks = book.active, book.create_sheet("Lines"), book.create_sheet("Checks")
    summary.title = "Invoices"
    fields = [name for name in Invoice.model_fields if name != "lines"]
    line_fields = list(InvoiceLine.model_fields)
    _header(summary, ["File", "Status", "Reasons when checked", *map(field_label, fields)])
    _header(lines, ["File", "Line", *map(field_label, line_fields)])
    _header(checks, ["File", "Check", "Name", "Result", "Reason"])

    for row in invoices:
        invoice, name = store.fields_of(row), row["filename"]
        _row(summary, [name, row["status"], "\n".join(json.loads(row["reasons"])),
                       *(_value(field, getattr(invoice, field)) for field in fields)])
        for index, line in enumerate(invoice.lines, start=1):
            _row(lines, [name, index, *(_value(field, getattr(line, field)) for field in line_fields)])
        for check in store.checks_of(row):
            _row(checks, [name, check.check_id, CHECK_NAMES[check.check_id], check.outcome, check.message])

    sheets = [(summary, "C"), (lines, "C"), (checks, "E")]
    if credit:
        sheets.append((matches := book.create_sheet("Tax credit"), "G"))
        _header(matches, ["File", "Result", "Supplier", "GST on the bill", "GST in GSTR-2B", "Credit at risk", "Reason"])
        for line in credit.lines:
            _row(matches, [line.bill.filename, line.match, line.bill.invoice.supplier_name, line.tax, line.reported,
                           line.at_risk, line.message])
        for entry in credit.no_bill:
            _row(matches, ["(no bill here)", "Only in GSTR-2B", entry.supplier_name, None, entry.tax, None,
                           f"Invoice {entry.number}, {entry.day:%d %b %Y}. Ask for the bill, or check that it is yours."])

    for sheet, wide in sheets:
        for index in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(index)].width = 20
        sheet.column_dimensions[wide].width = 60
        sheet.auto_filter.ref = sheet.dimensions
    summary.append([])
    _row(summary, [NOTE])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _value(name: str, value: str | bool | None) -> str | Decimal | None:
    """Amounts become numbers if they can be read. Everything else stays as printed."""
    if isinstance(value, bool) or (value is None and name not in AMOUNTS):
        return YES_NO[value]
    if name in AMOUNTS and (amount := parse_amount(value)) is not None:
        return amount
    return value


def _header(sheet: Worksheet, titles: list[str]) -> None:
    sheet.append(titles)
    for cell in sheet[1]:
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="E0F0F4")
    sheet.freeze_panes = "B2"


def _row(sheet: Worksheet, values: list) -> None:
    number = sheet.max_row + 1
    for column, value in enumerate(values, start=1):
        cell: Cell = sheet.cell(number, column)
        if isinstance(value, str):
            cell.value = ILLEGAL_CHARACTERS_RE.sub("", str(value))
            cell.data_type = "s"  # keep "=..." as text, so it cannot run as a formula
            cell.quotePrefix = value.startswith(("=", "+", "-", "@"))
            cell.alignment = Alignment(wrap_text="\n" in value, vertical="top")
        else:
            cell.value = value
            cell.alignment = Alignment(vertical="top")
            if isinstance(value, Decimal):
                cell.number_format = "#,##0.00"
