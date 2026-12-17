from __future__ import annotations

import streamlit as st

from finance_tracker import analysis as A

from .common import DATE_COL, load_data, money, need_data

COLS = {
    "name": "Name", "category": "Category", "account": "Paid from", "frequency": "How often",
    "last_date": "Last", "last_amount": "Amount", "monthly": "Per month",
    "next_date": "Next expected", "note": "Note",
}


def _table(df, extra=None):
    cols = list(COLS) + ([extra] if extra else [])
    show = df[cols].rename(columns={**COLS, "purpose": "Purpose"})
    st.dataframe(show, hide_index=True, width="stretch", column_config={
        "Last": st.column_config.DateColumn(**DATE_COL),
        "Next expected": st.column_config.DateColumn(**DATE_COL),
        "Amount": st.column_config.NumberColumn(format="dollar"),
        "Per month": st.column_config.NumberColumn(format="dollar"),
    })


def render():
    st.title("Recurring")
    tx, _ = load_data()
    if need_data(tx):
        return

    bills = A.find_recurring(tx)
    moves = A.find_recurring(tx, transfers=True)

    c1, c2, c3 = st.columns(3)
    c1.metric("Bills & subscriptions", f"{money(bills['monthly'].sum() if not bills.empty else 0)} / mo")
    save = moves[moves.purpose == "Saving & investing"]["monthly"].sum() if not moves.empty else 0
    debt = moves[moves.purpose == "Paying down debt"]["monthly"].sum() if not moves.empty else 0
    c2.metric("Automatic saving & investing", f"{money(save)} / mo")
    c3.metric("Automatic debt payments", f"{money(debt)} / mo")

    st.subheader("Bills & subscriptions")
    if bills.empty:
        st.write("None found yet.")
    else:
        changed = bills[bills.note.str.contains("Changed|New", na=False)]
        for r in changed.itertuples():
            st.warning(f"**{r.name}**: {r.note}")
        _table(bills)
    st.caption("“Seen once so far” means it looks like a monthly bill but only one charge has been imported. "
               "It's confirmed once a second month is imported. A price change or a new subscription is flagged here.")

    st.subheader("Automatic transfers")
    if moves.empty:
        st.write("None found yet.")
    else:
        _table(moves, "purpose")
    st.caption("Money moving between your own accounts on a schedule. It isn't counted as spending.")
