"""Checks for the dashboard math. Run:  python -m pytest tests"""
from datetime import date, timedelta

import pandas as pd

from finance_tracker import analysis as A


def tx_frame(rows):
    df = pd.DataFrame(rows, columns=["date", "account", "institution", "description",
                                     "amount_cents", "category", "is_transfer"])
    df["txn_id"] = [f"t{i}" for i in range(len(df))]
    df["transfer_match"] = ""
    df["other_side"] = ""
    return df


def test_payoff_plan_matches_hand_math():
    # $1,200 at 12% APR, $110/month: classic amortization ~ 12 months
    p = A.payoff_plan(1200, 12, 110, date(2026, 1, 31))
    assert p.months == 12
    assert 60 < p.total_interest < 80
    # payment that doesn't cover interest never pays off
    assert A.payoff_plan(1000, 12, 5, date(2026, 1, 31)).months is None


def test_compare_same_dates_last_year():
    rows = [
        (date(2025, 3, 5), "Chk", "Bank", "KROGER", -10000, "Groceries", False),
        (date(2025, 3, 6), "Chk", "Bank", "PAYROLL", 200000, "Income: Paycheck", False),
        (date(2025, 9, 1), "Chk", "Bank", "KROGER", -99900, "Groceries", False),  # outside YTD window
        (date(2026, 3, 5), "Chk", "Bank", "KROGER", -15000, "Groceries", False),
        (date(2026, 3, 7), "Chk", "Bank", "PIZZA", -2000, "Dining", False),
        (date(2026, 3, 8), "Chk", "Sav", "TFR", -50000, "Transfer: between own accounts", True),
    ]
    tx = tx_frame(rows)
    b = A.period_totals(tx, date(2026, 1, 1), date(2026, 3, 31))
    a_start, a_end = A.same_period_last_year(date(2026, 1, 1), date(2026, 3, 31))
    a = A.period_totals(tx, a_start, a_end)
    assert (a["spending"], a["money_in"]) == (100.0, 2000.0)
    assert (b["spending"], b["money_in"]) == (170.0, 0.0)   # transfer excluded
    cmp = A.compare_categories(a, b).set_index("category")
    assert cmp.loc["Groceries", "change"] == 50.0
    assert round(cmp.loc["Groceries", "pct"], 2) == 0.5
    assert cmp.loc["Dining", "a"] == 0.0 and pd.isna(cmp.loc["Dining", "pct"])


def test_leap_day_shift():
    assert A.same_period_last_year(date(2028, 1, 1), date(2028, 2, 29)) == (date(2027, 1, 1), date(2027, 2, 28))


def test_recurring_weekly_and_price_change():
    start = date(2026, 1, 1)
    rows = [(start + timedelta(days=30 * i), "Card", "Card", f"NETFLIX.COM {i}23456",
             -1549 if i < 3 else -1799, "Subscriptions", False) for i in range(4)]
    rows += [(start + timedelta(days=7 * i), "Chk", "Bank", "GROCERY MART #12", -(3000 + 700 * i),
              "Groceries", False) for i in range(6)]  # varies in amount -> not recurring
    rec = A.find_recurring(tx_frame(rows))
    assert list(rec["name"]) == ["Netflix.Com"]
    assert rec.iloc[0]["frequency"] == "Monthly"
    assert "Changed from $15.49 to $17.99" in rec.iloc[0]["note"]


def test_net_worth_history_marks_incomplete_points():
    stm = pd.DataFrame([
        ("A", "Chk", "1111", "2026-01-01", "2026-01-31", "cash", 10000, 20000, "{}"),
        ("B", "Card", "2222", "2026-01-15", "2026-02-14", "credit", -5000, -7000, "{}"),
    ], columns=["institution", "account", "account_last4", "period_start", "period_end",
                "kind", "opening_cents", "closing_cents", "details_json"])
    h = A.net_worth_history(stm).set_index("date")
    assert h.loc[date(2026, 1, 31), "net_worth"] == 150.0        # 200 - 50
    assert h.loc[date(2026, 2, 14), "net_worth"] == 130.0        # 200 - 70
    assert h.loc[date(2026, 2, 14), "complete"]


def test_empty_period_is_zero():
    tx = tx_frame([(date(2026, 3, 5), "Chk", "Bank", "KROGER", -1000, "Groceries", False)])
    a = A.period_totals(tx, date(2025, 1, 1), date(2025, 12, 31))
    assert (a["money_in"], a["spending"], a["count"]) == (0.0, 0.0, 0)
    assert A.monthly_totals_by_year(tx, [2024]).empty


def test_goal_plan():
    today = date(2026, 12, 16)
    # $3,000 vacation by mid-June: $2,000 to go over ~6 months -> ~$333/month
    p = A.goal_plan(3000, 1000, date(2027, 6, 16), today, monthly_pace=400)
    assert p.status == "On track" and 330 < p.per_month_needed < 340
    assert p.projected_date < date(2027, 6, 16)
    assert A.goal_plan(3000, 1000, date(2027, 6, 16), today, 100).status == "Behind"
    assert A.goal_plan(3000, 3200, date(2027, 6, 16), today, 0).status == "Reached"
    assert A.goal_plan(3000, 1000, date(2027, 6, 16), today, None).status == "No plan yet"
    assert A.goal_plan(3000, 1000, date(2026, 12, 1), today, 100).status == "Past date"


def test_card_payments_grouped_and_variable_bills_not_flagged():
    start = date(2026, 1, 21)
    rows = [(start + timedelta(days=30 * i), "Chk", "Bank", "JUNIPER CARD PMT", -(50000 + 3711 * i),
             "Credit card payment", True) for i in range(5)]
    rows += [(start + timedelta(days=30 * i), "Chk", "Bank", "CITY ENERGY CO", -(7000 + (i % 3) * 900),
              "Utilities & internet", False) for i in range(5)]
    tx = tx_frame(rows)
    moves = A.find_recurring(tx, transfers=True)
    assert len(moves) == 1 and moves.iloc[0]["frequency"] == "Monthly"
    bills = A.find_recurring(tx)
    assert len(bills) == 1 and "Changed" not in bills.iloc[0]["note"]
