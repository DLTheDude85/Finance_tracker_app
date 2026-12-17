"""Capital One credit card statements.

Rows:  "Mar 3 Mar 4 COFFEE SHOP 123 ANYTOWN ST $4.50"
       "Mar 9 Mar 9 CAPITAL ONE AUTOPAY PYMT - $150.00"   (credit)
The first date is when you bought it, the second when it posted. We use the
purchase date. A "- $" amount is a payment or refund.

Card balances are stored as negative numbers (money owed), so a purchase is a
negative amount and a payment is a positive amount.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import pdfplumber

from ..models import StatementSummary, Transaction, money

INSTITUTION = "Capital One"
ROW = re.compile(r"^([A-Z][a-z]{2} \d{1,2}) ([A-Z][a-z]{2} \d{1,2}) (.+?) (- )?\$([\d,]+\.\d{2})$")


def detect(first_page_text: str) -> bool:
    t = first_page_text.lower().replace(" ", "")
    return "capitalone" in t


def _resolve(md: str, start: date, end: date) -> date:
    """'Nov 9' -> a full date inside the statement period. A purchase can be a
    few days before the period starts (it posted later), so allow a margin."""
    d = datetime.strptime(f"{md} {start.year}", "%b %d %Y").date()
    if d < start - timedelta(days=10):  # period crossed into the next year
        d = d.replace(year=end.year)
    return d


def parse(path: str) -> StatementSummary:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text(x_tolerance=1) or "" for p in pdf.pages)

    card = re.search(r"^(.+?Credit Card)\s*\|.*?ending in (\d{4})", text, re.M)
    account = card.group(1).strip() if card else "Capital One card"
    last4 = card.group(2) if card else "????"
    per = re.search(r"([A-Z][a-z]{2} \d{1,2}, \d{4}) - ([A-Z][a-z]{2} \d{1,2}, \d{4})", text)
    start = datetime.strptime(per.group(1), "%b %d, %Y").date()
    end = datetime.strptime(per.group(2), "%b %d, %Y").date()

    def amt(label):
        m = re.search(label + r"\s*[-+=]?\s*\$([\d,]+\.\d{2})", text)
        return money(m.group(1)) if m else money("0")

    summary = StatementSummary(
        institution=INSTITUTION, account=account, account_last4=last4,
        period_start=start, period_end=end, kind="credit", source_file=path,
        opening_balance=-amt(r"Previous Balance"),
        closing_balance=-amt(r"New Balance ="),
        expected_credits=amt(r"Payments") + amt(r"Other Credits"),
        expected_debits=amt(r"Transactions") + amt(r"Cash Advances")
        + amt(r"Fees Charged") + amt(r"Interest Charged"),
    )

    details = {}
    if (m := re.search(r"Credit Limit \$([\d,]+\.\d{2})", text)):
        details["credit_limit"] = str(money(m.group(1)))
    if (m := re.search(r"Payment Due Date: ([A-Z][a-z]{2} \d{1,2}, \d{4})", text)):
        details["due_date"] = datetime.strptime(m.group(1), "%b %d, %Y").date().isoformat()
    if (m := re.search(r"Minimum Payment Due\s*\n?\$[\d,]+\.\d{2} \$([\d,]+\.\d{2})", text)):
        details["min_payment"] = str(money(m.group(1)))
    if (m := re.search(r"^Purchases (\d+\.\d+)%", text, re.M)):
        details["apr"] = m.group(1)
    summary.details = details

    section = ""
    for ln in text.splitlines():
        ln = ln.strip()
        if "Payments, Credits and Adjustments" in ln:
            section = "Payments & credits"
        elif ln.endswith(": Transactions"):
            section = "Transactions"
        elif ln in ("Fees", "Interest Charged"):
            section = ln
        m = ROW.match(ln)
        if not m:
            continue
        tdate, _post, desc, is_credit, a = m.groups()
        value = money(a)
        summary.transactions.append(Transaction(
            date=_resolve(tdate, start, end), institution=INSTITUTION, account=account,
            account_last4=last4, description=desc, description_raw=desc,
            amount=value if is_credit else -value, section=section, source_file=path,
        ))
    return summary
