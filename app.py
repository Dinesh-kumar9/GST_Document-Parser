"""The screens. Run with: streamlit run app.py (Phase 3)"""

import streamlit as st


def upload_page() -> None:
    st.header("Upload invoices")
    st.info("Pick a client and add invoices. Built in Phase 3.")


def review_page() -> None:
    st.header("Needs review")
    st.info("See each problem, then approve, correct or reject. Built in Phase 3.")


def results_page() -> None:
    st.header("Results")
    st.info("See every invoice and download the Excel file. Built in Phases 3 and 4.")


PAGES = {"Upload": upload_page, "Review": review_page, "Results": results_page}


def main() -> None:
    st.set_page_config(page_title="GST Document Checker", layout="wide")
    st.sidebar.title("GST Document Checker")
    page = st.sidebar.radio("Go to", list(PAGES))
    st.sidebar.caption(
        "“Passed” is not tax advice. This app cannot tell whether a GSTIN is active, "
        "whether the right rate or HSN code was used, or whether tax credit can be claimed."
    )
    st.warning("Use made-up invoices only. Free AI services may use what you send them.")
    PAGES[page]()


if __name__ == "__main__":
    main()
