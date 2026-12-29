"""The screens. Run with: streamlit run app.py"""

import json
import re
import sqlite3

import pandas as pd
import streamlit as st

from gstcheck import modes, pipeline, store
from gstcheck.agent import GeminiAgent
from gstcheck.checks import CHECK_NAMES, clean_gstin, gstin_problem
from gstcheck.config import DATABASE_PATH, MAX_FILES_PER_BATCH, SAMPLES_DIR, load_settings
from gstcheck.costs import cost_in_rupees
from gstcheck.export import to_excel
from gstcheck.files import BadFileError, to_pages
from gstcheck.models import YES_NO_FIELDS, Invoice, InvoiceLine, Outcome, Status, field_label
from gstcheck.readers.base import QuotaError, Reader, SetupError

ICONS = {Outcome.PASS: "✅", Outcome.FAIL: "❌", Outcome.NOT_APPLICABLE: "➖", Outcome.CANNOT_CHECK: "❓"}
STATUS_ICONS = {
    Status.PASSED: "✅", Status.NEEDS_REVIEW: "🔎", Status.APPROVED: "👍", Status.CORRECTED: "✏️", Status.REJECTED: "🚫",
}
GST_PORTAL = "https://services.gst.gov.in/services/searchtp"


def plain(text: str) -> str:
    """Show invoice text as text, so it cannot add links, pictures or formatting."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:])", r"\\\1", text)


# --- Starting up -------------------------------------------------------------


def open_app() -> tuple[sqlite3.Connection, tuple[Reader, Reader], bool]:
    """Open the database and readers once for each browser session."""
    if "connection" not in st.session_state:
        settings = load_settings()
        demo = modes.is_demo(settings)
        # In demo mode every visitor gets a private database that is never saved.
        connection = store.connect(":memory:" if demo else DATABASE_PATH)
        readers = modes.demo_readers(connection) if demo else modes.real_readers(settings)
        st.session_state.update(connection=connection, readers=readers, demo=demo)
    return st.session_state.connection, st.session_state.readers, st.session_state.demo


def choose_client(connection: sqlite3.Connection) -> int | None:
    clients = store.list_clients(connection)
    names = {row["id"]: row["name"] for row in clients}
    chosen = st.sidebar.selectbox("Client", list(names), format_func=names.get, placeholder="Add a client first")
    with st.sidebar.expander("Add a client", expanded=not clients), st.form("client", clear_on_submit=False, border=False):
        name = st.text_input("Client name")
        typed = st.text_area("GSTINs, one on each line", height=80)
        if st.form_submit_button("Add client"):
            gstins = [clean_gstin(line) for line in typed.splitlines() if line.strip()]
            problems = [f"{gstin} {problem}." for gstin in gstins if (problem := gstin_problem(gstin))]
            if not name.strip() or not gstins:
                st.error("Enter a name and at least one GSTIN.")
            elif problems:
                st.error(plain(" ".join(problems)))
            elif name.strip() in names.values():
                st.error("There is already a client with this name.")
            else:
                store.add_client(connection, name.strip(), gstins)
                st.rerun()
    return chosen


# --- Upload ------------------------------------------------------------------


def upload_page(connection: sqlite3.Connection, client: int, readers: tuple[Reader, Reader], demo: bool) -> None:
    st.header("Upload invoices")
    if demo:
        paths = {path.name: path for path in sorted((SAMPLES_DIR / "invoices").iterdir())}
        names = st.multiselect("Sample invoices", list(paths), default=list(paths))
        files = [(name, paths[name].read_bytes()) for name in names]
        ready = True
    else:
        uploads = st.file_uploader(
            f"PDF, JPG or PNG, up to 10 MB each and {MAX_FILES_PER_BATCH} at a time",
            type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True,
        )
        files = [(upload.name, upload.getvalue()) for upload in uploads]
        ready = st.checkbox("These are made-up invoices. They hold no real customer's details.")
        if len(files) > MAX_FILES_PER_BATCH:
            st.error(f"Choose at most {MAX_FILES_PER_BATCH} files.")
            ready = False
    if st.button("Read and check", type="primary", disabled=not (files and ready)):
        run_batch(connection, client, readers, files)
    for icon, name, message in st.session_state.get("batch", []):
        with st.container(border=True):
            st.markdown(f"{icon} **{plain(name)}**  \n{plain(message)}")


def run_batch(
    connection: sqlite3.Connection, client: int, readers: tuple[Reader, Reader], files: list[tuple[str, bytes]]
) -> None:
    messages, progress = [], st.progress(0.0)
    for index, (name, content) in enumerate(files):
        progress.progress(index / len(files), f"Reading {plain(name)}")
        try:
            row = store.get_invoice(connection, pipeline.process_and_save(connection, client, name, content, *readers))
            reasons = " ".join(json.loads(row["reasons"])) or "No problems were found."
            messages.append((STATUS_ICONS[row["status"]], name, f"{row['status']}. {reasons}"))
        except pipeline.AlreadyAdded as error:
            messages.append(("↩️", name, str(error)))
        except BadFileError as error:
            messages.append(("⚠️", name, f"Not added. {error}"))
        except (QuotaError, SetupError) as error:
            messages.append(("⏸️", name, f"Stopped. {error} This file and any after it were not added."))
            break
    progress.empty()
    st.session_state.batch = messages


# --- Review ------------------------------------------------------------------


def review_page(connection: sqlite3.Connection, client: int, person: str, demo: bool) -> None:
    rows = store.list_invoices(connection, client, Status.NEEDS_REVIEW)
    st.header(f"Needs review ({len(rows)})")
    if message := st.session_state.pop("done", None):
        st.success(plain(message))
    if not rows:
        st.info("Nothing needs review.")
        return
    names = {row["id"]: row["filename"] for row in rows}
    invoice_id = st.selectbox("Invoice", list(names), format_func=names.get)
    row = store.get_invoice(connection, invoice_id)
    picture, details = st.columns([1, 1.15], gap="large")
    with picture:
        for page in to_pages(row["content"]):
            st.image(page.jpeg, caption=f"Page {page.number}")
    with details:
        for reason in json.loads(row["reasons"]):
            st.error(plain(reason))
        show_suggestions(connection, row, demo)
        edit_and_decide(connection, row, person)


def show_suggestions(connection: sqlite3.Connection, row: sqlite3.Row, demo: bool) -> None:
    for item in store.suggestions_of(row):
        st.info(plain(f"AI suggestion for {field_label(item.field)}: {item.value}. {item.reason} Check it on the invoice."))
    help_text = "Needs API keys, so it is off in demo mode." if demo else "An AI agent looks closer. It can only suggest."
    if st.button("Get a second look", disabled=demo or row["fields"] is None, help=help_text):
        settings = load_settings()
        try:
            with st.spinner("Taking a second look"):
                found = pipeline.second_look_and_save(
                    connection, row["id"], GeminiAgent(settings.gemini_api_key, settings.gemini_model)
                )
            if found:
                st.rerun()
            st.info("The second look has nothing to suggest.")
        except (QuotaError, SetupError) as error:
            st.warning(plain(str(error)))
        except Exception as error:  # the agent is optional, so its failure must not block a review
            st.warning(f"The second look did not work ({type(error).__name__}). You can still decide.")


def edit_and_decide(connection: sqlite3.Connection, row: sqlite3.Row, person: str) -> None:
    invoice, invoice_id = store.fields_of(row), row["id"]
    marked = {
        name for check in store.checks_of(row)
        if check.outcome in (Outcome.FAIL, Outcome.CANNOT_CHECK) for name in check.fields
    }
    with st.form(f"review-{invoice_id}"):
        st.caption("⚠️ marks fields with a problem. Change a value only to match what is printed.")
        values = invoice.model_dump()
        columns = st.columns(2)
        names = [name for name in Invoice.model_fields if name not in ("lines", *YES_NO_FIELDS)]
        for index, name in enumerate(names):
            label = f"⚠️ {field_label(name)}" if name in marked else field_label(name)
            values[name] = columns[index % 2].text_input(label, values[name] or "", key=f"{invoice_id}-{name}")
        line_marks = sorted({name.split(".")[0].replace("lines[", "").rstrip("]") for name in marked if "[" in name})
        st.markdown("**Lines**" + (f" ⚠️ check line {', '.join(str(int(n) + 1) for n in line_marks)}" if line_marks else ""))
        table = pd.DataFrame([line.model_dump() for line in invoice.lines], columns=list(InvoiceLine.model_fields), dtype=object)
        edited = st.data_editor(
            table, num_rows="dynamic", hide_index=True, key=f"lines-{invoice_id}",
            column_config={name: st.column_config.TextColumn(field_label(name)) for name in InvoiceLine.model_fields},
        )
        buttons = st.columns(3)
        approve = buttons[0].form_submit_button("Approve", type="primary", use_container_width=True)
        check = buttons[1].form_submit_button("Check my changes", use_container_width=True)
        reject = buttons[2].form_submit_button("Reject", use_container_width=True)
    if not (approve or check or reject):
        return
    if not check and not person.strip():
        st.error("Enter your name in the side bar first. It is saved in the audit record.")
        return
    if reject:
        pipeline.reject(connection, invoice_id, person)
        st.session_state.done = f"{row['filename']}: Rejected"
        st.rerun()
    records = [
        {name: None if pd.isna(value) else str(value) for name, value in record.items()}
        for record in edited.to_dict("records")
    ]
    values["lines"] = [record for record in records if any(record.values())]
    corrected = Invoice.model_validate(values)
    if check:
        problems = [
            result for result in pipeline.recheck(connection, invoice_id, corrected)
            if result.outcome in (Outcome.FAIL, Outcome.CANNOT_CHECK)
        ]
        for result in problems:
            st.warning(plain(f"{CHECK_NAMES[result.check_id]}: {result.message}"))
        if not problems:
            st.success("Every check passes with these values. Press Approve to save them.")
        return
    status = pipeline.approve(connection, invoice_id, person, corrected)
    st.session_state.done = f"{row['filename']}: {status}"
    st.rerun()


# --- Results -----------------------------------------------------------------


def results_page(connection: sqlite3.Connection, client: int, person: str) -> None:
    st.header("Results")
    rows = store.list_invoices(connection, client)
    if not rows:
        st.info("No invoices yet.")
        return
    for column, status in zip(st.columns(len(Status)), Status):
        column.metric(status, sum(row["status"] == status for row in rows))
    table = []
    for row in rows:
        invoice = store.fields_of(row)
        table.append({
            "File": row["filename"], "Status": f"{STATUS_ICONS[row['status']]} {row['status']}",
            "Supplier": invoice.supplier_name, "Invoice number": invoice.invoice_number,
            "Date": invoice.invoice_date, "Total": invoice.invoice_total,
            "Reasons when checked": " ".join(json.loads(row["reasons"])),
        })
    st.dataframe(pd.DataFrame(table), hide_index=True, use_container_width=True)
    st.download_button("Download Excel file", to_excel(rows), "gst-check-results.xlsx", type="primary")

    st.subheader("One invoice in detail")
    names = {row["id"]: row["filename"] for row in rows}
    row = store.get_invoice(connection, st.selectbox("Invoice", list(names), format_func=names.get))
    checks, audit, calls = st.tabs(["Checks", "Audit record", "AI calls"])
    checks.dataframe(pd.DataFrame([
        {"Check": f"{item.check_id} {CHECK_NAMES[item.check_id]}", "Result": f"{ICONS[item.outcome]} {item.outcome}",
         "Reason": item.message} for item in store.checks_of(row)
    ]), hide_index=True, use_container_width=True)
    audit.dataframe(pd.DataFrame([
        {"Time (UTC)": item["created_at"], "Who": item["person"], "Action": item["action"],
         "Field": field_label(item["field"]) if item["field"] else "", "Old value": item["old_value"],
         "New value": item["new_value"], "AI models": item["model"]} for item in store.audit_of(connection, row["id"])
    ]), hide_index=True, use_container_width=True)
    calls.dataframe(pd.DataFrame([
        {"Purpose": item["purpose"], "Model": item["model"], "Prompt": item["prompt_version"],
         "Seconds": item["seconds"], "Tokens in": item["input_tokens"], "Tokens out": item["output_tokens"],
         "Cost if paid (₹)": None if (cost := cost_in_rupees(item["model"], item["input_tokens"], item["output_tokens"]))
         is None else round(float(cost), 3),
         "Error": item["error"]} for item in store.ai_calls(connection, row["file_hash"])
    ]), hide_index=True, use_container_width=True)
    if row["status"] != Status.NEEDS_REVIEW and st.button("Send back to review"):
        if person.strip():
            store.send_to_review(connection, row["id"], person)
            st.rerun()
        st.error("Enter your name in the side bar first.")


def main() -> None:
    st.set_page_config(page_title="GST Document Checker", page_icon="🧾", layout="wide")
    connection, readers, demo = open_app()
    st.sidebar.title("GST Document Checker")
    page = st.sidebar.radio("Go to", ["Upload", "Review", "Results"])
    client = choose_client(connection)
    person = st.sidebar.text_input("Your name", "Demo reviewer" if demo else "", help="Saved with each decision.")
    st.sidebar.caption(
        "“Passed” is not tax advice. This app cannot tell whether a GSTIN is active, whether the right rate or HSN "
        f"code was used, or whether tax credit can be claimed. [Look up a GSTIN on the GST portal]({GST_PORTAL})"
    )
    if demo:
        st.info(f"Demo mode: sample invoices only, and no live AI. {modes.demo_source()} Nothing you do here is saved.")
    else:
        st.warning("Use made-up invoices only. Free AI services may use what you send them.")
    if client is None:
        st.info("Add a client in the side bar to begin.")
    elif page == "Upload":
        upload_page(connection, client, readers, demo)
    elif page == "Review":
        review_page(connection, client, person, demo)
    else:
        results_page(connection, client, person)


if __name__ == "__main__":
    main()
