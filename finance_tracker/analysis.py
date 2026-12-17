"""The math behind the dashboard: balances, net worth over time, budgets, debt
payoff and recurring charges. Plain functions on pandas DataFrames so they can
be checked without the dashboard running.

`tx`  = the transactions table (needs columns: date, account, institution,
        description, amount_cents, category, is_transfer)
`stm` = the statements table
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

GROUPS = ["Cash & savings", "Investments", "Credit cards & loans"]


def is_income(cat: str) -> bool:
    return str(cat).startswith("Income")


def _income_mask(df: pd.DataFrame) -> pd.Series:
    """True/False per row (stays boolean even when df is empty)."""
    return df["category"].map(is_income).astype(bool)


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def _details(row) -> dict:
    try:
        return json.loads(row.details_json or "{}")
    except (TypeError, ValueError, AttributeError):
        return {}


# ── balances & net worth ────────────────────────────────────────────────────
def latest_statements(stm: pd.DataFrame) -> pd.DataFrame:
    return (stm.sort_values("period_end")
               .groupby(["institution", "account", "account_last4"], as_index=False).last())


def balance_rows(institution, account, last4, kind, balance: float, details: dict, as_of):
    """How one account's balance shows up on the Overview. A brokerage with a
    margin loan becomes two rows: what you own, and what you've borrowed."""
    label = f"{account} ··{last4}"
    if kind == "credit":
        return [("Credit cards & loans", institution, label, balance, as_of)]
    if kind == "investment" and "margin_loan" in details:
        rows = [("Investments", institution, label, float(details["holdings"]), as_of)]
        if float(details["margin_loan"]):
            rows.append(("Credit cards & loans", institution, f"Margin loan ··{last4}",
                         -float(details["margin_loan"]), as_of))
        return rows
    if kind == "investment":
        return [("Investments", institution, label, balance, as_of)]
    return [("Cash & savings", institution, label, balance, as_of)]


