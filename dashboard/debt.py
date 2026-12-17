"""Margin loan payoff and credit card usage."""
from __future__ import annotations

import json
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from finance_tracker import analysis as A

from .common import colors, delta_money, line, load_data, money, need_data

LOAN_PAYMENT_CATEGORY = "Transfer: margin loan payment"
INVEST_CATEGORY = "Transfer: to investing"


def _util_status(pct: float) -> str:
    if pct > 0.30:
        return ":red[:material/error: **High**] · over 30% can lower your credit score"
    if pct > 0.10:
        return ":orange[:material/info: **OK**] · under 10% is best for your score"
    return ":green[:material/check_circle: **Great**] · under 10%"


def _loan_story(changes: pd.DataFrame) -> str:
    up = changes[changes.effect > 0].sort_values("effect", ascending=False)
    down = changes[changes.effect < 0].sort_values("effect")
    net = changes["effect"].sum()
    def join(items):
        items = list(items)
        return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""
    ups = join(f"{money(r.effect)} of {r.what.lower()}" for r in up.itertuples())
    downs = join(f"{money(-r.effect)} of {r.what.lower()}" for r in down.itertuples())
    if net > 0:
        return f"The loan went **up {money(net)}**: {ups} outweighed {downs or 'your payments'}."
    return f"The loan went **down {money(-net)}**: {downs} outweighed {ups or 'new borrowing'}."


