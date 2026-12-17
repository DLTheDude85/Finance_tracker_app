from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import streamlit as st

from finance_tracker.pipeline import import_pdfs

from finance_tracker.pipeline import is_demo

from .common import STATEMENTS_DIR, load_data


def render():
    st.title("Import statements")
    if is_demo():
        st.info("Importing is turned off in the demo, which uses made-up data. "
                "When you run Finance Tracker on your own computer, you drop your PDF bank statements here: "
                "each one is read, checked against the totals printed on it, and added.",
                icon=":material/lock:")
        return
    st.write("Drop in PDF statements from any supported bank. Copies are kept in the "
             "`statements` folder. Importing the same statement twice is safe. To compare with last "
             "year, download last year's statements from each bank's website and drop them in here too.")
    files = st.file_uploader("PDF statements", type="pdf", accept_multiple_files=True,
                             key=f"up_{st.session_state.get('up_ver', 0)}")
    try:
        row = st.container(horizontal=True)
    except TypeError:  # older Streamlit
        row = st.container()
    run_upload = row.button("Import", type="primary", disabled=not files)
    run_folder = row.button("Re-check everything in the statements folder")
    if run_upload or run_folder:
        STATEMENTS_DIR.mkdir(exist_ok=True)
        paths = []
        if run_upload:
            for f in files:
                dest = STATEMENTS_DIR / Path(f.name).name
                dest.write_bytes(f.getbuffer())
                paths.append(dest)
            st.session_state["up_ver"] = st.session_state.get("up_ver", 0) + 1
        else:
            paths = sorted(STATEMENTS_DIR.glob("*.pdf"))
        with st.spinner("Reading statements…"):
            st.session_state["last_report"] = import_pdfs(paths)
        st.rerun()

    rep = st.session_state.get("last_report")
    if rep:
        bad = [r for r in rep.results if r.status == "MISMATCH"]
        if rep.errors or bad:
            st.error("Some statements need attention (see below).")
        else:
            st.success(f"Done. {rep.added} new transaction(s) added.")
        if rep.results:
            st.dataframe(pd.DataFrame([{
                "Result": {"OK": "✓ Adds up", "MISMATCH": "⚠ Doesn't add up",
                           "Already imported": "Already imported"}[r.status],
                "Institution": r.institution, "Account": f"{r.account} ··{r.last4}",
                "Period": r.period, "Transactions": r.transactions, "Check": r.detail,
            } for r in rep.results]), hide_index=True, width="stretch")
            st.caption("“Adds up” means the transactions read from the PDF match the totals and "
                       "ending balance printed on the statement, so nothing was missed.")
        for fname, msg in rep.errors:
            st.warning(f"**{fname}**: {msg}")

    tx, _ = load_data()
    st.divider()
    if not tx.empty:
        buf = io.StringIO()
        tx.sort_values("date")[["date", "institution", "account", "account_last4", "description",
                                "amount", "category", "is_transfer", "paired"]].to_csv(buf, index=False)
        st.download_button("Download all transactions (CSV)", buf.getvalue(),
                           file_name="transactions.csv", mime="text/csv")
