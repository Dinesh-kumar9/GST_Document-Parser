"""Tests of matching with GSTR-2B: one change at a time from a bill and an entry that agree."""

import json
from datetime import date
from decimal import Decimal

import pytest
from conftest import CLIENT, OTHER_STATE, SUPPLIER, make_gstin

from gstcheck import pipeline, store
from gstcheck.checks import run_checks
from gstcheck.gstr2b import (
    BadStatementError,
    Bill,
    Match,
    claim_by,
    match_all,
    messages,
    read_statement,
    stopped,
)
from gstcheck.models import Status, with_field

GSTINS = frozenset({CLIENT, OTHER_STATE})


def entry(**changes) -> dict:
    return {"inum": "APW/26-27/101", "typ": "R", "dt": "05-11-2026", "val": 11800, "txval": 10000, "igst": 0,
            "cgst": 900, "sgst": 900, "cess": 0, "rev": "N", "itcavl": "Y", "rsn": ""} | changes


def statement_file(*items: dict, ctin: str = SUPPLIER, gstin: str = CLIENT, period: str = "112026", **documents) -> bytes:
    b2b = [{"ctin": ctin, "trdnm": "Asha Paper Works", "inv": list(items)}] if items else []
    return json.dumps({"data": {"gstin": gstin, "rtnprd": period, "docdata": {"b2b": b2b} | documents}}).encode()


def bill(invoice, context, number: int = 1, status: Status = Status.PASSED, **fields) -> Bill:
    for name, value in fields.items():
        invoice = with_field(invoice, name, value)
    return Bill(number, f"{number}.pdf", status, invoice, tuple(run_checks(invoice, context)))


def only(bills, *files):
    return match_all(bills, [read_statement(file) for file in files], GSTINS).lines[0]


def test_a_bill_that_agrees(invoice, context):
    report = match_all([bill(invoice, context)], [read_statement(statement_file(entry()))], GSTINS)
    line = report.lines[0]
    assert (line.match, line.matched, line.at_risk, line.ask) == (Match.MATCHED, 1800, 0, None)
    assert report.no_bill == () and messages(report, "Demo Traders") == []


def test_paise_do_not_matter(invoice, context):
    assert only([bill(invoice, context)], statement_file(entry(cgst=900.4, sgst=899.7))).match == Match.MATCHED


@pytest.mark.parametrize("changes, match, matched, at_risk, words", [
    ({"cgst": 700, "sgst": 700, "txval": 7777}, Match.AMOUNTS_DIFFER, 1400, 400, "₹1,800"),
    ({"cgst": 1000, "sgst": 1000}, Match.AMOUNTS_DIFFER, 1800, 0, "₹2,000"),          # never more than the bill
    ({"cgst": 0, "sgst": 0, "igst": 1800}, Match.AMOUNTS_DIFFER, 0, 1800, "reported IGST"),
    ({"itcavl": "N", "rsn": "C"}, Match.NOT_AVAILABLE, 0, 1800, "deadline"),
    ({"inum": "APW/26-27/0101"}, Match.DETAILS_DIFFER, 0, 1800, "another invoice number"),
    ({"dt": "06-11-2026"}, Match.DETAILS_DIFFER, 1800, 0, "the date"),
    ({"txval": 9000}, Match.DETAILS_DIFFER, 1800, 0, "the taxable value"),
    ({"inum": "X/9", "txval": 5}, Match.NOT_REPORTED, 0, 1800, "November 2026"),
])
def test_one_difference(invoice, context, changes, match, matched, at_risk, words):
    line = only([bill(invoice, context)], statement_file(entry(**changes)))
    assert (line.match, line.matched, line.at_risk) == (match, matched, at_risk)
    assert words in line.message


def test_another_supplier_gstin_is_a_possible_match(invoice, context):
    line = only([bill(invoice, context)], statement_file(entry(), ctin=make_gstin("29", "ZZZCX9999X")))
    assert line.match == Match.DETAILS_DIFFER and "another supplier GSTIN" in line.message


def test_reported_for_the_clients_other_gstin(invoice, context):
    line = only([bill(invoice, context)], statement_file(entry(), gstin=OTHER_STATE))
    assert (line.match, line.at_risk) == (Match.DETAILS_DIFFER, 1800) and OTHER_STATE in line.message


def test_without_the_right_month_nothing_is_called_at_risk(invoice, context):
    report = match_all([bill(invoice, context)], [read_statement(statement_file(period="102026"))], GSTINS)
    assert report.lines[0].match == Match.NO_STATEMENT
    assert (report.total("at_risk"), report.unknown) == (0, 1800)


def test_reported_in_a_later_month(invoice, context):
    assert only([bill(invoice, context)], statement_file(entry(), period="122026")).match == Match.MATCHED


def test_a_duplicate_is_counted_once_and_rejected_bills_are_left_out(invoice, context):
    two = [bill(invoice, context, 1), bill(invoice, context, 2, Status.NEEDS_REVIEW)]
    report = match_all(two, [read_statement(statement_file(entry()))], GSTINS)
    assert [line.match for line in report.lines] == [Match.MATCHED, Match.DUPLICATE]
    assert report.total("matched") == 1800
    rejected = match_all([bill(invoice, context, 1, Status.REJECTED)], [read_statement(statement_file(entry()))], GSTINS)
    assert rejected.lines == () and len(rejected.no_bill) == 1


