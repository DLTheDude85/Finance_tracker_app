"""Finance Tracker dashboard.

Start it by double-clicking the Finance Tracker icon on your desktop (see
README), or from a terminal:   streamlit run app.py
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import streamlit as st

from dashboard import budgets, compare, debt, goals, importer, overview, recurring, spending, theme, transactions
from finance_tracker import store
from finance_tracker.pipeline import DEFAULT_DB, is_demo, reclassify, refresh_stale_details

st.set_page_config(page_title="Finance Tracker", layout="wide",
                   page_icon=str(Path(__file__).parent / "assets" / "icon.png"))


# Hosted demo (e.g. Streamlit Community Cloud): FINANCE_TRACKER_DEMO = "1" in the app's secrets.
try:
    if str(st.secrets.get("FINANCE_TRACKER_DEMO", "")) == "1":
        os.environ["FINANCE_TRACKER_DEMO"] = "1"
except Exception:  # no secrets file: that's normal when running on your own computer
    pass

DEMO = is_demo()


@st.cache_resource(show_spinner="Getting your data ready…")
def _startup() -> None:
    """Once per app start: fill in newer statement details, and re-apply the
    category rules so any edits to rules.csv / my_rules.csv take effect."""
    refresh_stale_details()
    if DEFAULT_DB.exists():
        con = store.connect(DEFAULT_DB)
        reclassify(con)
        con.close()


if not DEMO:
    _startup()

# Look: match the saved light/dark choice (refresh once if it had to change).
if theme.apply():
    st.rerun()
theme.inject_css()

pages = {
    "Your money": [
        st.Page(overview.render, title="Overview", icon=":material/dashboard:", default=True),
        st.Page(spending.render, title="Spending", icon=":material/payments:", url_path="spending"),
        st.Page(compare.render, title="Compare years", icon=":material/compare_arrows:", url_path="compare"),
        st.Page(budgets.render, title="Budgets", icon=":material/savings:", url_path="budgets"),
    ],
    "Plan": [
        st.Page(goals.render, title="Goals", icon=":material/flag:", url_path="goals"),
        st.Page(debt.render, title="Debt & credit", icon=":material/credit_card:", url_path="debt"),
        st.Page(recurring.render, title="Recurring", icon=":material/autorenew:", url_path="recurring"),
    ],
    "Data": [
        st.Page(transactions.render, title="Transactions", icon=":material/receipt_long:", url_path="transactions"),
        st.Page(importer.render, title="Import", icon=":material/upload_file:", url_path="import"),
    ],
}

st.logo(str(Path(__file__).parent / "assets" / "logo.png"), size="large")

nav = st.navigation(pages)

with st.sidebar:
    if DEMO:
        # Demo: no theme switch (one shared server) and no Quit (it would stop the public demo).
        st.info("**Demo** with made-up data. Nothing you change here is saved.", icon=":material/science:")
    else:
        dark = st.toggle("Dark mode", value=theme.mode() == "dark", key="dark_toggle",
                         help="Switch between the dark and light look. Your choice is remembered.")
        if dark != (theme.mode() == "dark"):
            theme.set_mode("dark" if dark else "light")
            st.rerun()
        if st.button("Quit app", icon=":material/power_settings_new:", width="stretch",
                     help="Stops the app. Open it again from the desktop icon."):
            st.success("Finance Tracker has stopped. You can close this browser tab.")
            threading.Timer(1.0, lambda: os._exit(0)).start()
            st.stop()

nav.run()
