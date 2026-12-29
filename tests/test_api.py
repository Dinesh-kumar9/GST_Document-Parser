"""Tests of the web API: demo mode with the samples, and live mode with stand-in AIs."""

import io
from datetime import date

import pytest
from conftest import CLIENT, FakeReader, picture

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from backend.main import create_app  # noqa: E402
from backend.workspace import COOKIE  # noqa: E402
from gstcheck.config import Settings  # noqa: E402
from gstcheck.readers.base import QuotaError  # noqa: E402

SETTINGS = Settings("model-a", "gemini:model-b", False, "key-a", "")
DEMO = Settings("model-a", "gemini:model-b", True, "", "")
ME = {"person": "Asha"}


def browser(app) -> TestClient:
    client = TestClient(app, base_url="http://localhost")
    assert client.get("/api/session").status_code == 200
    return client


@pytest.fixture
def demo():
    return browser(create_app(DEMO))


@pytest.fixture
def live(tmp_path, invoice):
    readers = (FakeReader("a", invoice), FakeReader("b", invoice))
    client = browser(create_app(SETTINGS, tmp_path / "test.db", readers))
    client.readers = readers
    assert client.post("/api/clients", json={"name": "Demo Traders", "gstins": [CLIENT]}).status_code == 201
    return client


def upload(client, content=None, made_up="true", name="a.png"):
    return client.post("/api/clients/1/invoices", files={"file": (name, content or picture())}, data={"made_up": made_up})


def add_samples(client) -> list[dict]:
    return [client.post(f"/api/clients/1/samples/{name}").json() for name in client.get("/api/samples").json()]


# --- Demo mode ---------------------------------------------------------------


def test_from_samples_to_excel(demo):
    added = add_samples(demo)
    assert [item["status"] for item in added].count("Passed") == 3
    assert len(added[0]["outcomes"]) == 13 and "fail" not in added[0]["outcomes"]
    assert added[3]["outcomes"].count("fail") == 1
    detail = demo.get("/api/invoices/4").json()
    assert detail["status"] == "Needs review" and "Tax looks wrong" in detail["reasons"][0]
    assert demo.get("/api/invoices/4/pages/1").content.startswith(b"\xff\xd8")
    assert demo.get("/api/invoices/4/pages/2").status_code == 404

    assert demo.post("/api/invoices/4/approve", json=ME | {"invoice": detail["invoice"]}).json() == {"status": "Approved"}
    assert demo.post("/api/invoices/5/reject", json=ME).json() == {"status": "Rejected"}
    book = load_workbook(io.BytesIO(demo.get("/api/clients/1/export").content))
    assert book.sheetnames == ["Invoices", "Lines", "Checks", "Tax credit"]
    assert [row[1].value for row in book["Invoices"].iter_rows(min_row=5, max_row=6)] == ["Approved", "Rejected"]


def test_tax_credit_from_the_samples(demo, monkeypatch):
    monkeypatch.setattr("backend.main.today_in_india", lambda: date(2026, 12, 30))
    add_samples(demo)
    before = demo.get("/api/clients/1/credit").json()
    assert (before["at_risk"], before["unknown"]) == ("₹0", "₹2,67,648.96")  # nothing is claimed without GSTR-2B
    credit = demo.post("/api/clients/1/statements/samples").json()
    assert (credit["at_risk"], credit["matched"], credit["unknown"]) == ("₹52,264.27", "₹2,15,384.69", "₹0")
    assert (credit["stopped"], credit["no_bill_tax"], credit["late"]) == ("₹4,74,689", "₹8,730", "₹10,573.74")
    assert [line["match"] for line in credit["lines"]] == [
        "Matches", "Not in GSTR-2B", "Amounts differ", "Amounts differ", "Details differ", "Duplicate",
        "Check separately", "Amounts differ", "Amounts differ", "Details differ", "Matches", "Check separately",
    ]
    assert [item["supplier"] for item in credit["messages"]][0] == "Sunrise Packaging"
    assert demo.get("/api/invoices/1").json()["status"] == "Passed"  # matching never changes a status
    sheet = load_workbook(io.BytesIO(demo.get("/api/clients/1/export").content))["Tax credit"]
    assert sheet["F3"].value == 21517.91


def test_statement_files_that_are_refused(demo, live):
    file = {"file": ("2b.json", b"{}")}
    assert demo.post("/api/clients/1/statements", files=file).status_code == 403
    refused = live.post("/api/clients/1/statements", files=file)
    assert refused.status_code == 422 and "not a GSTR-2B" in refused.json()["detail"]
    assert "not one of this client" in live.post("/api/clients/1/statements/samples").json()["detail"]
    assert live.get("/api/clients/99/credit").status_code == 404


def test_demo_visitors_cannot_see_each_other(demo):
    app = demo.app
    add_samples(demo)
    other = browser(app)
    assert other.get("/api/clients/1/invoices").json() == []
    assert other.get("/api/invoices/1").status_code == 404
    assert len(demo.get("/api/clients/1/invoices").json()) == 12


