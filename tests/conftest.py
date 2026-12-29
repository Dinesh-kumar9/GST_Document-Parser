"""A correct made-up invoice, for tests to change one thing at a time."""

import io
from datetime import date

import pytest
from PIL import Image

from gstcheck import store
from gstcheck.checks import gstin_check_character, load_rates, load_state_codes
from gstcheck.models import CheckContext, Invoice, InvoiceLine, ReadResult
from gstcheck.readers.base import PROMPT_VERSION


def make_gstin(state: str, pan: str) -> str:
    first_14 = f"{state}{pan}1Z"
    return first_14 + gstin_check_character(first_14)


SUPPLIER = make_gstin("29", "ZZZCA1234A")   # Karnataka
CLIENT = make_gstin("29", "ZZZCB5678B")     # Karnataka
OTHER_STATE = make_gstin("33", "ZZZCB5678B")  # Tamil Nadu


@pytest.fixture
def invoice() -> Invoice:
    return Invoice(
        supplier_name="Asha Paper Works", supplier_gstin=SUPPLIER, supplier_state="Karnataka",
        buyer_name="Demo Traders", buyer_gstin=CLIENT, buyer_state="29-Karnataka",
        invoice_number="APW/26-27/101", invoice_date="05/11/2026", place_of_supply="Karnataka (29)",
        total_taxable_value="10,000.00", cgst="900.00", sgst="900.00", invoice_total="11,800.00",
        reverse_charge=False, handwritten=False, export_or_sez=False, single_invoice=True,
        lines=[InvoiceLine(description="Copier paper", hsn_code="4802", quantity="50", unit="Box",
                           price="200.00", taxable_value="10,000.00", gst_rate="18%", tax_amount="1,800.00")],
    )


@pytest.fixture
def context() -> CheckContext:
    return CheckContext(
        today=date(2026, 12, 29), client_gstins=frozenset({CLIENT}),
        state_codes=load_state_codes(), rates=load_rates(),
    )


class FakeReader:
    """Stands in for an AI, so tests use no quota."""

    prompt_version = PROMPT_VERSION

    def __init__(self, model: str, invoice: Invoice | None = None, error: Exception | None = None) -> None:
        self.model, self.invoice, self.error, self.calls = model, invoice, error, 0

    def read(self, pages) -> ReadResult:
        self.calls += 1
        if self.error:
            raise self.error
        problem = None if self.invoice else "The AI's answer was badly formed."
        return ReadResult(self.model, PROMPT_VERSION, 1.0, self.invoice, 100, 50, problem)


@pytest.fixture
def connection():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


@pytest.fixture
def client(connection) -> int:
    return store.add_client(connection, "Demo Traders", [CLIENT])


def picture(colour: str = "white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (60, 80), colour).save(buffer, "PNG")
    return buffer.getvalue()
