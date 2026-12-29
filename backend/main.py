"""The web API for the React screens.

    python -m uvicorn --factory backend.main:create_app

It adds no rules of its own: gstcheck/ reads, checks and saves, as in evaluate.py.
"""

import json
import os
import sqlite3
import threading
from collections.abc import Callable
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.workspace import Workspaces
from gstcheck import gstr2b, modes, pipeline, store
from gstcheck.agent import GeminiAgent
from gstcheck.checks import CHECK_NAMES, clean_gstin, gstin_problem, parse_date, rupees
from gstcheck.config import (
    MAX_FILE_BYTES,
    MAX_FILES_PER_BATCH,
    ROOT,
    SAMPLE_STATEMENTS_DIR,
    SAMPLES_DIR,
    Settings,
    load_settings,
    today_in_india,
)
from gstcheck.costs import cost_in_rupees
from gstcheck.export import to_excel
from gstcheck.files import BadFileError, PageImage, to_pages
from gstcheck.models import CheckResult, Invoice, Status, field_label
from gstcheck.readers.base import QuotaError, Reader, SetupError

SCREENS = ROOT / "frontend" / "dist"
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 1024 * 1024  # room for the rest of an upload form
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class NewClient(BaseModel):
    name: Name
    gstins: list[str]


class Person(BaseModel):
    person: Name


class Approval(Person):
    invoice: Invoice


# --- What the screens receive ------------------------------------------------


def client_json(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "gstins": json.loads(row["gstins"])}


def summary_json(row: sqlite3.Row) -> dict:
    invoice = store.fields_of(row)
    return {
        "id": row["id"], "filename": row["filename"], "status": row["status"], "reasons": json.loads(row["reasons"]),
        "supplier_name": invoice.supplier_name, "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date, "invoice_total": invoice.invoice_total,
        "outcomes": [check.outcome for check in store.checks_of(row)],
    }


def check_json(check: CheckResult) -> dict:
    return {"id": check.check_id, "name": CHECK_NAMES[check.check_id], "outcome": check.outcome,
            "message": check.message, "fields": check.fields}


def call_json(row: sqlite3.Row) -> dict:
    cost = cost_in_rupees(row["model"], row["input_tokens"], row["output_tokens"])
    names = ("purpose", "model", "prompt_version", "seconds", "input_tokens", "output_tokens", "error")
    return {name: row[name] for name in names} | {"cost_rupees": None if cost is None else round(float(cost), 3)}


def detail_json(connection: sqlite3.Connection, row: sqlite3.Row) -> dict:
    audit = ("created_at", "person", "action", "old_value", "new_value", "model")
    return summary_json(row) | {
        "readable": row["fields"] is not None,
        "invoice": store.fields_of(row).model_dump(),
        "page_count": len(pages_of(row["content"])),
        "checks": [check_json(check) for check in store.checks_of(row)],
        "suggestions": [
            {"field": item.field, "label": field_label(item.field), "value": item.value, "reason": item.reason}
            for item in store.suggestions_of(row)
        ],
        "audit": [
            {name: item[name] for name in audit} | {"field": field_label(item["field"]) if item["field"] else None}
            for item in store.audit_of(connection, row["id"])
        ],
        "ai_calls": [call_json(item) for item in store.ai_calls(connection, row["file_hash"])],
    }


def credit_json(connection: sqlite3.Connection, client_id: int) -> dict:
    report = pipeline.credit_report(connection, client_id)
    bills = store.list_bills(connection, client_id)
    today = today_in_india()

    def deadline(line: gstr2b.Line) -> date | None:
        day = parse_date(line.bill.invoice.invoice_date)
        return gstr2b.claim_by(day) if day and line.at_risk else None

    late = sum((line.at_risk for line in report.lines if (last := deadline(line)) and last < today), gstr2b.ZERO)
    name = next(row["name"] for row in store.list_clients(connection) if row["id"] == client_id)
    return {
        "statements": [
            {"gstin": item.gstin, "period": item.period, "count": len(item.entries)}
            for item in store.list_statements(connection, client_id)
        ],
        "at_risk": rupees(report.total("at_risk")), "late": rupees(late) if late else None,
        "matched": rupees(report.total("matched")),
        "unknown": rupees(report.unknown),
        "no_bill_tax": rupees(sum((entry.tax for entry in report.no_bill), gstr2b.ZERO)),
        "stopped": rupees(sum((gstr2b.stopped(bill) for bill in bills), gstr2b.ZERO)),
        "lines": [
            {
                "id": line.bill.id, "filename": line.bill.filename, "status": line.bill.status,
                "supplier_name": line.bill.invoice.supplier_name, "invoice_number": line.bill.invoice.invoice_number,
                "match": line.match, "message": line.message,
                "tax": None if line.tax is None else rupees(line.tax),
                "reported": None if line.reported is None else rupees(line.reported),
                "at_risk": rupees(line.at_risk) if line.at_risk else None,
                "claim_by": f"{last:%d %b %Y}" if (last := deadline(line)) else None,
                "late": last is not None and last < today,
            }
            for line in report.lines
        ],
        "no_bill": [
            {"supplier_name": entry.supplier_name, "supplier_gstin": entry.supplier_gstin, "number": entry.number,
             "date": f"{entry.day:%d %b %Y}", "tax": rupees(entry.tax)}
            for entry in report.no_bill
        ],
        "messages": [
            {"supplier": item.supplier, "at_risk": rupees(item.at_risk) if item.at_risk else None, "text": item.text,
             "unreviewed": item.unreviewed}
            for item in gstr2b.messages(report, name)
        ],
    }