def test_demo_needs_a_session_and_takes_no_files_or_ai(demo):
    assert TestClient(demo.app, base_url="http://localhost").get("/api/clients").status_code == 410
    assert upload(demo).status_code == 403
    add_samples(demo)
    assert demo.post("/api/invoices/4/second-look").status_code == 403


def test_oldest_demo_visitor_is_removed(monkeypatch):
    monkeypatch.setattr("backend.workspace.MAX_DEMO_VISITORS", 1)
    app = create_app(DEMO)
    first, second = browser(app), browser(app)
    assert first.get("/api/clients").status_code == 410
    assert second.get("/api/clients").status_code == 200
    first.get("/api/session")
    assert first.get("/api/clients").status_code == 200


def test_demo_cookie_is_hidden_from_scripts():
    header = TestClient(create_app(DEMO), base_url="http://localhost").get("/api/session").headers["set-cookie"]
    assert COOKIE in header and "HttpOnly" in header and "SameSite=strict" in header


# --- Live mode ---------------------------------------------------------------


def test_upload_correct_and_reopen(live):
    assert upload(live).json()["status"] == "Passed"
    assert live.post("/api/invoices/1/reopen", json=ME).json()["status"] == "Needs review"
    values = live.get("/api/invoices/1").json()["invoice"]
    values["invoice_total"] = "1"
    checks = {item["id"]: item for item in live.post("/api/invoices/1/check", json=values).json()}
    assert checks["C9"]["outcome"] == "fail" and "invoice_total" in checks["C9"]["fields"]
    assert live.get("/api/invoices/1").json()["invoice"]["invoice_total"] == "11,800.00"  # only tried

    assert live.post("/api/invoices/1/approve", json=ME | {"invoice": values}).json()["status"] == "Corrected and approved"
    audit = live.get("/api/invoices/1").json()["audit"]
    assert (audit[-1]["field"], audit[-1]["old_value"], audit[-1]["new_value"]) == ("Invoice total", "11,800.00", "1")


def test_a_decision_is_made_once_and_needs_a_name(live):
    upload(live)
    values = live.get("/api/invoices/1").json()["invoice"]
    assert live.post("/api/invoices/1/reject", json=ME).status_code == 409  # it passed, so there is nothing to decide
    live.post("/api/invoices/1/reopen", json=ME)
    assert live.post("/api/invoices/1/reject", json={"person": "  "}).status_code == 422
    assert live.post("/api/invoices/1/approve", json=ME | {"invoice": values | {"status": "Passed"}}).status_code == 422
    assert live.post("/api/invoices/1/reject", json=ME).status_code == 200
    assert live.post("/api/invoices/1/reject", json=ME).status_code == 409


def test_uploads_that_are_refused(live):
    assert upload(live, made_up="false").status_code == 422
    assert upload(live, b"not an invoice").json()["detail"] == "Only PDF, JPG and PNG files can be read."
    assert upload(live, b"x" * (12 * 1024 * 1024)).status_code == 413
    assert upload(live).status_code == 201
    assert "already added" in upload(live).json()["detail"]
    assert live.readers[0].calls == 1


def test_a_free_limit_is_reported_and_nothing_is_added(live):
    live.readers[1].error = QuotaError("The free limit has been reached. Continue later.")
    assert upload(live).status_code == 429
    assert live.get("/api/clients/1/invoices").json() == []


def test_a_failed_second_look_hides_details(tmp_path, invoice):
    def broken():
        raise RuntimeError("secret details")

    readers = (FakeReader("a", invoice), FakeReader("b"))
    client = browser(create_app(SETTINGS, tmp_path / "test.db", readers, broken))
    client.post("/api/clients", json={"name": "Demo Traders", "gstins": [CLIENT]})
    assert upload(client).json()["status"] == "Needs review"
    answer = client.post("/api/invoices/1/second-look")
    assert answer.status_code == 502 and "secret" not in answer.text


@pytest.mark.parametrize("body, code", [
    ({"name": "Demo Traders", "gstins": [CLIENT]}, 409), ({"name": " ", "gstins": [CLIENT]}, 422),
    ({"name": "New", "gstins": []}, 422), ({"name": "New", "gstins": ["29ABC"]}, 422),
])
def test_clients_that_are_refused(live, body, code):
    assert live.post("/api/clients", json=body).status_code == code


# --- Safety ------------------------------------------------------------------


def test_other_websites_cannot_use_the_api(live):
    upload(live)
    assert live.post("/api/invoices/1/reopen", json=ME, headers={"Origin": "https://evil.example"}).status_code == 403
    assert live.get("/api/clients", headers={"Host": "evil.example"}).status_code == 400
    assert live.post("/api/invoices/1/reopen", json=ME, headers={"Origin": "http://localhost"}).status_code == 200


def test_missing_things_and_headers(live):
    for path in ("/api/invoices/99", "/api/clients/99/invoices", "/api/nothing"):
        assert live.get(path).status_code == 404
    headers = live.get("/api/clients").headers
    assert "default-src 'self'" in headers["content-security-policy"] and headers["cache-control"] == "no-store"


def test_keys_are_never_sent(live):
    upload(live)
    for path in ("/api/session", "/api/clients", "/api/invoices/1"):
        assert "key-a" not in live.get(path).text