def render():
    st.title("Debt & credit")
    tx, stm = load_data()
    if need_data(tx) or stm.empty:
        return
    c = colors()

    # ── margin loan ─────────────────────────────────────────────────────────
    brk = stm[stm.details_json.fillna("").str.contains('"margin_loan"')].sort_values("period_end")
    if not brk.empty:
        last = brk.iloc[-1]
        det = json.loads(last.details_json)
        bal, start_bal = float(det["margin_loan"]), float(det.get("margin_loan_start", det["margin_loan"]))
        rate = float(det.get("margin_rate", 0) or 0)
        st.subheader(f"Margin loan · {last.account}")
        m1, m2, m3 = st.columns(3)
        m1.metric(f"Owed on {date.fromisoformat(last.period_end):%b %d}", money(bal),
                  delta=f"{delta_money(bal - start_bal)} this statement", delta_color="inverse")
        m2.metric("Interest rate", f"{rate:.2f}%" if rate else "—")
        m3.metric("Interest this statement", money(-float(
            tx[(tx.account == last.account) & tx.description.str.contains("Margin Interest", case=False)
               & (tx.date >= date.fromisoformat(last.period_start)) & (tx.date <= date.fromisoformat(last.period_end))
               ]["amount_cents"].sum()) / 100))

        changes = A.margin_loan_changes(last, tx)
        if not changes.empty:
            st.markdown(_loan_story(changes))
            ch = changes.assign(direction=changes.effect.map(lambda v: "Raised the loan" if v > 0 else "Lowered the loan"))
            chart = alt.Chart(ch).mark_bar(cornerRadiusEnd=4, height=16).encode(
                y=alt.Y("what:N", sort="-x", title=None, axis=alt.Axis(ticks=False, domain=False, labelLimit=220)),
                x=alt.X("effect:Q", title=None, axis=alt.Axis(format="$,.0f", tickCount=5)),
                color=alt.Color("direction:N", scale=alt.Scale(domain=["Lowered the loan", "Raised the loan"],
                                                               range=[c["s1"], c["s2"]]),
                                legend=alt.Legend(orient="top", title=None)),
                tooltip=[alt.Tooltip("what:N", title=" "), alt.Tooltip("effect:Q", title="Effect on loan", format="+$,.2f")],
            ).properties(height=alt.Step(34))
            st.altair_chart(chart, width="stretch")
            st.caption("Withdrawals and stock purchases made while the account has no spare cash are "
                       "paid for with borrowed money, so they add to the loan.")

        hist = []
        for r in brk.itertuples():
            d = json.loads(r.details_json)
            if "margin_loan_start" in d:
                hist.append((pd.Timestamp(r.period_start), float(d["margin_loan_start"])))
            hist.append((pd.Timestamp(r.period_end), float(d["margin_loan"])))
        hist = pd.DataFrame(hist, columns=["date", "owed"]).drop_duplicates("date", keep="last")
        if len(hist) >= 2:
            st.markdown("**Loan balance over time**")
            st.altair_chart(line(hist, "date", "owed", tooltip_title="Owed").properties(height=220),
                            width="stretch")

        st.markdown("**When will it be paid off?**")
        est = A.monthly_rate_of(tx, LOAN_PAYMENT_CATEGORY)
        p1, p2 = st.columns([1, 2])
        pay = p1.number_input("Paid toward the loan each month", min_value=0.0, step=10.0,
                              value=float(round(est, 2)) if est else 100.0, format="%.2f",
                              help="Starts at what your automatic payments add up to. Try other amounts.")
        plan = A.payoff_plan(bal, rate, pay, date.fromisoformat(last.period_end))
        with p2:
            if bal <= 0:
                st.success("No margin loan right now.")
            elif plan.months is None:
                st.error("At this amount the payments don't keep up with the interest, so the loan never gets paid off.")
            else:
                st.markdown(f"Paid off in about **{plan.months} months** (around **{plan.payoff_date:%B %Y}**), "
                            f"with about **{money(plan.total_interest)}** in interest.")
                invest = A.monthly_rate_of(tx, INVEST_CATEGORY)
                faster = A.payoff_plan(bal, rate, pay + invest, date.fromisoformat(last.period_end)) if invest else None
                if faster and faster.months and faster.months < plan.months:
                    st.caption(f"If the {money(invest)} a month going to investing went to the loan instead, it would be "
                               f"paid off around {faster.payoff_date:%B %Y}, "
                               f"{plan.months - faster.months} months sooner, saving about "
                               f"{money(plan.total_interest - faster.total_interest)} in interest.")
                st.caption("Assumes no new withdrawals or stock purchases on borrowed money.")
        if plan.months:
            sched = pd.DataFrame(plan.schedule, columns=["date", "owed"])
            sched["date"] = pd.to_datetime(sched["date"])
            st.altair_chart(line(sched, "date", "owed", tooltip_title="Projected owed").properties(height=220),
                            width="stretch")

    # ── credit cards ────────────────────────────────────────────────────────
    cards = A.latest_statements(stm)
    cards = cards[cards.kind == "credit"]
    if not cards.empty:
        st.subheader("Credit cards")
        total_bal = total_lim = 0.0
        for r in cards.itertuples():
            d = json.loads(r.details_json or "{}")
            owed = -(r.closing_cents or 0) / 100
            limit = float(d.get("credit_limit", 0) or 0)
            total_bal += owed
            total_lim += limit
            st.markdown(f"**{r.account} ··{r.account_last4}**  ·  statement closed "
                        f"{date.fromisoformat(r.period_end):%b %d, %Y}")
            a, b = st.columns([3, 2])
            with a:
                if limit:
                    pct = owed / limit
                    st.progress(min(pct, 1.0))
                    st.caption(f"{money(owed)} of {money(limit, False)} limit · {pct:.0%} used")
                else:
                    st.caption(f"{money(owed)} owed (credit limit not found on statement)")
            with b:
                if limit:
                    st.markdown(_util_status(owed / limit))
                due, minimum = d.get("due_date"), d.get("min_payment")
                if due:
                    paid = tx[(tx.category == "Credit card payment")
                              & ((tx.institution == r.institution) | (tx.other_side == r.institution))
                              & (tx.date > date.fromisoformat(r.period_end))]
                    note = " · :green[payment received]" if not paid.empty else ""
                    st.caption(f"Due {date.fromisoformat(due):%b %d}" +
                               (f" · minimum {money(float(minimum))}" if minimum else "") +
                               (f" · statement balance {money(owed)}" if owed else "") + note)
        if total_lim:
            st.caption(f"All cards together: {money(total_bal)} of {money(total_lim, False)} "
                       f"({total_bal / total_lim:.0%} used). Paying the full statement balance by the due date "
                       "avoids interest.")