def test_a_near_match_never_takes_another_bills_entry(invoice, context):
    near = bill(invoice, context, 1, invoice_number="APW/26-27/1O1")
    exact = bill(invoice, context, 2)
    report = match_all([near, exact], [read_statement(statement_file(entry()))], GSTINS)
    assert [line.match for line in report.lines] == [Match.NOT_REPORTED, Match.MATCHED]


def test_two_possible_matches_are_not_guessed(invoice, context):
    file = statement_file(entry(inum="A1"), entry(inum="A2"))
    assert only([bill(invoice, context)], file).match == Match.NOT_REPORTED


@pytest.mark.parametrize("name, value", [("buyer_gstin", SUPPLIER), ("supplier_gstin", None), ("cgst", "9oo")])
def test_bills_that_need_a_person(invoice, context, name, value):
    line = only([bill(invoice, context, **{name: value})], statement_file(entry()))
    assert (line.match, line.at_risk) == (Match.SEPARATE, 0)


def test_reverse_charge_is_separate_and_its_entry_is_not_a_missing_bill(invoice, context):
    reverse = Bill(1, "a.pdf", Status.APPROVED, invoice.model_copy(update={"reverse_charge": True}))
    report = match_all([reverse], [read_statement(statement_file(entry(rev="Y")))], GSTINS)
    assert report.lines[0].match == Match.SEPARATE and report.no_bill == ()


def test_the_message_names_the_side_that_is_probably_wrong(invoice, context):
    file = read_statement(statement_file(entry()))
    good = match_all([bill(invoice, context, cgst="950", sgst="950", total_taxable_value="10,555.56",
                           invoice_total="12,455.56")], [file], GSTINS)
    assert "₹1,900" in messages(good, "Demo Traders")[0].text
    wrong_bill = messages(match_all([bill(invoice, context, cgst="950", sgst="950")], [file], GSTINS), "D")[0].text
    assert "send a corrected one" in wrong_bill
    missing = messages(match_all([bill(invoice, context)], [read_statement(statement_file())], GSTINS), "D")[0].text
    assert "report it in your GSTR-1" in missing


def test_money_stopped_before_payment(invoice, context):
    too_much = {"invoice_total": "12,800.00"}
    assert stopped(bill(invoice, context, status=Status.NEEDS_REVIEW, **too_much)) == Decimal("1000")
    assert stopped(bill(invoice, context, status=Status.APPROVED, **too_much)) == 0  # a person accepted it
    assert stopped(bill(invoice, context)) == 0


@pytest.mark.parametrize("day, last", [
    (date(2026, 3, 31), date(2026, 11, 30)), (date(2026, 4, 1), date(2027, 11, 30)),
    (date(2027, 1, 5), date(2027, 11, 30)),
])
def test_last_day_to_claim(day, last):
    assert claim_by(day) == last


# --- Reading the file ----------------------------------------------------------


def test_an_amendment_replaces_the_first_report():
    amended = {"ctin": SUPPLIER, "trdnm": "Asha", "inv": [entry(inum="NEW/1", oinum="APW/26-27/101", oidt="05-11-2026")]}
    assert [item.number for item in read_statement(statement_file(entry(), b2ba=[amended])).entries] == ["NEW/1"]


def test_amounts_given_only_for_each_line():
    item = {"inum": "1", "dt": "05-11-2026", "items": [{"txval": 100, "igst": 18}, {"txval": 50.5, "igst": 9.09}]}
    found = read_statement(statement_file(item)).entries[0]
    assert (found.taxable, found.igst, found.cgst) == (Decimal("150.5"), Decimal("27.09"), 0)


@pytest.mark.parametrize("content", [
    b"", b"%PDF-1.4", b"[]", b"{}", b"null", b"\xff\xfe", b"[" * 100_000, statement_file(period="132026"),
    statement_file(entry(cgst="NaN")), statement_file(entry(cgst="1e999999")), statement_file(entry(txval="ten")),
    statement_file(entry(dt="31-02-2026")), statement_file(entry(inum="")), statement_file(entry(), ctin="<script>"),
    statement_file(entry()).replace(b"900", b"Infinity"),
], ids=range(15))
def test_files_that_are_refused(content):
    with pytest.raises(BadStatementError):
        read_statement(content)


def test_a_file_is_saved_once_and_only_for_its_client(connection, client):
    pipeline.add_statement(connection, client, statement_file(entry()))
    pipeline.add_statement(connection, client, statement_file(entry(), entry(inum="2")))
    saved = store.list_statements(connection, client)
    assert len(saved) == 1 and saved[0] == read_statement(statement_file(entry(), entry(inum="2")))
    with pytest.raises(BadStatementError, match="not one of this client"):
        pipeline.add_statement(connection, client, statement_file(entry(), gstin=OTHER_STATE))
