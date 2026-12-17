"""Betterment monthly statements (Cash Reserve goals + investing accounts).

One PDF holds several accounts. Each starts with a line like
    "Cash Reserve Account #000000000000000"
    "My Goal - Roth IRA Account #0000000000000"

- Cash Reserve: each goal (e.g. "Vacation", "Emergency fund") has its own
  Date/Description/Amount table. Each goal becomes its own account so you can
  see them separately; Beginning/Ending Balance rows give the goal balances.
- Investing: we keep cash moving in or out (contributions, fees, dividends,
  withdrawals). "Purchase"/"Sale" rows are trades INSIDE the account and
  would double-count, so they're skipped. Market gains are not transactions;
  they show up in the closing balance.
- "Cash Activity Detail" onward is Betterment's internal bank sweep, which
  repeats the same money, so parsing stops there.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

import pdfplumber

from ..models import StatementSummary, Transaction, money

INSTITUTION = "Betterment"
ACCOUNT_HDR = re.compile(r"^(.+?) Account #(\d+)$")
DATE = r"([A-Z][a-z]{2} \d{1,2} \d{4})"
ROW = re.compile(rf"^{DATE}\s+(.+?)\s+(-?\$[\d,]+\.\d{{2}})(?:\s.*)?$")
INTERNAL = {"Purchase", "Sale"}  # trades inside the account


def detect(first_page_text: str) -> bool:
    return "Betterment" in first_page_text and "Monthly Statement" in first_page_text


def _d(s: str):
    return datetime.strptime(s, "%b %d %Y").date()


def parse(path: str) -> list[StatementSummary]:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    text = text.split("Cash Activity Detail\nYour uninvested")[0]
    lines = [l.strip() for l in text.splitlines()]

    # split into account blocks
    blocks: list[tuple[str, str, list[str]]] = []
    for ln in lines:
        m = ACCOUNT_HDR.match(ln)
        if m:
            blocks.append((m.group(1), m.group(2)[-4:], []))
        elif blocks:
            blocks[-1][2].append(ln)

    def overview(block_text, label):
        m = re.search(label + r"[^$\n]*?(-?\$[\d,]+\.\d{2})", block_text)
        return money(m.group(1)) if m else None

    summaries: list[StatementSummary] = []
    names = [b[0] for b in blocks]
    for name, last4, body in blocks:
        bt = "\n".join(body)
        # A parent account whose goal is listed separately ("X - Roth IRA")
        # repeats the goal's numbers; skip it to avoid double counting.
        if any(other != name and other.endswith(" - " + name) for other in names):
            continue
        start = re.search(r"Starting balance \((\w{3} \d{1,2} \d{4})\)", bt)
        end = re.search(r"Ending balance \((\w{3} \d{1,2} \d{4})\)", bt)
        is_cash = name == "Cash Reserve"

        if is_cash:
            # one summary per goal
            goal, cur = None, None
            for i, ln in enumerate(body):
                if i + 1 < len(body) and body[i + 1] == "Date Description Amount":
                    goal = ln
                    cur = StatementSummary(
                        institution=INSTITUTION, account=f"Cash Reserve - {goal}",
                        account_last4=last4, period_start=_d(start.group(1)),
                        period_end=_d(end.group(1)), source_file=path,
                        expected_credits=Decimal(0), expected_debits=Decimal(0),
                    )
                    summaries.append(cur)
                    continue
                m = ROW.match(ln)
                if not (m and cur):
                    continue
                d, desc, a = m.groups()
                if desc == "Beginning Balance":
                    cur.opening_balance = money(a)
                elif desc == "Ending Balance":
                    cur.closing_balance = money(a)
                else:
                    amt = money(a)
                    cur.transactions.append(Transaction(
                        date=_d(d), institution=INSTITUTION, account=cur.account,
                        account_last4=last4, description=desc, description_raw=desc,
                        amount=amt, section=goal, source_file=path))
            # Goal tables have no per-goal totals, so each goal is verified by
            # opening + transactions == closing (see reconcile).
            for s in summaries:
                if s.account.startswith("Cash Reserve - "):
                    s.expected_credits = s.expected_debits = None
        else:
            s = StatementSummary(
                institution=INSTITUTION, account=name, account_last4=last4,
                period_start=_d(start.group(1)), period_end=_d(end.group(1)),
                opening_balance=overview(bt, r"Starting balance"),
                closing_balance=overview(bt, r"Ending balance"),
                kind="investment", source_file=path,
            )
            deposits = overview(bt, r"Deposits") or Decimal(0)
            withdrawals = abs(overview(bt, r"Withdrawals1?") or 0)
            fees = abs(overview(bt, r"Fees(?! Accrued)") or 0)
            s.expected_credits, s.expected_debits = deposits, withdrawals + fees
            in_activity = False
            for ln in body:
                if ln.startswith("MONTHLY ACTIVITY DETAIL"):
                    in_activity = True
                    continue
                if not in_activity:
                    continue
                m = ROW.match(ln)
                if not m:
                    continue
                d, desc, a = m.groups()
                if desc in INTERNAL:
                    continue
                s.transactions.append(Transaction(
                    date=_d(d), institution=INSTITUTION, account=name,
                    account_last4=last4, description=desc, description_raw=desc,
                    amount=money(a), section="Monthly Activity", source_file=path))
            summaries.append(s)
    return summaries
