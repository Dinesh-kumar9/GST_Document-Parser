"""Tests for the whole flow, using a fake AI so no quota is used."""

import io
import json

import pytest
from conftest import SUPPLIER, FakeReader, picture
from openpyxl import load_workbook
from PIL import Image
from reportlab.pdfgen import canvas

from gstcheck import pipeline, store
from gstcheck.export import to_excel
from gstcheck.files import BadFileError, to_pages
from gstcheck.models import Status, with_field
from gstcheck.readers.base import QuotaError


def process(connection, client, a, b, content=None, name="one.png") -> dict:
    invoice_id = pipeline.process_and_save(connection, client, name, content or picture(), a, b)
    return store.get_invoice(connection, invoice_id)


def test_correct_invoice_passes(connection, client, invoice):
    row = process(connection, client, FakeReader("a", invoice), FakeReader("b", invoice))
    assert (row["status"], json.loads(row["reasons"])) == (Status.PASSED, [])


@pytest.mark.parametrize("a_works, b_works", [(True, False), (False, True), (False, False)])
def test_failed_read_means_needs_review(connection, client, invoice, a_works, b_works):
    row = process(connection, client, FakeReader("a", invoice if a_works else None), FakeReader("b", invoice if b_works else None))
    assert row["status"] == Status.NEEDS_REVIEW
    assert "could not read" in row["reasons"]


def test_different_reads_mean_needs_review(connection, client, invoice):
    other = with_field(invoice, "invoice_total", "11,800.50")  # within the rounding limit, so no check fails
    row = process(connection, client, FakeReader("a", invoice), FakeReader("b", other))
    assert row["status"] == Status.NEEDS_REVIEW
    assert "Invoice total" in row["reasons"]


def test_duplicate_and_same_file(connection, client, invoice):
    readers = FakeReader("a", invoice), FakeReader("b", invoice)
    first = process(connection, client, *readers)
    with pytest.raises(pipeline.AlreadyAdded):
        process(connection, client, *readers)
    second = process(connection, client, *readers, content=picture("grey"), name="two.png")
    assert first["status"] == Status.PASSED
    assert second["status"] == Status.NEEDS_REVIEW
    assert "duplicate of one.png" in second["reasons"]


def test_rejected_invoice_is_not_a_duplicate(connection, client, invoice):
    bad = with_field(invoice, "invoice_total", "1")
    row = process(connection, client, FakeReader("a", bad), FakeReader("b", bad))
    pipeline.reject(connection, row["id"], "Asha")
    again = process(connection, client, FakeReader("c", invoice), FakeReader("d", invoice), content=picture("grey"))
    assert again["status"] == Status.PASSED


def test_ai_answers_are_saved_and_reused(connection, client, invoice):
    a, b = FakeReader("a", invoice), FakeReader("b", error=QuotaError("limit"))
    with pytest.raises(QuotaError):
        process(connection, client, a, b)
    assert store.list_invoices(connection, client) == []  # not marked as failed
    process(connection, client, a, FakeReader("b", invoice))
    assert a.calls == 1  # the answer from before the limit was kept


def test_corrected_values_are_checked_again(connection, client, invoice):
    misread = with_field(invoice, "invoice_total", "17,800.00")
    row = process(connection, client, FakeReader("a", misread), FakeReader("b", invoice))
    assert pipeline.approve(connection, row["id"], "Asha", invoice) == Status.CORRECTED
    after = store.get_invoice(connection, row["id"])
    assert store.fields_of(after) == invoice
    assert {check.outcome for check in store.checks_of(after)} == {"pass"}


def test_audit_keeps_old_and_new_values(connection, client, invoice):
    misread = with_field(invoice, "lines[0].taxable_value", "70,000.00")
    row = process(connection, client, FakeReader("a", misread), FakeReader("b", invoice))
    pipeline.approve(connection, row["id"], "Asha", invoice)
    audit = store.audit_of(connection, row["id"])
    assert audit[0]["model"] == "a + b"
    change = audit[-1]
    assert (change["person"], change["field"], change["old_value"], change["new_value"]) == (
        "Asha", "lines[0].taxable_value", "70,000.00", "10,000.00")


def test_only_a_named_person_can_decide_and_only_once(connection, client, invoice):
    bad = with_field(invoice, "invoice_total", "1")
    row = process(connection, client, FakeReader("a", bad), FakeReader("b", bad))
    with pytest.raises(ValueError):
        pipeline.approve(connection, row["id"], "  ", bad)
    assert pipeline.approve(connection, row["id"], "Asha", bad) == Status.APPROVED
    with pytest.raises(ValueError):
        pipeline.reject(connection, row["id"], "Asha")
    store.send_to_review(connection, row["id"], "Asha")
    pipeline.reject(connection, row["id"], "Asha")


def test_supplier_text_cannot_become_an_excel_formula(connection, client, invoice):
    trick = with_field(invoice, "supplier_name", "=HYPERLINK(\"http://x\")\x07")
    process(connection, client, FakeReader("a", trick), FakeReader("b", trick))
    book = load_workbook(io.BytesIO(to_excel(store.list_invoices(connection, client))))
    titles = [cell.value for cell in book["Invoices"][1]]
    row = dict(zip(titles, book["Invoices"][2]))
    assert row["Supplier name"].data_type == "s"
    assert row["Supplier name"].value.startswith("=HYPERLINK")
    assert row["Invoice total"].value == 11800
    assert row["Supplier GSTIN"].value == SUPPLIER
    assert book["Checks"].max_row == 14 and book["Lines"].max_row == 2


# --- Files -------------------------------------------------------------------


def pdf(pages: int, password: str | None = None) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, encrypt=password)
    for number in range(pages):
        page.drawString(50, 700, f"Page {number}")
        page.showPage()
    page.save()
    return buffer.getvalue()


def test_pdf_and_picture_become_pages():
    assert [page.number for page in to_pages(pdf(3))] == [1, 2, 3]
    assert max(to_pages(pdf(1))[0].width, to_pages(pdf(1))[0].height) <= 1800
    see_through = io.BytesIO()
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(see_through, "PNG")
    shown = Image.open(io.BytesIO(to_pages(see_through.getvalue())[0].jpeg))
    assert min(shown.getpixel((10, 10))) > 250  # white paper, not black


@pytest.mark.parametrize("content, words", [
    (b"hello", "Only PDF"), (b"%PDF-1.4 broken", "damaged"), (b"\xff\xd8\xff broken", "damaged"),
    (picture()[:60], "damaged"), (b"%PDF-" + b"0" * (10 * 1024 * 1024), "larger than"),
], ids=["text", "bad pdf", "bad jpg", "cut png", "too big"])
def test_bad_files_are_refused(content, words):
    with pytest.raises(BadFileError, match=words):
        to_pages(content)


def test_long_and_locked_pdfs_are_refused():
    with pytest.raises(BadFileError, match="4 pages"):
        to_pages(pdf(4))
    with pytest.raises(BadFileError, match="password"):
        to_pages(pdf(1, "secret"))