def current_balances(stm: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in latest_statements(stm).itertuples():
        rows += balance_rows(r.institution, r.account, r.account_last4, r.kind,
                             (r.closing_cents or 0) / 100, _details(r), _d(r.period_end))
    return pd.DataFrame(rows, columns=["group", "Institution", "Account", "Balance", "As of"])


def net_worth_history(stm: pd.DataFrame) -> pd.DataFrame:
    """Net worth at each month end (and the latest statement date).

    Every statement gives two known balances per account: the opening balance
    on its first day and the closing balance on its last day. For each date we
    use each account's most recent known balance. A point is "complete" only
    if every account had a known balance by then; otherwise the accounts
    missing are listed so the chart can say so.
    """
    if stm.empty:
        return pd.DataFrame(columns=["date", "net_worth", "complete", "missing", "accounts"])
    points = []  # (account key, date, balance)
    for r in stm.itertuples():
        key = f"{r.account} ··{r.account_last4}"
        if r.opening_cents is not None:
            points.append((key, _d(r.period_start), r.opening_cents / 100))
        if r.closing_cents is not None:
            points.append((key, _d(r.period_end), r.closing_cents / 100))
    pts = pd.DataFrame(points, columns=["key", "date", "bal"]).sort_values("date")
    keys = sorted(pts["key"].unique())
    first, last = pts["date"].min(), pts["date"].max()

    dates, m = [], pd.Period(first, "M")
    while m.end_time.date() < last:
        dates.append(m.end_time.date())
        m += 1
    dates.append(last)

    out = []
    for d in dates:
        known = pts[pts.date <= d].groupby("key").last()
        missing = [k for k in keys if k not in known.index]
        out.append((d, float(known["bal"].sum()), not missing, ", ".join(missing), len(known)))
    return pd.DataFrame(out, columns=["date", "net_worth", "complete", "missing", "accounts"])


# ── coverage ────────────────────────────────────────────────────────────────
def month_fully_covered(month: pd.Period, stm: pd.DataFrame, accounts=None) -> bool:
    """True if every (selected) account has statements covering every day of the month."""
    first, last = month.start_time.date(), month.end_time.date()
    sub = stm if accounts is None else stm[stm.account.isin(accounts)]
    for _, grp in sub.groupby("account"):
        day = first
        for r in grp.sort_values("period_start").itertuples():
            ps, pe = _d(r.period_start), _d(r.period_end)
            if ps <= day <= pe:
                day = pe + timedelta(days=1)
            if day > last:
                break
        if day <= last:
            return False
    return True


# ── budgets ─────────────────────────────────────────────────────────────────
def spending(tx: pd.DataFrame) -> pd.DataFrame:
    """Real spending only: no transfers, no income. Positive = money spent."""
    s = tx[~tx.is_transfer.astype(bool) & ~_income_mask(tx)].copy()
    s["spent"] = -s["amount_cents"] / 100
    return s


def budget_status(tx: pd.DataFrame, month: pd.Period, budgets: dict) -> pd.DataFrame:
    s = spending(tx)
    s = s[pd.to_datetime(s["date"]).dt.to_period("M") == month]
    spent = s.groupby("category")["spent"].sum()
    rows = []
    for cat, limit in budgets.items():
        limit = float(limit)
        used = float(spent.get(cat, 0.0))
        rows.append((cat, limit, used, limit - used, used / limit if limit else 0.0))
    df = pd.DataFrame(rows, columns=["category", "budget", "spent", "left", "pct"])
    return df.sort_values("pct", ascending=False).reset_index(drop=True)


def covered_days(stm: pd.DataFrame, account: str) -> int:
    """How many days the imported statements for an account cover."""
    days = set()
    for r in stm[stm.account == account].itertuples():
        d, end = _d(r.period_start), _d(r.period_end)
        while d <= end:
            days.add(d)
            d += timedelta(days=1)
    return len(days)


def suggest_budgets(tx: pd.DataFrame, stm: pd.DataFrame) -> dict[str, float]:
    """Average monthly spending per category, rounded up to the next $10.
    Each account's spending is averaged over the days its statements cover,
    so an account with only a few weeks imported isn't under-counted."""
    s = spending(tx)
    if s.empty:
        return {}
    per: dict[str, float] = {}
    for (cat, acct), v in s.groupby(["category", "account"])["spent"].sum().items():
        months = max(covered_days(stm, acct), 1) / 30.44
        per[cat] = per.get(cat, 0.0) + v / months
    return {c: float(math.ceil(v / 10) * 10) for c, v in per.items() if v > 0}


# ── debt ────────────────────────────────────────────────────────────────────
@dataclass
class Payoff:
    months: int | None          # None = never paid off at this payment
    total_interest: float
    payoff_date: date | None
    schedule: list[tuple[date, float]]


def payoff_plan(balance: float, apr_pct: float, monthly_payment: float, start: date) -> Payoff:
    r = apr_pct / 100 / 12
    bal, interest, sched, d = balance, 0.0, [(start, balance)], start
    if monthly_payment <= bal * r + 0.005:
        return Payoff(None, 0.0, None, sched)
    for n in range(1, 601):
        i = bal * r
        interest += i
        bal = bal + i - monthly_payment
        d = (pd.Timestamp(start) + pd.DateOffset(months=n)).date()
        if bal <= 0.005:
            sched.append((d, 0.0))
            return Payoff(n, round(interest, 2), d, sched)
        sched.append((d, round(bal, 2)))
    return Payoff(None, round(interest, 2), None, sched)


def monthly_rate_of(tx: pd.DataFrame, category: str) -> float:
    """Estimate how much goes to `category` per month from the transfers that
    have been imported (counted once, from the paying side)."""
    p = tx[(tx.category == category) & (tx.amount_cents < 0)].sort_values("date")
    if p.empty:
        return 0.0
    dates = list(p["date"])
    gaps = [(b - a).days for a, b in zip(dates, dates[1:]) if (b - a).days > 0]
    step = sorted(gaps)[len(gaps) // 2] if gaps else 30
    span = (dates[-1] - dates[0]).days + step
    return float(-p["amount_cents"].sum() / 100 / span * 30.44)


def margin_loan_changes(stm_row, tx: pd.DataFrame) -> pd.DataFrame:
    """What moved the margin loan during one brokerage statement.
    Positive 'effect' = the loan went UP."""
    det = _details(stm_row)
    ps, pe = _d(stm_row.period_start), _d(stm_row.period_end)
    t = tx[(tx.account == stm_row.account) & (tx.date >= ps) & (tx.date <= pe)]
    desc = t["description"].str.lower()

    def total(mask):
        return float(t[mask]["amount_cents"].sum() / 100)
    deposits = total(desc.str.startswith("ach deposit"))
    withdrawals = total(desc.str.startswith("ach withdrawal"))
    earned = total(_income_mask(t))
    interest = total(desc.str.contains("margin interest"))
    bought = float(det.get("securities_purchased", 0))
    sold = float(det.get("securities_sold", 0))
    rows = [
        ("Your deposits", -deposits),
        ("Dividends & other earnings", -earned),
        ("Stock sales", -sold),
        ("Withdrawals to your bank", -withdrawals),
        ("Stock purchases", bought),
        ("Margin interest charged", -interest),
    ]
    return pd.DataFrame([r for r in rows if abs(r[1]) >= 0.005], columns=["what", "effect"])


# ── recurring charges ───────────────────────────────────────────────────────
SUBSCRIPTION_LIKE = ("Subscriptions", "Utilities & internet", "Fitness")
FREQS = [  # (label, min days, max days, per month)
    ("Weekly", 6, 8, 52 / 12), ("Every 2 weeks", 13, 16, 26 / 12),
    ("Monthly", 26, 35, 1.0), ("Quarterly", 85, 95, 1 / 3), ("Yearly", 355, 375, 1 / 12),
]


def merchant_key(desc: str) -> str:
    """'AMAZON PRIME*AB12CD34E SEATTLE WA' -> 'AMAZON PRIME'.
    Keeps the leading words and stops at the first ID/number-like word."""
    out = []
    for tok in re.split(r"[\s*]+", str(desc).upper()):
        if not tok or sum(ch.isdigit() for ch in tok) >= 3 or re.fullmatch(r"#\d+", tok):
            break
        out.append(tok)
        if len(out) == 3:
            break
    return " ".join(out) or str(desc).upper()[:20]


def _frequency(dates: list[date]):
    gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
    if not gaps:
        return None, None
    med = sorted(gaps)[len(gaps) // 2]
    for label, lo, hi, per_month in FREQS:
        if lo <= med <= hi and all(lo - 3 <= g <= hi + 3 for g in gaps):
            return label, per_month
    return None, None


def _next_date(last: date, label: str | None) -> date:
    step = {"Weekly": 7, "Every 2 weeks": 14}.get(label or "")
    if step:
        return last + timedelta(days=step)
    months = {"Quarterly": 3, "Yearly": 12}.get(label or "", 1)
    return (pd.Timestamp(last) + pd.DateOffset(months=months)).date()


def transfer_purpose(category: str, destination: str) -> str:
    if category == "Credit card payment" or "loan payment" in category:
        return "Paying down debt"
    if category in ("Transfer: to savings", "Transfer: to investing"):
        return "Saving & investing"
    if category == "Transfer: between own accounts" and destination and "Checking" not in destination:
        return "Saving & investing"
    return "Other"


def find_recurring(tx: pd.DataFrame, transfers: bool = False) -> pd.DataFrame:
    """Bills & subscriptions (transfers=False) or automatic transfers out of your
    bank accounts (transfers=True).

    Counted as recurring when it repeats on a steady schedule (weekly, monthly,
    ...) for about the same amount, or, for subscription-type categories, after
    a single charge (marked "Seen once so far").
    """
    cols = ["name", "category", "account", "frequency", "last_date", "last_amount",
            "monthly", "next_date", "times_seen", "note", "purpose"]
    if tx.empty:
        return pd.DataFrame(columns=cols)
    out = tx[tx.amount_cents < 0].copy()
    if transfers:
        out = out[out.is_transfer]
        # (each transfer is counted once: only the side the money leaves is negative)
    else:
        out = out[~out.is_transfer]
    if out.empty:
        return pd.DataFrame(columns=cols)
    out["key"] = out["description"].map(merchant_key)
    out["amt"] = -out["amount_cents"] / 100
    acct_start = tx.groupby("account")["date"].min()
    account_of = dict(zip(tx["txn_id"], tx["account"])) if "txn_id" in tx else {}
    newest = max(tx["date"])

    groups = []
    for _, g in out.groupby("key"):
        # Card payments change every month: keep them together. Other transfers
        # with the same description but different fixed amounts (e.g. two
        # automatic payments) are separate schedules.
        if transfers and g["category"].iloc[-1] != "Credit card payment":
            groups += [gg for _, gg in g.groupby("amt")]
        else:
            groups.append(g)

    rows = []
    for g in groups:
        g = g.sort_values("date")
        dates, amts = list(g["date"]), list(g["amt"])
        cat, acct = g["category"].iloc[-1], g["account"].iloc[-1]
        freq, per_month = _frequency(dates)
        mean = sum(amts) / len(amts)
        steady = (max(amts) - min(amts)) <= max(1.0, 0.05 * mean)
        varies = cat in SUBSCRIPTION_LIKE or cat == "Credit card payment"
        note = ""
        if len(g) >= 2 and freq and (steady or varies):
            pass
        elif len(g) == 1 and varies:
            freq, per_month, note = "Monthly?", 1.0, "Seen once so far"
        else:
            continue
        recent = amts[-3:]
        recent_steady = max(recent) - min(recent) < 0.5
        typical = amts[-1] if recent_steady else sum(recent) / len(recent)
        # a price change: the amount had been the same, then the latest one differs
        before = amts[-4:-1]
        if len(before) >= 1 and max(before) - min(before) < 0.5 and abs(amts[-1] - before[-1]) >= 0.5:
            note = f"Changed from ${before[-1]:,.2f} to ${amts[-1]:,.2f}"
        elif not recent_steady:
            note = f"Varies (avg of last {len(recent)})"
        if (dates[0] - acct_start[acct]).days >= 45 and dates[0] >= newest - timedelta(days=62):
            note = (note + "; " if note else "") + "New recurring charge"
        name, purpose = merchant_key(g["description"].iloc[-1]).title(), ""
        if transfers:
            dests = [account_of.get(m) for m in g.get("transfer_match", pd.Series(dtype=str)) if m]
            dest = next((d for d in reversed(dests) if d), "")
            if cat in ("Transfer: between own accounts", "Transfer: to savings") and dest:
                name = f"To {dest}"
            elif cat.startswith("Transfer: "):
                name = cat[len("Transfer: "):].replace("to ", "To ", 1)
                name = name[0].upper() + name[1:]
            elif cat == "Credit card payment":
                card = dest or (g["other_side"].iloc[-1] if "other_side" in g else "")
                name = f"{card} payment" if card else f"{name} (card payment)"
            purpose = transfer_purpose(cat, dest)
        rows.append((name, cat, acct, freq, dates[-1], round(typical, 2), typical * per_month,
                     _next_date(dates[-1], freq.rstrip("?")), len(g), note, purpose))
    df = pd.DataFrame(rows, columns=cols)
    return df.sort_values("monthly", ascending=False).reset_index(drop=True)


# ── comparing periods (year vs year, month vs month) ────────────────────────
def same_period_last_year(start: date, end: date) -> tuple[date, date]:
    def back(d: date) -> date:
        try:
            return d.replace(year=d.year - 1)
        except ValueError:  # Feb 29 -> Feb 28
            return d.replace(year=d.year - 1, day=28)
    return back(start), back(end)


def period_totals(tx: pd.DataFrame, start: date, end: date) -> dict:
    """Money in, spending and spending by category between two dates (inclusive)."""
    t = tx[(tx.date >= start) & (tx.date <= end) & ~tx.is_transfer.astype(bool)]
    inc = t[_income_mask(t)]
    sp = t[~_income_mask(t)]
    by_cat = (-sp.groupby("category")["amount_cents"].sum() / 100)
    return {"money_in": float(inc["amount_cents"].sum() / 100),
            "spending": float(-sp["amount_cents"].sum() / 100),
            "by_category": by_cat, "count": len(t)}


def compare_categories(a: dict, b: dict) -> pd.DataFrame:
    """Side-by-side spending per category for two periods (a = earlier, b = later)."""
    cats = sorted(set(a["by_category"].index) | set(b["by_category"].index))
    rows = []
    for c in cats:
        x, y = float(a["by_category"].get(c, 0.0)), float(b["by_category"].get(c, 0.0))
        pct = (y - x) / x if x > 0 else None
        rows.append((c, x, y, y - x, pct))
    df = pd.DataFrame(rows, columns=["category", "a", "b", "change", "pct"])
    df = df[(df.a.abs() >= 0.005) | (df.b.abs() >= 0.005)]
    return df.sort_values("b", ascending=False).reset_index(drop=True)


def monthly_totals_by_year(tx: pd.DataFrame, years: list[int]) -> pd.DataFrame:
    """For each year and calendar month: money in and spending."""
    t = tx[~tx.is_transfer].copy()
    d = pd.to_datetime(t["date"])
    t["year"], t["month"] = d.dt.year, d.dt.month
    t = t[t.year.isin(years)]
    t["inc"] = _income_mask(t)
    rows = []
    for (y, m), g in t.groupby(["year", "month"]):
        rows.append((int(y), int(m), float(g[g.inc]["amount_cents"].sum() / 100),
                     float(-g[~g.inc]["amount_cents"].sum() / 100)))
    return pd.DataFrame(rows, columns=["year", "month", "money_in", "spending"])


def incomplete_months(stm: pd.DataFrame, start: date, end: date) -> list[pd.Period]:
    """Months in the range that some account's statements don't fully cover."""
    if stm.empty:
        return []
    months = pd.period_range(pd.Period(start, "M"), pd.Period(end, "M"), freq="M")
    # only judge accounts that existed by then (had a statement starting before month end)
    out = []
    for m in months:
        live = [a for a, g in stm.groupby("account")
                if min(_d(x) for x in g.period_start) <= m.end_time.date()]
        if not live or not month_fully_covered(m, stm, live):
            out.append(m)
    return out


def coverage_gaps(stm: pd.DataFrame, start: date, end: date) -> tuple[list[pd.Period], list[pd.Period]]:
    """(months with no statements at all, months only partly imported) in a range."""
    none, partial = [], []
    if stm.empty:
        return list(pd.period_range(pd.Period(start, "M"), pd.Period(end, "M"), freq="M")), []
    for m in pd.period_range(pd.Period(start, "M"), pd.Period(end, "M"), freq="M"):
        ms, me = m.start_time.date(), m.end_time.date()
        touching = stm[(stm.period_start.map(_d) <= me) & (stm.period_end.map(_d) >= ms)]
        if touching.empty:
            none.append(m)
        elif not month_fully_covered(m, stm, sorted(set(stm.account))):
            partial.append(m)
    return none, partial


def month_ranges(months: list[pd.Period]) -> str:
    """[Jan25, Feb25, Mar25, Jun25] -> 'Jan–Mar 2025, Jun 2025'"""
    out, run = [], []
    for m in sorted(months):
        if run and m != run[-1] + 1:
            out.append(run)
            run = []
        run.append(m)
    if run:
        out.append(run)

    def fmt(r):
        if len(r) == 1:
            return r[0].strftime("%b %Y")
        if r[0].year == r[-1].year:
            return f"{r[0].strftime('%b')}–{r[-1].strftime('%b %Y')}"
        return f"{r[0].strftime('%b %Y')}–{r[-1].strftime('%b %Y')}"
    return ", ".join(fmt(r) for r in out)



# ── savings goals ───────────────────────────────────────────────────────────
@dataclass
class GoalPlan:
    remaining: float
    months_left: float            # until the target date (0 if past)
    per_month_needed: float
    per_week_needed: float
    projected_date: date | None   # at the given pace; None if pace is zero
    status: str                   # "Reached", "On track", "Behind", "Past date", "No plan yet"


def goal_plan(target: float, saved: float, target_date: date, today: date,
              monthly_pace: float | None) -> GoalPlan:
    remaining = max(target - saved, 0.0)
    days_left = (target_date - today).days
    months_left = max(days_left, 0) / 30.44
    if remaining <= 0:
        return GoalPlan(0.0, months_left, 0.0, 0.0, today, "Reached")
    if days_left <= 0:
        per_m = per_w = remaining
    else:
        per_m = remaining / max(months_left, 1 / 30.44)
        per_w = remaining / (days_left / 7) if days_left >= 7 else remaining
    projected = None
    if monthly_pace and monthly_pace > 0:
        projected = today + timedelta(days=round(remaining / monthly_pace * 30.44))
    if days_left <= 0:
        status = "Past date"
    elif not monthly_pace or monthly_pace <= 0:
        status = "No plan yet"
    else:
        status = "On track" if projected <= target_date else "Behind"
    return GoalPlan(remaining, months_left, per_m, per_w, projected, status)


def account_contributions_per_month(tx: pd.DataFrame, stm: pd.DataFrame, account: str) -> float:
    """Money you've been putting INTO an account (transfers in, not interest or
    withdrawals), per month, averaged over the dates its statements cover."""
    t = tx[(tx.account == account) & tx.is_transfer.astype(bool) & (tx.amount_cents > 0)]
    if t.empty:
        return 0.0
    months = max(covered_days(stm, account), 1) / 30.44
    return float(t["amount_cents"].sum() / 100 / months)
