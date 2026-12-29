"""Tests for C1 to C13: a pass, failures and edge cases for each."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from conftest import CLIENT, OTHER_STATE, SUPPLIER

from gstcheck import checks
from gstcheck.checks import ALL_CHECKS, compare_reads, decide, parse_amount, parse_date, run_checks, state_code
from gstcheck.models import CheckResult, Outcome, Status, with_field

PASS, FAIL, NA, CANNOT = Outcome.PASS, Outcome.FAIL, Outcome.NOT_APPLICABLE, Outcome.CANNOT_CHECK


def change(invoice, **changes):
    for name, value in changes.items():
        invoice = with_field(invoice, name.replace("line_", "lines[0].", 1) if name.startswith("line_") else name, value)
    return invoice


def test_correct_invoice_passes_everything(invoice, context):
    results = run_checks(invoice, context)
    assert [r.check_id for r in results] == list(ALL_CHECKS)
    assert {r.outcome for r in results} == {PASS}, [r.message for r in results if r.outcome != PASS]
    assert decide(invoice, results, []).status == Status.PASSED


@pytest.mark.parametrize("check_id, changes, outcome", [
    ("C1", {"supplier_name": None}, FAIL),
    ("C1", {"supplier_name": "  "}, FAIL),
    ("C1", {"line_hsn_code": None}, FAIL),
    ("C1", {"place_of_supply": None}, PASS),
    ("C2", {"supplier_gstin": SUPPLIER.lower()}, PASS),
    ("C2", {"supplier_gstin": SUPPLIER[:14] + ("A" if SUPPLIER[14] != "A" else "B")}, FAIL),
    ("C2", {"supplier_gstin": SUPPLIER[:14]}, FAIL),
    ("C2", {"supplier_gstin": SUPPLIER + "X"}, FAIL),
    ("C2", {"buyer_gstin": None}, CANNOT),
    ("C3", {"supplier_state": None}, PASS),
    ("C3", {"supplier_state": "Kerala"}, FAIL),
    ("C3", {"supplier_state": "Atlantis"}, CANNOT),
    ("C3", {"supplier_gstin": "28" + SUPPLIER[2:]}, FAIL),
    ("C4", {"buyer_gstin": OTHER_STATE}, FAIL),
    ("C4", {"buyer_gstin": None}, CANNOT),
    ("C5", {"invoice_number": "A" * 16}, PASS),
    ("C5", {"invoice_number": "A" * 17}, FAIL),
    ("C5", {"invoice_number": "INV#1"}, FAIL),
    ("C6", {"invoice_date": "29/12/2026"}, PASS),
    ("C6", {"invoice_date": "30/12/2026"}, FAIL),
    ("C6", {"invoice_date": "31/02/2026"}, FAIL),
    ("C6", {"invoice_date": "01/01/2016"}, FAIL),
    ("C6", {"invoice_date": None}, CANNOT),
    ("C7", {"line_quantity": None}, NA),
    ("C7", {"line_quantity": "49"}, FAIL),
    ("C7", {"line_price": "220", "line_discount": "1,000"}, PASS),
    ("C7", {"line_price": "250", "line_discount": "20%"}, PASS),
    ("C7", {"line_quantity": "many"}, CANNOT),
    ("C8", {"line_taxable_value": "10,001.00"}, PASS),
    ("C8", {"cgst": "540", "sgst": "540", "line_tax_amount": "1,080"}, FAIL),
    ("C8", {"line_tax_amount": None}, PASS),
    ("C8", {"cgst": None, "sgst": None}, CANNOT),
    ("C8", {"line_gst_rate": "?"}, CANNOT),
    ("C9", {"invoice_total": "11,801.00"}, PASS),
    ("C9", {"invoice_total": "11,801.01"}, FAIL),
    ("C9", {"invoice_total": "11,799.60", "round_off": "(0.40)"}, PASS),
    ("C9", {"invoice_total": "12,300", "other_charges": "500"}, PASS),
    ("C9", {"total_taxable_value": "9,000"}, FAIL),
    ("C9", {"invoice_total": None}, CANNOT),
    ("C10", {"cgst": None, "sgst": None, "igst": "1,800"}, FAIL),
    ("C10", {"cgst": "1,000", "sgst": "800"}, FAIL),
    ("C10", {"place_of_supply": "Tamil Nadu"}, FAIL),
    ("C10", {"place_of_supply": "33", "cgst": None, "sgst": None, "igst": "1,800"}, PASS),
    ("C10", {"place_of_supply": None}, PASS),
    ("C10", {"place_of_supply": "29-Kerala"}, CANNOT),
    ("C10", {"cgst": "0", "sgst": "0"}, NA),
    ("C11", {"line_gst_rate": "28%"}, FAIL),
    ("C11", {"line_gst_rate": "28%", "invoice_date": "21/09/2025"}, PASS),
    ("C11", {"line_gst_rate": "28%", "invoice_date": "22/09/2025"}, FAIL),
    ("C11", {"line_gst_rate": "40%", "invoice_date": "21/09/2025"}, FAIL),
    ("C11", {"line_gst_rate": "12%"}, FAIL),
    ("C11", {"line_gst_rate": "12%", "line_hsn_code": "69010010"}, PASS),
    ("C11", {"line_gst_rate": "28%", "line_hsn_code": "2402", "invoice_date": "31/01/2026"}, PASS),
    ("C11", {"line_gst_rate": "28%", "line_hsn_code": "2402", "invoice_date": "01/02/2026"}, FAIL),
    ("C11", {"invoice_date": None}, CANNOT),
    ("C12", {"line_hsn_code": "48025690"}, PASS),
    ("C12", {"line_hsn_code": "48025"}, FAIL),
    ("C12", {"line_hsn_code": "48O2"}, FAIL),
    ("C12", {"line_hsn_code": None}, CANNOT),
    ("C13", {"invoice_number": None}, CANNOT),
])
def test_check(invoice, context, check_id, changes, outcome):
    result = ALL_CHECKS[check_id](change(invoice, **changes), context)
    assert result.outcome == outcome, result.message
    assert result.message
    if outcome in (FAIL, CANNOT):
        assert result.fields


def test_duplicate_fails(invoice, context):
    assert ALL_CHECKS["C13"](invoice, replace(context, duplicate_of="old.pdf")).outcome == FAIL


def test_message_from_the_prd(invoice, context):
    wrong = change(invoice, cgst="540", sgst="540", line_tax_amount=None)
    assert ALL_CHECKS["C8"](wrong, context).message == (
        "Tax looks wrong. 18% of ₹10,000 is ₹1,800, but the invoice shows ₹1,080."
    )


def test_no_lines_never_passes(invoice, context):
    empty = invoice.model_copy(update={"lines": []})
    assert decide(empty, run_checks(empty, context), []).status == Status.NEEDS_REVIEW


@pytest.mark.parametrize("text, value", [
    ("₹1,00,000.00", "100000.00"), ("Rs. 500/-", "500"), ("(0.40)", "-0.40"), ("-0.40", "-0.40"),
    ("INR 12", "12"), (".5", "0.5"), ("1.000,00", None), ("abc", None), ("", None), ("NaN", None), ("१२", None),
])
def test_parse_amount(text, value):
    assert parse_amount(text) == (None if value is None else Decimal(value))


@pytest.mark.parametrize("text", [
    "05/11/2026", "5-11-2026", "05.11.26", "2026-11-05", "05-Nov-2026", "5 November 2026", "Nov 5, 2026",
])
def test_parse_date(text):
    assert parse_date(text) == date(2026, 11, 5)


def test_financial_year():
    assert checks.financial_year(date(2026, 3, 31)) == "2025-26"
    assert checks.financial_year(date(2026, 4, 1)) == "2026-27"


@pytest.mark.parametrize("text, code", [
    ("Karnataka", "29"), ("29", "29"), ("State Code: 29", "29"), ("KARNATAKA (29)", "29"), ("Jammu & Kashmir", "01"),
    ("7-Delhi", "07"), ("Orissa", "21"), ("29-Kerala", None), ("77", None), ("", None),
])
def test_state_code(context, text, code):
    assert state_code(text, context.state_codes) == code


def test_published_gstin_sample_and_changed_characters():
    good = "27AAPFU0939F1ZV"
    assert checks.gstin_problem(good) is None
    for position in range(14):
        for character in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ".replace(good[position], ""):
            assert checks.gstin_problem(good[:position] + character + good[position + 1:])


def test_check_character_can_be_zero():
    found = {checks.gstin_check_character(f"29ZZZCA{number:04d}A1Z") for number in range(2000)}
    assert len(found) == 36


def test_same_values_written_differently_are_equal(invoice, context):
    other = change(invoice, total_taxable_value="10000", invoice_date="5 Nov 2026", supplier_state="29",
                   igst="0.00", line_gst_rate="18.00", supplier_name="ASHA PAPER WORKS.")
    assert compare_reads(invoice, other, context.state_codes) == []


@pytest.mark.parametrize("changes, name", [
    ({"invoice_total": "11,300.00"}, "invoice_total"), ({"supplier_gstin": CLIENT}, "supplier_gstin"),
    ({"line_gst_rate": "5%"}, "lines[0].gst_rate"), ({"line_quantity": None}, "lines[0].quantity"),
    ({"igst": "5"}, "igst"),
])
def test_different_values_are_named(invoice, context, changes, name):
    assert compare_reads(invoice, change(invoice, **changes), context.state_codes) == [name]


@pytest.mark.parametrize("changes", [
    {"handwritten": True}, {"handwritten": None}, {"export_or_sez": True}, {"export_or_sez": None},
    {"reverse_charge": True}, {"single_invoice": False}, {"single_invoice": None},
])
def test_any_doubt_means_needs_review(invoice, context, changes):
    doubtful = invoice.model_copy(update=changes)
    assert decide(doubtful, run_checks(doubtful, context), []).status == Status.NEEDS_REVIEW


def test_differences_and_missing_checks_mean_needs_review(invoice, context):
    results = run_checks(invoice, context)
    assert decide(invoice, results, ["cgst"]).status == Status.NEEDS_REVIEW
    assert decide(invoice, results[:-1], []).status == Status.NEEDS_REVIEW
    assert decide(invoice, [], []).status == Status.NEEDS_REVIEW


def test_a_broken_check_means_needs_review(invoice, context, monkeypatch):
    def broken(invoice, context) -> CheckResult:
        raise RuntimeError

    monkeypatch.setitem(checks.ALL_CHECKS, "C5", broken)
    results = run_checks(invoice, context)
    assert results[4].outcome == CANNOT
    assert decide(invoice, results, []).status == Status.NEEDS_REVIEW
