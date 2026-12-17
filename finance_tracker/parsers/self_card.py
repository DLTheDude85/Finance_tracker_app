"""Self Visa credit card statements (issued by Lead Bank).

Rows:  "03/04/2026 STREAMING SERVICE 800-555-0100 CA $9.99"
       "03/12/2026 Credit Card Payment $-50.00"   (credit)
Card balances are stored as negative numbers (money owed).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import pdfplumber

from ..models import StatementSummary, Transaction, money

INSTITUTION = "Self"
ROW = re.compile(r"^(\d{2}/\d{2}/\d{4}) (.+?) \$(-?[\d,]+\.\d{2})$")


def detect(first_page_text: str) -> bool:
    return "SELF VISA" in first_page_text or "self.inc" in first_page_text


def parse(path: str) -> StatementSummary:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text(x_tolerance=1) or "" for p in pdf.pages)

    last4 = re.search(r"CARD NUMBER \*(\d{4})", text)
    last4 = last4.group(1) if last4 else "????"
    closing = datetime.strptime(
        re.search(r"Statement closing date (\d{2}/\d{2}/\d{4})", text).group(1), "%m/%d/%Y").date()
    days = int(re.search(r"Days in billing cycle (\d+)", text).group(1))
    start = closing - timedelta(days=days - 1)

    def amt(label):
        m = re.search(label + r"\s*\$(-?[\d,]+\.\d{2})", text)
        return abs(money(m.group(1))) if m else money("0")

    summary = StatementSummary(
        institution=INSTITUTION, account="Self Visa Credit Card", account_last4=last4,
        period_start=start, period_end=closing, kind="credit", source_file=path,
        opening_balance=-amt(r"Previous balance"),
        closing_balance=-amt(r"New balance\n?"),
        expected_credits=amt(r"Payments") + amt(r"Credits & adjustments"),
        expected_debits=amt(r"Purchases") + amt(r"Fees charged") + amt(r"Interest charged"),
    )

    details = {}
    if (m := re.search(r"Credit limit \$([\d,]+\.\d{2})", text)):
        details["credit_limit"] = str(money(m.group(1)))
    if (m := re.search(r"Payment due date\s*\n?(\d{2}/\d{2}/\d{4})", text)):
        details["due_date"] = datetime.strptime(m.group(1), "%m/%d/%Y").date().isoformat()
    if (m := re.search(r"Minimum payment due\s*\n?\$([\d,]+\.\d{2})", text)):
        details["min_payment"] = str(money(m.group(1)))
    if (m := re.search(r"^Purchases (\d+\.\d+)", text, re.M)):
        details["apr"] = m.group(1)
    summary.details = details

    section = ""
    for ln in text.splitlines():
        ln = ln.strip()
        if ln in ("Payments, credits and adjustments", "Transactions", "Fees", "Interest charged"):
            section = ln
        m = ROW.match(ln)
        if not m:
            continue
        d, desc, a = m.groups()
        value = money(a)  # statement: purchases positive, payments negative
        summary.transactions.append(Transaction(
            date=datetime.strptime(d, "%m/%d/%Y").date(), institution=INSTITUTION,
            account=summary.account, account_last4=last4, description=desc,
            description_raw=desc, amount=-value, section=section, source_file=path,
        ))
    return summary
