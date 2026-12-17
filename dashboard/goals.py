"""Savings goals: a target amount by a target date, with progress and a plan."""
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from finance_tracker import analysis as A
from finance_tracker import store

from .common import get_con, load_data, money

MANUAL = "I'll type in how much I've saved"
STATUS = {
    "Reached": ":green[:material/celebration: **Reached**]",
    "On track": ":green[:material/check_circle: **On track**]",
    "Behind": ":orange[:material/warning: **Behind**]",
    "Past date": ":red[:material/error: **Past the target date**]",
    "No plan yet": ":gray[:material/help: **No monthly amount yet**]",
}


def _accounts(stm):
    """Accounts a goal can be linked to, with their latest balance."""
    if stm.empty:
        return {}
    latest = A.latest_statements(stm)
    latest = latest[latest.kind != "credit"]
    return {r.account: (r.closing_cents or 0) / 100 for r in latest.itertuples()}


def _goal_form(key: str, accounts: dict, goal: dict | None = None):
    g = goal or {}
    with st.form(key, clear_on_submit=goal is None, border=False):
        c1, c2, c3 = st.columns([2, 1, 1])
        name = c1.text_input("Goal", value=g.get("name", ""), placeholder="e.g. Vacation, new car, house down payment")
        target = c2.number_input("Target amount", min_value=0.0, step=100.0, format="%.2f",
                                 value=(g["target_cents"] / 100) if g else None, placeholder="$")
        when = c3.date_input("Reach it by", format="MM/DD/YYYY",
                             value=date.fromisoformat(g["target_date"]) if g else date.today() + timedelta(days=365),
                             min_value=date.today() - timedelta(days=3650))
        opts = [MANUAL] + list(accounts)
        idx = opts.index(g["account"]) if g.get("account") in opts else 0
        d1, d2, d3 = st.columns([2, 1, 1])
        where = d1.selectbox("Where is the money for this goal?", opts, index=idx,
                             format_func=lambda a: a if a == MANUAL else f"{a} (now {money(accounts[a])})",
                             help="Pick an account to follow its balance automatically, or type the amount yourself.")
        saved = d2.number_input("Saved so far", min_value=0.0, step=50.0, format="%.2f",
                                value=(g.get("saved_cents") or 0) / 100,
                                help="Only used when you type the amount yourself.")
        monthly = d3.number_input("Plan to add per month (optional)", min_value=0.0, step=25.0, format="%.2f",
                                  value=(g["monthly_cents"] / 100) if g.get("monthly_cents") else None,
                                  placeholder="Auto",
                                  help="Leave blank to use what you've actually been adding to the linked account.")
        submitted = st.form_submit_button("Save goal" if goal else "Add goal", type="primary")
    if submitted:
        if not name.strip() or not target:
            st.error("Give the goal a name and a target amount.")
            return None
        return {
            "name": name.strip(), "target_cents": round(target * 100), "target_date": when.isoformat(),
            "account": None if where == MANUAL else where,
            "saved_cents": round(saved * 100) if where == MANUAL else None,
            "monthly_cents": round(monthly * 100) if monthly else None,
        }
    return None


def render():
    st.title("Goals")
    tx, stm = load_data()
    accounts = _accounts(stm)
    today = date.today()

    con = get_con()
    goals = store.get_goals(con)
    con.close()

    if not goals:
        st.info("Set a goal (a vacation, a car, a house down payment, anything) with an amount and a date. "
                "You'll see how much to put aside each month and whether you're on track. "
                "If you keep the money in its own account (like a savings bucket for a trip), link it "
                "so progress updates by itself.")

    for g in goals:
        target = g["target_cents"] / 100
        linked = g.get("account")
        if linked and linked in accounts:
            saved = accounts[linked]
            detected = A.account_contributions_per_month(tx, stm, linked) if not tx.empty else 0.0
        else:
            saved, detected = (g.get("saved_cents") or 0) / 100, 0.0
        planned = (g["monthly_cents"] / 100) if g.get("monthly_cents") else None
        pace = planned if planned is not None else (detected or None)
        when = date.fromisoformat(g["target_date"])
        plan = A.goal_plan(target, saved, when, today, pace)

        with st.container(border=True):
            h1, h2 = st.columns([3, 1.3])
            h1.subheader(g["name"])
            h2.markdown(STATUS[plan.status])
            st.progress(min(saved / target, 1.0) if target else 0.0)
            months = plan.months_left
            span = f"{months:.0f} months away" if months >= 1.5 else ("about a month away" if months >= 0.5 else "")
            st.caption(f"{money(saved)} of {money(target)} · {money(plan.remaining)} to go · "
                       f"by {when:%b %d, %Y}" + (f" ({span})" if span else "") +
                       (f" · following **{linked}**" if linked else ""))

            if plan.status != "Reached":
                m1, m2, m3 = st.columns(3)
                m1.metric("Needed per month", money(plan.per_month_needed))
                m2.metric("Needed per week", money(plan.per_week_needed))
                m3.metric("You're adding" if planned is None else "You plan to add",
                          f"{money(pace)} / mo" if pace else "—")
                if plan.projected_date and plan.status in ("On track", "Behind"):
                    gap = (when - plan.projected_date).days / 30.44
                    if plan.status == "On track":
                        early = f", about {gap:.0f} month{'s' if round(gap) != 1 else ''} early" if gap >= 1 else ""
                        st.markdown(f"At this pace you'll reach it around **{plan.projected_date:%B %Y}**{early}.")
                    else:
                        st.markdown(f"At this pace you'd reach it around **{plan.projected_date:%B %Y}**. "
                                    f"Adding **{money(plan.per_month_needed - pace)} more per month** gets you there on time.")
                elif plan.status == "No plan yet":
                    st.markdown(f"Put aside **{money(plan.per_month_needed)} a month** "
                                f"(about {money(plan.per_week_needed)} a week) to make it by {when:%B %Y}.")
                if linked and planned is None and detected:
                    st.caption(f"“You're adding” is the average of the transfers into {linked} "
                               "in your imported statements. Withdrawals aren't subtracted.")
            else:
                st.markdown("You've reached this goal. :material/celebration:")

            with st.expander("Edit or delete"):
                updated = _goal_form(f"edit_{g['id']}", accounts, g)
                if updated:
                    con = get_con()
                    store.save_goal(con, updated, g["id"])
                    con.close()
                    st.toast("Goal saved")
                    st.rerun()
                if st.button("Delete this goal", key=f"del_{g['id']}", icon=":material/delete:"):
                    con = get_con()
                    store.delete_goal(con, g["id"])
                    con.close()
                    st.rerun()

    with st.expander("Add a goal", expanded=not goals, icon=":material/add:"):
        new = _goal_form("new_goal", accounts)
        if new:
            con = get_con()
            store.save_goal(con, new)
            con.close()
            st.toast(f"Added “{new['name']}”")
            st.rerun()
