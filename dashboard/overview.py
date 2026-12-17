from __future__ import annotations

import pandas as pd
import streamlit as st

from finance_tracker import analysis as A

from .common import DATE_COL, delta_money, line, load_data, money, need_data


def render():
    st.title("Overview")
    tx, stm = load_data()
    if need_data(tx) or stm.empty:
        return

    acc = A.current_balances(stm)
    totals = acc.groupby("group")["Balance"].sum()
    cash = totals.get("Cash & savings", 0.0)
    inv = totals.get("Investments", 0.0)
    debt = totals.get("Credit cards & loans", 0.0)

    hist = A.net_worth_history(stm)
    complete = hist[hist.complete]
    delta = None
    if len(complete) >= 2:
        delta = complete.iloc[-1].net_worth - complete.iloc[-2].net_worth
        prev_label = complete.iloc[-2].date.strftime("%b %d")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Net worth", money(cash + inv + debt),
              delta=f"{delta_money(delta)} since {prev_label}" if delta is not None else None)
    c2.metric("Cash & savings", money(cash))
    c3.metric("Investments", money(inv))
    c4.metric("Owed", money(-debt) if debt else "$0.00")
    st.caption("Each balance comes from that account's most recent statement, so the dates differ.")

    st.subheader("Net worth over time")
    if len(complete) >= 2:
        df = complete[["date", "net_worth"]].copy()
        df["date"] = pd.to_datetime(df["date"])
        st.altair_chart(line(df, "date", "net_worth", tooltip_title="Net worth"), width="stretch")
    else:
        st.write("This chart fills in as you import more months of statements. "
                 "It needs at least two dates where every account has a known balance.")
    skipped = hist[~hist.complete]
    if not skipped.empty:
        with st.expander("Why some dates aren't on the chart"):
            st.write("A date is only plotted once every account has a known balance on or before it, "
                     "so the total isn't missing anything. These dates were left out:")
            st.dataframe(skipped[["date", "missing"]].rename(columns={"date": "Date", "missing": "No balance yet for"}),
                         hide_index=True, width="stretch",
                         column_config={"Date": st.column_config.DateColumn(**DATE_COL)})

    for group in A.GROUPS:
        part = acc[acc.group == group].drop(columns="group").sort_values(
            "Balance", ascending=group == "Credit cards & loans")
        if part.empty:
            continue
        st.subheader(f"{group} · {money(part['Balance'].sum())}")
        st.dataframe(part, hide_index=True, width="stretch",
                     column_config={"Balance": st.column_config.NumberColumn(format="dollar"),
                                    "As of": st.column_config.DateColumn(**DATE_COL)})
