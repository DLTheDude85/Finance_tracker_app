from __future__ import annotations

import pandas as pd
import streamlit as st

from finance_tracker import analysis as A
from finance_tracker import store

from .common import get_con, load_data, money, need_data

CLOSE = 0.8  # 80% used = "close to limit"


def _status(pct: float) -> str:
    if pct > 1:
        return ":red[:material/error: **Over budget**]"
    if pct >= CLOSE:
        return ":orange[:material/warning: **Close to limit**]"
    return ":green[:material/check_circle: **On track**]"


def render():
    st.title("Budgets")
    tx, stm = load_data()
    if need_data(tx):
        return

    con = get_con()
    budgets = {k: float(v) for k, v in store.get_budgets(con).items()}
    con.close()
    suggested = A.suggest_budgets(tx, stm)

    months = sorted({pd.Period(d, "M") for d in tx["date"]})[::-1]
    month = st.selectbox("Month", months, format_func=lambda m: m.strftime("%B %Y"), key="bud_month")

    if not budgets:
        st.info("You haven't set any budgets yet. Start from your average spending, then adjust below.")
        if st.button("Fill in budgets from my average spending", type="primary"):
            con = get_con()
            store.set_budgets(con, suggested)
            con.commit()
            con.close()
            st.rerun()
    else:
        status = A.budget_status(tx, month, budgets)
        total_b, total_s = status["budget"].sum(), status["spent"].sum()
        c1, c2, c3 = st.columns(3)
        c1.metric("Budgeted", money(total_b))
        c2.metric("Spent", money(total_s))
        c3.metric("Left" if total_b >= total_s else "Over by", money(abs(total_b - total_s)))
        if not A.month_fully_covered(month, stm):
            st.caption(f":material/info: {month.strftime('%B %Y')} isn't fully imported for every account yet, "
                       "so some spending may be missing.")

        for r in status.itertuples():
            a, b = st.columns([3, 1.4])
            with a:
                st.markdown(f"**{r.category}**")
                st.progress(min(max(r.pct, 0.0), 1.0))
            with b:
                st.markdown(_status(r.pct))
                if r.left >= 0:
                    st.caption(f"{money(r.spent, False)} of {money(r.budget, False)} · {money(r.left, False)} left")
                else:
                    st.caption(f"{money(r.spent, False)} of {money(r.budget, False)} · {money(-r.left, False)} over")

        s = A.spending(tx)
        s = s[pd.to_datetime(s["date"]).dt.to_period("M") == month]
        extra = s[~s.category.isin(budgets)].groupby("category")["spent"].sum()
        extra = extra[extra > 0].sort_values(ascending=False)
        if not extra.empty:
            st.caption("Spending with no budget this month: " +
                       ", ".join(f"{c} {money(v, False)}" for c, v in extra.items()))

    st.divider()
    with st.expander("Set or change budgets", expanded=not budgets):
        cats = sorted(set(suggested) | set(budgets) | set(A.spending(tx)["category"]))
        df = pd.DataFrame({
            "Category": cats,
            "Average per month": [suggested.get(c) for c in cats],
            "Monthly budget": [budgets.get(c) for c in cats],
        })
        st.caption("Type a monthly limit for each category you want to track. Leave it blank to skip a category. "
                   "The average is based on the dates your imported statements cover.")
        edited = st.data_editor(
            df, hide_index=True, width="stretch", key="bud_editor",
            disabled=["Category", "Average per month"],
            column_config={
                "Average per month": st.column_config.NumberColumn(format="dollar"),
                "Monthly budget": st.column_config.NumberColumn(format="dollar", min_value=0, step=5),
            })
        if st.button("Save budgets", type="primary"):
            new = {r["Category"]: r["Monthly budget"] for _, r in edited.iterrows()
                   if pd.notna(r["Monthly budget"]) and r["Monthly budget"] > 0}
            con = get_con()
            store.set_budgets(con, new)
            con.commit()
            con.close()
            st.toast(f"Saved {len(new)} budget(s)")
            st.rerun()
