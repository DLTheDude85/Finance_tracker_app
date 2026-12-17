"""Demo data: a made-up person's finances, for screenshots and the public demo.

    python -m finance_tracker.demo data/demo.db

Everything here is fictional: the people, banks, account numbers and amounts.
The data covers the 23 full months before today, so the demo always looks
current. Balances are generated so every statement adds up exactly
(opening + transactions = closing), the same check real imports must pass.
"""
from __future__ import annotations

import hashlib
import json
import random
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from . import store
from .models import DETAILS_VERSION

MONTHS = 23


@dataclass
class Acct:
    institution: str
    name: str
    last4: str
    kind: str              # cash / investment / credit
    balance: float = 0.0   # cash: money in it. credit: amount owed (positive). investment: holdings value
    loan: float = 0.0      # margin loan (investment only)
    txns: list = field(default_factory=list)


def _month_range(today: date):
    first_this = today.replace(day=1)
    months = []
    m = first_this
    for _ in range(MONTHS):
        m = (m - timedelta(days=1)).replace(day=1)
        months.append(m)
    return sorted(months)


def _end(m: date) -> date:
    nxt = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


def _c(x: float) -> int:
    return int(round(x * 100))


def generate(today: date | None = None, seed: int = 7):
    """Return (statements, transactions, budgets, goals) as plain rows."""
    rnd = random.Random(seed)
    today = today or date.today()
    months = _month_range(today)

    chk = Acct("Lakeshore Bank", "Everyday Checking", "4821", "cash", 2150.00)
    sav = Acct("Lakeshore Bank", "Rainy Day Savings", "4839", "cash", 1800.00)
    hys = Acct("Northstar", "High-Yield Savings", "1177", "cash", 6400.00)
    vac = Acct("Northstar", "Vacation Fund", "1185", "cash", 650.00)
    brk = Acct("Harbor Invest", "Brokerage", "6024", "investment", 7400.00, loan=3200.00)
    ira = Acct("Harbor Invest", "Roth IRA", "6031", "investment", 4100.00)
    card = Acct("Juniper Card", "Rewards Visa", "9012", "credit", 0.0)
    card2 = Acct("Starter Card", "Credit Builder Card", "3345", "credit", 0.0)
    accounts = [chk, sav, hys, vac, brk, ira, card, card2]
    limits = {card.last4: 6000.00, card2.last4: 1500.00}

    def add(a: Acct, d: date, desc: str, amt: float):
        amt = round(amt, 2)
        a.txns.append((d, desc, amt))
        if a.kind == "credit":
            a.balance -= amt          # purchase (negative) raises what's owed
        elif a.kind == "cash":
            a.balance += amt

    def move(src: Acct, dst: Acct, d: date, out_desc: str, in_desc: str, amt: float):
        add(src, d, out_desc, -amt)
        add(dst, d, in_desc, amt)

    statements, prev_card_close = [], {card.last4: 0.0, card2.last4: 0.0}
    payday = months[0] + timedelta(days=(4 - months[0].weekday()) % 7)  # first Friday

    for i, m in enumerate(months):
        end = _end(m)
        yr26 = m.year >= months[-1].year  # "this year" gets a raise and a bit more spending
        opening = {a.last4: (a.balance, a.loan) for a in accounts}
        bought = 0.0

        # ── income ──────────────────────────────────────────────────────────
        while payday <= end:
            if payday >= m:
                add(chk, payday, "ACME LOGISTICS PAYROLL", 1655.40 if yr26 else 1580.25)
            payday += timedelta(days=14)
        if m.month == 4:
            add(chk, m.replace(day=12), "IRS TREAS 310 TAX REF", 612.00 if yr26 else 488.00)
        if rnd.random() < 0.25:
            add(chk, m.replace(day=rnd.randint(5, 25)), "Zelle Transaction Money Received from FRIEND",
                rnd.choice([20, 35, 50]))

        # ── bills (checking) ────────────────────────────────────────────────
        add(chk, m.replace(day=1), "MAPLE COURT APARTMENTS RENT", -(1195.00 if yr26 else 1150.00))
        winter = m.month in (12, 1, 2)
        summer = m.month in (6, 7, 8)
        add(chk, m.replace(day=6), "CITY ENERGY CO BILL PAY", -round(58 + (62 if winter else 38 if summer else 12) + rnd.uniform(-8, 8), 2))
        add(chk, m.replace(day=9), "XFINITY INTERNET", -79.99)
        add(chk, m.replace(day=14), "T-MOBILE AUTOPAY", -65.00)
        add(chk, m.replace(day=17), "GEICO AUTO INS", -(134.20 if yr26 else 128.40))
        add(chk, m.replace(day=3), "PLANET FITNESS CLUB FEES", -24.99)

        # ── everyday spending (checking debit card) ─────────────────────────
        for week in range(4):
            day = min(2 + week * 7 + rnd.randint(0, 3), end.day)
            add(chk, m.replace(day=day), "KROGER #123", -round(rnd.uniform(48, 112), 2))
            add(chk, m.replace(day=min(day + 2, end.day)), "SHELL OIL 5512", -round(rnd.uniform(31, 52), 2))
        if rnd.random() < 0.5:
            add(chk, m.replace(day=rnd.randint(4, 26)), "CVS/PHARMACY #0412", -round(rnd.uniform(9, 38), 2))

        # ── credit card spending ────────────────────────────────────────────
        dine = ["CHIPOTLE 1234", "PANERA BREAD #88", "HARBORSIDE GRILL", "STARBUCKS STORE 0921", "PIZZA PALACE"]
        for _ in range(rnd.randint(9, 12) + (3 if yr26 else 0)):
            add(card, m.replace(day=rnd.randint(1, end.day)), rnd.choice(dine), -round(rnd.uniform(9, 46), 2))
        for _ in range(rnd.randint(2, 5)):
            add(card, m.replace(day=rnd.randint(1, end.day)),
                rnd.choice(["AMAZON MKTPL*R2D2", "TARGET 00012", "BEST BUY 0441"]), -round(rnd.uniform(14, 95), 2))
        if rnd.random() < 0.4:
            add(card, m.replace(day=rnd.randint(1, end.day)), "TRADER JOE'S #551", -round(rnd.uniform(25, 70), 2))
        if rnd.random() < 0.35:
            add(card, m.replace(day=rnd.randint(1, end.day)), "AMC THEATRES 312", -round(rnd.uniform(14, 32), 2))
        netflix_up = yr26 and m.month >= 3
        add(card, m.replace(day=11), "NETFLIX.COM", -(17.99 if netflix_up else 15.49))
        add(card, m.replace(day=19), "SPOTIFY USA", -11.99)
        if i >= MONTHS - 2:  # a new subscription in the last two months
            add(card, m.replace(day=22), "DISNEY PLUS", -13.99)
        if m.month == 7:  # summer trip
            add(card, m.replace(day=8), "DELTA AIR LINES", -(612.40 if yr26 else 488.60))
            add(card, m.replace(day=15), "MARRIOTT HOTEL", -(744.00 if yr26 else 520.00))
        add(card2, m.replace(day=5), "YOUTUBE PREMIUM", -13.99)
        if rnd.random() < 0.3:
            add(card2, m.replace(day=rnd.randint(6, 26)), "AUTOZONE 4410", -round(rnd.uniform(12, 64), 2))

        # pay last month's card statements in full
        for c, day in ((card, 21), (card2, 18)):
            owed = prev_card_close[c.last4]
            if owed > 0:
                d = m.replace(day=day)
                add(chk, d, f"{c.institution.upper()} PMT", -owed)
                add(c, d, "AUTOPAY PAYMENT - THANK YOU", owed)

        # ── saving & investing ──────────────────────────────────────────────
        for week in range(4):
            d = m.replace(day=min(5 + week * 7, end.day))
            move(chk, sav, d, "ONLINE TRANSFER TO SAVINGS", "ONLINE TRANSFER FROM CHECKING", 25.00)
            move(chk, vac, d, "ONLINE TRANSFER TO VACATION FUND", "ONLINE TRANSFER FROM CHECKING", 30.00)
        move(chk, hys, m.replace(day=16), "ONLINE TRANSFER TO NORTHSTAR HYSA", "ONLINE TRANSFER FROM CHECKING", 100.00)
        move(chk, brk, m.replace(day=16), "HARBOR BROKERAGE INVEST", "ACH deposit", 75.00)
        move(chk, brk, m.replace(day=16), "HARBOR MARGIN LOAN PMT", "ACH deposit", 125.00)
        move(chk, ira, m.replace(day=16), "HARBOR IRA CONTRIB", "ACH deposit", 150.00)
        if m.month == 6:  # money for the summer trip
            move(vac, chk, m.replace(day=24), "ONLINE TRANSFER TO CHECKING", "ONLINE TRANSFER FROM VACATION FUND",
                 1200.00 if yr26 else 900.00)

        # interest on savings
        for a, apy in ((sav, 0.005), (hys, 0.040), (vac, 0.035)):
            add(a, end, "INTEREST PAID", round(a.balance * apy / 12, 2))

        # brokerage: cash in pays down the loan; purchases are funded from it
        deposits = 75.00 + 125.00
        divs = round(brk.balance * 0.0025, 2) if m.month in (3, 6, 9, 12) else round(brk.balance * 0.0006, 2)
        add(brk, end - timedelta(days=2), "Dividend VTI", divs)
        interest = round(brk.loan * 0.0725 / 12, 2)
        add(brk, m.replace(day=4), "Margin Interest @ 7.25%", -interest)
        bought = 75.00 + (350.00 if (yr26 and m.month == 3) else 0.0)   # one bigger buy on margin
        start_hold, start_loan = brk.balance, brk.loan
        brk.loan = round(brk.loan - deposits - divs + bought + interest, 2)
        brk.balance = round(brk.balance * (1 + rnd.gauss(0.007, 0.03)) + bought, 2)

        ira.balance = round(ira.balance * (1 + rnd.gauss(0.007, 0.03)) + 150.00, 2)
        if m.month in (3, 6, 9, 12):
            add(ira, end - timedelta(days=2), "Dividend SCHD", round(ira.balance * 0.008, 2))

        # ── statements ──────────────────────────────────────────────────────
        for a in accounts:
            ob, ol = opening[a.last4]
            det = {"v": DETAILS_VERSION}
            if a.kind == "credit":
                o_c, c_c = -ob, -a.balance
                prev_card_close[a.last4] = round(a.balance, 2)
                det.update(credit_limit=f"{limits[a.last4]:.2f}", apr="24.99",
                           due_date=(end + timedelta(days=21)).isoformat(),
                           min_payment=f"{max(25.0, round(a.balance * 0.02, 2)) if a.balance > 0 else 0:.2f}")
            elif a is brk:
                o_c, c_c = ob - ol, a.balance - a.loan
                det.update(holdings=f"{a.balance:.2f}", margin_loan=f"{a.loan:.2f}",
                           margin_loan_start=f"{ol:.2f}", margin_rate="7.25",
                           securities_purchased=f"{bought:.2f}", securities_sold="0.00")
            else:
                o_c, c_c = ob, a.balance
            statements.append(dict(
                institution=a.institution, account=a.name, account_last4=a.last4,
                period_start=m.isoformat(), period_end=end.isoformat(), kind=a.kind,
                opening_cents=_c(o_c), closing_cents=_c(c_c), details_json=json.dumps(det),
                source_file="demo"))

    txns = []
    for a in accounts:
        seen = {}
        for d, desc, amt in sorted(a.txns):
            key = f"{a.last4}|{d}|{desc}|{amt}"
            seen[key] = seen.get(key, 0) + 1
            tid = hashlib.sha1(f"{key}|{seen[key]}".encode()).hexdigest()[:12]
            txns.append(dict(txn_id=tid, date=d.isoformat(), institution=a.institution, account=a.name,
                             account_last4=a.last4, description=desc, amount_cents=_c(amt),
                             category="Uncategorized", is_transfer=0, other_side="", transfer_match="",
                             section="", description_raw=desc, source_file="demo"))

    budgets = {"Dining": 300, "Groceries": 420, "Gas": 190, "Shopping": 160, "Subscriptions": 45,
               "Entertainment": 30, "Utilities & internet": 260}
    nxt = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    goals = [
        dict(name="Summer trip to Portugal", target_cents=400000,
             target_date=date(today.year + 1, 6, 30).isoformat(), account="Vacation Fund",
             saved_cents=None, monthly_cents=None),
        dict(name="Emergency fund (6 months)", target_cents=1500000,
             target_date=date(today.year + 2, 12, 31).isoformat(), account="High-Yield Savings",
             saved_cents=None, monthly_cents=None),
        dict(name="New car down payment", target_cents=500000,
             target_date=(nxt + timedelta(days=540)).isoformat(), account=None,
             saved_cents=120000, monthly_cents=25000),
    ]
    return statements, txns, budgets, goals


def build(path: str | Path, today: date | None = None) -> Path:
    """Create a fresh demo database at `path`."""
    from .pipeline import reclassify  # local import: pipeline imports this module's siblings

    path = Path(path)
    if path.exists():
        path.unlink()
    statements, txns, budgets, goals = generate(today)
    con = store.connect(path)
    cols = list(statements[0])
    con.executemany(f"INSERT INTO statements ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [tuple(s[c] for c in cols) for s in statements])
    cols = list(txns[0])
    con.executemany(f"INSERT INTO transactions ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [tuple(t[c] for c in cols) for t in txns])
    store.set_budgets(con, budgets)
    for g in goals:
        store.save_goal(con, g)
    store.set_setting(con, "theme", "dark")
    con.commit()
    reclassify(con)
    con.close()
    return path


if __name__ == "__main__":
    out = build(sys.argv[1] if len(sys.argv) > 1 else "data/demo.db")
    print(f"Demo database written to {out}")