@lru_cache(maxsize=8)
def pages_of(content: bytes) -> list[PageImage]:
    return to_pages(content)


# --- The app -----------------------------------------------------------------


def create_app(
    settings: Settings | None = None,
    database: Path | None = None,
    readers: tuple[Reader, Reader] | None = None,
    make_agent: Callable[[], GeminiAgent] | None = None,
    screens: Path = SCREENS,
) -> FastAPI:
    """The arguments are for tests. Normally everything comes from .env."""
    settings = settings or load_settings()
    workspaces = Workspaces(settings, readers=readers, **({"database": database} if database else {}))
    make_agent = make_agent or (lambda: GeminiAgent(settings.gemini_api_key, settings.gemini_model))
    adding = threading.Lock()  # two clicks at once must not add the same file twice

    app = FastAPI(title="GST Document Checker", docs_url=None, redoc_url=None, openapi_url=None)
    # There is no login, so other websites must not reach this server through the browser.
    hosts = [host.strip() for host in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Requests from other websites are not allowed."}, 403)
            length = request.headers.get("content-length", "")
            if not length.isdigit():
                return JSONResponse({"detail": "The request must say how long it is."}, 411)
            if int(length) > MAX_REQUEST_BYTES:
                return JSONResponse({"detail": "The file is larger than 10 MB."}, 413)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    for kind, code in ((BadFileError, 422), (gstr2b.BadStatementError, 422), (pipeline.AlreadyAdded, 409),
                       (QuotaError, 429), (SetupError, 503)):
        app.add_exception_handler(
            kind, lambda request, error, code=code: JSONResponse({"detail": str(error)}, code)
        )

    Database = Annotated[sqlite3.Connection, Depends(workspaces.connect)]

    def need_client(connection: Database, client_id: int) -> int:
        if client_id not in {row["id"] for row in store.list_clients(connection)}:
            raise HTTPException(404, "There is no such client.")
        return client_id

    def need_invoice(connection: Database, invoice_id: int) -> sqlite3.Row:
        try:
            return store.get_invoice(connection, invoice_id)
        except KeyError:
            raise HTTPException(404, "There is no such invoice.") from None

    def need_review(row: Annotated[sqlite3.Row, Depends(need_invoice)]) -> sqlite3.Row:
        if row["status"] != Status.NEEDS_REVIEW:
            raise HTTPException(409, "This invoice has already been decided.")
        return row

    Client = Annotated[int, Depends(need_client)]
    AnyInvoice = Annotated[sqlite3.Row, Depends(need_invoice)]
    OpenInvoice = Annotated[sqlite3.Row, Depends(need_review)]

    def process(request: Request, connection: sqlite3.Connection, client_id: int, name: str, content: bytes) -> dict:
        with adding:
            invoice_id = pipeline.process_and_save(
                connection, client_id, name, content, *workspaces.find(request).readers
            )
        return summary_json(store.get_invoice(connection, invoice_id))

    @app.get("/api/session")
    def session(request: Request, response: Response) -> dict:
        workspaces.start(request, response)
        return {"demo": workspaces.demo, "demo_source": modes.demo_source() if workspaces.demo else None,
                "max_files": MAX_FILES_PER_BATCH, "max_file_bytes": MAX_FILE_BYTES}

    @app.get("/api/clients")
    def clients(connection: Database) -> list[dict]:
        return [client_json(row) for row in store.list_clients(connection)]

    @app.post("/api/clients", status_code=201)
    def add_client(connection: Database, client: NewClient) -> dict:
        gstins = list(dict.fromkeys(clean_gstin(gstin) for gstin in client.gstins if gstin.strip()))
        if not 1 <= len(gstins) <= 50:
            raise HTTPException(422, "Enter between 1 and 50 GSTINs.")
        if problems := [f"{gstin[:20]} {problem}." for gstin in gstins if (problem := gstin_problem(gstin))]:
            raise HTTPException(422, " ".join(problems))
        try:
            client_id = store.add_client(connection, client.name, gstins)
        except sqlite3.IntegrityError:
            raise HTTPException(409, "There is already a client with this name.") from None
        return {"id": client_id, "name": client.name, "gstins": gstins}

    @app.get("/api/samples")
    def samples() -> list[str]:
        return sorted(path.name for path in (SAMPLES_DIR / "invoices").iterdir())

    @app.post("/api/clients/{client_id}/samples/{name}", status_code=201)
    def add_sample(request: Request, connection: Database, client_id: Client, name: str) -> dict:
        if name not in samples():
            raise HTTPException(404, "There is no such sample.")
        return process(request, connection, client_id, name, (SAMPLES_DIR / "invoices" / name).read_bytes())

    @app.get("/api/clients/{client_id}/invoices")
    def invoices(connection: Database, client_id: Client) -> list[dict]:
        return [summary_json(row) for row in store.list_invoices(connection, client_id)]

    @app.post("/api/clients/{client_id}/invoices", status_code=201)
    def upload(
        request: Request, connection: Database, client_id: Client, file: UploadFile,
        made_up: Annotated[bool, Form()] = False,
    ) -> dict:
        if workspaces.demo:
            raise HTTPException(403, "Demo mode can read only the sample invoices.")
        if not made_up:
            raise HTTPException(422, "Confirm that this is a made-up invoice.")
        return process(request, connection, client_id, (file.filename or "invoice")[-200:], file.file.read())

    @app.get("/api/clients/{client_id}/export")
    def export(connection: Database, client_id: Client) -> Response:
        file = to_excel(store.list_invoices(connection, client_id), pipeline.credit_report(connection, client_id))
        return Response(file, media_type=EXCEL, headers={
            "Content-Disposition": 'attachment; filename="gst-check-results.xlsx"'})

    @app.get("/api/clients/{client_id}/credit")
    def credit(connection: Database, client_id: Client) -> dict:
        return credit_json(connection, client_id)

    @app.post("/api/clients/{client_id}/statements", status_code=201)
    def add_statement(connection: Database, client_id: Client, file: UploadFile) -> dict:
        if workspaces.demo:
            raise HTTPException(403, "Demo mode can use only the sample GSTR-2B files.")
        pipeline.add_statement(connection, client_id, file.file.read())
        return credit_json(connection, client_id)

    @app.post("/api/clients/{client_id}/statements/samples", status_code=201)
    def add_sample_statements(connection: Database, client_id: Client) -> dict:
        for path in sorted(SAMPLE_STATEMENTS_DIR.iterdir()):
            pipeline.add_statement(connection, client_id, path.read_bytes())
        return credit_json(connection, client_id)

    @app.get("/api/invoices/{invoice_id}")
    def invoice(connection: Database, row: AnyInvoice) -> dict:
        return detail_json(connection, row)

    @app.get("/api/invoices/{invoice_id}/pages/{number}")
    def page(row: AnyInvoice, number: int) -> Response:
        pages = pages_of(row["content"])
        if not 1 <= number <= len(pages):
            raise HTTPException(404, "There is no such page.")
        return Response(pages[number - 1].jpeg, media_type="image/jpeg")

    @app.post("/api/invoices/{invoice_id}/check")
    def check(connection: Database, row: OpenInvoice, values: Invoice) -> list[dict]:
        """Try the values on screen. Nothing is saved."""
        return [check_json(result) for result in pipeline.recheck(connection, row["id"], values)]

    @app.post("/api/invoices/{invoice_id}/approve")
    def approve(connection: Database, row: OpenInvoice, approval: Approval) -> dict:
        return {"status": pipeline.approve(connection, row["id"], approval.person, approval.invoice)}

    @app.post("/api/invoices/{invoice_id}/reject")
    def reject(connection: Database, row: OpenInvoice, body: Person) -> dict:
        pipeline.reject(connection, row["id"], body.person)
        return {"status": Status.REJECTED}

    @app.post("/api/invoices/{invoice_id}/reopen")
    def reopen(connection: Database, row: AnyInvoice, body: Person) -> dict:
        if row["status"] == Status.NEEDS_REVIEW:
            raise HTTPException(409, "This invoice is already in review.")
        store.send_to_review(connection, row["id"], body.person)
        return {"status": Status.NEEDS_REVIEW}

    @app.post("/api/invoices/{invoice_id}/second-look")
    def second_look(connection: Database, row: OpenInvoice) -> dict:
        if workspaces.demo:
            raise HTTPException(403, "The second look needs API keys, so it is off in demo mode.")
        if row["fields"] is None:
            raise HTTPException(409, "The AI could not read this invoice, so there is nothing to look at again.")
        try:
            pipeline.second_look_and_save(connection, row["id"], make_agent())
        except (QuotaError, SetupError):
            raise
        except Exception as error:  # the agent is optional, so its failure must not block a review
            raise HTTPException(
                502, f"The second look did not work ({type(error).__name__}). You can still decide."
            ) from error
        return detail_json(connection, store.get_invoice(connection, row["id"]))

    @app.api_route("/api/{path:path}", methods=["GET", "POST"], include_in_schema=False)
    def unknown(path: str) -> None:
        raise HTTPException(404, "There is no such address.")

    if screens.is_dir():  # made by "npm run build" in frontend/
        app.mount("/", StaticFiles(directory=screens, html=True))
    return app
