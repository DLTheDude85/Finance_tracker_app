"""M1 High-Yield Savings statements.

Activity rows look like:  2026-03-03 Transfer to linked bank -$100.00
"""
from __future__ import annotations

import re
from datetime import date

import pdfplumber

from ..models import StatementSummary, Transaction, money

INSTITUTION = "M1"
ROW = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\s+(.+?)\s+(-?\$[\d,]+\.\d{2})$")


def detect(first_page_text: str) -> bool:
    return "M1 High-Yield Savings" in first_page_text or "M1 Spend" in first_page_text


def _clean(desc: str) -> str:
    return re.sub(r",\s*available \d{4}-\d{2}-\d{2}$", "", desc).strip()


def parse(path: str) -> StatementSummary:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)

    acct = re.search(r"Account Number:\s*(\d+)", text)
    last4 = acct.group(1)[-4:] if acct else "????"
    title = re.search(r"^(M1 .*?) Statement$", text, re.M)
    account = title.group(1).replace(" Account", "") if title else "M1 account"

    p = re.search(r"Statement Period:\s*(\d{4})/(\d{2})/(\d{2})\s*-\s*(\d{4})/(\d{2})/(\d{2})", text)
    y1, m1, d1, y2, m2, d2 = map(int, p.groups())

    def amt(label):
        m = re.search(label + r"[^$\n]*?(-?\$[\d,]+\.\d{2})", text)
        return money(m.group(1)) if m else None

    credits = (amt(r"Deposits and Other Credits") or 0) + (amt(r"Interest Paid") or 0)
    debits = abs(amt(r"Withdrawals and Other Debits") or 0) + abs(amt(r"Total Fees") or 0)

    summary = StatementSummary(
        institution=INSTITUTION, account=account, account_last4=last4,
        period_start=date(y1, m1, d1), period_end=date(y2, m2, d2),
        opening_balance=amt(r"Beginning Balance as of [\d/]+"),
        closing_balance=amt(r"Ending Balance as of [\d/]+"),
        expected_credits=credits, expected_debits=debits, source_file=path,
    )

    for ln in text.splitlines():
        m = ROW.match(ln.strip())
        if not m:
            continue
        y, mo, dy, desc, a = m.groups()
        summary.transactions.append(Transaction(
            date=date(int(y), int(mo), int(dy)), institution=INSTITUTION,
            account=account, account_last4=last4,
            description=_clean(desc), description_raw=desc, amount=money(a),
            section="Activity", source_file=path,
        ))
    return summary
