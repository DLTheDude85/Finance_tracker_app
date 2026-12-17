from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from finance_tracker import analysis as A

from .common import DATE_COL, colors, hbar, load_data, money, need_data


def render():
    st.title("Spending")
    tx, stm = load_data()
    if need_data(tx):
        return
    c = colors()

    f1, f2 = st.columns([1, 2])
    dmin, dmax = min(tx["date"]), max(tx["date"])
    rng = f1.date_input("Dates", (dmin, dmax), min_value=dmin, max_value=dmax,
                        format="MM/DD/YYYY", key="sp_dates")
    accounts = sorted(tx["account"].unique())
    chosen = f2.multiselect("Accounts", accounts, placeholder="All accounts", key="sp_accts") or accounts
    start, end = (rng if isinstance(rng, tuple) and len(rng) == 2 else (dmin, dmax))

    sel = tx[(tx.date >= start) & (tx.date <= end) & tx.account.isin(chosen) & ~tx.is_transfer]
    inc = sel[sel.category.map(A.is_income)]
    spend = sel[~sel.category.map(A.is_income)]
    money_in = inc["amount_cents"].sum() / 100
    money_out = -spend["amount_cents"].sum() / 100

    m1, m2, m3 = st.columns(3)
    m1.metric("Money in", money(money_in))
    m2.metric("Spending", money(money_out))
    m3.metric("Left over", money(money_in - money_out))
    st.caption("Transfers between your own accounts and credit card payments are left out, "
               "so nothing is counted twice. Refunds reduce spending.")

    by_cat = (spend.groupby("category").agg(cents=("amount_cents", "sum")).reset_index())
    by_cat["spent"] = -by_cat["cents"] / 100
    shown = by_cat[by_cat.spent > 0].sort_values("spent", ascending=False)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Spending by category")
        if shown.empty:
            st.write("No spending in this selection.")
        else:
            st.altair_chart(hbar(shown, "category", "spent", "Spent"), width="stretch")
        neg = by_cat[by_cat.spent < 0]
        if not neg.empty:
            st.caption("Money back (refunds larger than spending): " +
                       ", ".join(f"{r.category} {money(-r.spent)}" for r in neg.itertuples()))

    with right:
        st.subheader("By month")
        sel_m = sel.assign(month=pd.to_datetime(sel["date"]).dt.to_period("M"))
        months = sorted(sel_m["month"].unique())
        partial = {m for m in months if not A.month_fully_covered(m, stm, chosen)}

        def mlabel(m):
            return m.strftime("%b %Y") + (" *" if m in partial else "")
        if months:
            rows = []
            for mth in months:
                part = sel_m[sel_m.month == mth]
                rows.append((mlabel(mth), "Money in", part[part.category.map(A.is_income)]["amount_cents"].sum() / 100))
                rows.append((mlabel(mth), "Spending", -part[~part.category.map(A.is_income)]["amount_cents"].sum() / 100))
            mdf = pd.DataFrame(rows, columns=["month", "kind", "amount"])
            chart = alt.Chart(mdf).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=alt.X("month:N", sort=[mlabel(m) for m in months], title=None,
                        axis=alt.Axis(labelAngle=0, ticks=False)),
                xOffset=alt.XOffset("kind:N", scale=alt.Scale(paddingInner=0.06)),
                y=alt.Y("amount:Q", title=None, axis=alt.Axis(format="$,.0f", tickCount=4, domain=False)),
                color=alt.Color("kind:N", scale=alt.Scale(domain=["Money in", "Spending"], range=[c["s1"], c["s2"]]),
                                legend=alt.Legend(orient="top", title=None)),
                tooltip=[alt.Tooltip("month:N", title="Month"), alt.Tooltip("kind:N", title=" "),
                         alt.Tooltip("amount:Q", title="Amount", format="$,.2f")],
            ).properties(height=300)
            st.altair_chart(chart, width="stretch")
            if partial:
                st.caption("\\* Partial month: at least one account's imported statements don't cover "
                           "the whole month, so its totals are incomplete. Import more statements to fill it in.")
        with st.expander("Which dates each statement covers"):
            cov = stm[["institution", "account", "period_start", "period_end"]].copy()
            cov.columns = ["Institution", "Account", "From", "To"]
            st.dataframe(cov.sort_values(["Institution", "From"]), hide_index=True, width="stretch")

    st.subheader("Look inside a category")
    pick = st.selectbox("Category", ["(choose one)"] + shown["category"].tolist() + sorted(set(inc["category"])),
                        key="sp_pick")
    if pick != "(choose one)":
        part = sel[sel.category == pick].sort_values("date", ascending=False)
        st.dataframe(part[["date", "account", "description", "amount"]], hide_index=True, width="stretch",
                     column_config={"amount": st.column_config.NumberColumn("Amount", format="dollar"),
                                    "date": st.column_config.DateColumn("Date", **DATE_COL),
                                    "account": "Account", "description": "Description"})
