"""M1 brokerage (investment) statements.

Only "Funds paid and received" rows are kept: deposits, withdrawals,
dividends, margin interest and so on. "Trades" (buying and selling shares)
happen inside the account and would double-count, so they're skipped.
Rows:  "03/09/2026 03/07/2026 Cash movement ACH withdrawal -- ... $(100.00)"
The balance is the total account value (holdings minus any margin loan).
"""
from __future__ import annotations

import re
from datetime import datetime

import pdfplumber

from ..models import StatementSummary, Transaction, money

INSTITUTION = "M1"
ROW = re.compile(r"^(\d{2}/\d{2}/\d{4}) (\d{2}/\d{2}/\d{4}) (.+?) (\$\(?[\d,]+\.\d{2}\)?)$")
TYPES = ("Cash movement", "Dividend", "Subst payment", "FPL Revenue", "Interest", "Other")
M = r"(\$\(?[\d,]+\.\d{2}\)?)"


def detect(first_page_text: str) -> bool:
    return "M1" in first_page_text and "Brokerage Account" in first_page_text


def _clean(kind: str, rest: str) -> str:
    rest = re.sub(r"(\s--)+", "", rest).strip()
    div = re.match(r"DIV:([A-Z.]+)\(", rest)
    if kind == "Dividend" and div:
        return f"Dividend {div.group(1)}"
    if kind == "Subst payment" and div:
        return f"Substitute dividend {div.group(1)}"
    if kind == "Cash movement":
        return rest  # "ACH deposit" / "ACH withdrawal"
    # drop a trailing ticker symbol column if present
    return rest


def parse(path: str) -> StatementSummary:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text(x_tolerance=1) or "" for p in pdf.pages)

    last4 = re.search(r"Account number:\s*X+(\d{4})", text).group(1)
    acct = re.search(r"Account:\s*(M1 .*?)(?: Account)?$", text, re.M)
    account = acct.group(1).strip() if acct else "M1 Brokerage"
    per = re.search(r"Statement period:\s*(\d{2}/\d{2}/\d{4}) to (\d{2}/\d{2}/\d{4})", text)
    start, end = (datetime.strptime(x, "%m/%d/%Y").date() for x in per.groups())

    def first(label):
        m = re.search(label + r"\s*" + M, text)
        return abs(money(m.group(1))) if m else money("0")

    tot = re.search(r"Total portfolio " + M + " " + M, text)
    others = [abs(money(x)) for x in re.findall(r"\bOther " + M, text)]
    others += [money("0")] * (2 - len(others))  # [received, paid]

    summary = StatementSummary(
        institution=INSTITUTION, account=account, account_last4=last4,
        period_start=start, period_end=end, kind="investment", source_file=path,
        opening_balance=money(tot.group(1)) if tot else None,
        closing_balance=money(tot.group(2)) if tot else None,
        expected_credits=first("Fully paid lending proceeds") + first("Paid dividends")
        + first("Deposits") + first("Substitute payments") + others[0],
        expected_debits=first("Margin interest") + first("Withdrawals") + others[1],
    )

    # Split the account value into what you own and what you've borrowed.
    eq = re.search(r"Equities " + M + " " + M, text)
    cash = re.search(r"^Cash " + M + " " + M, text, re.M)
    if eq and cash:
        cash_start, cash_end = money(cash.group(1)), money(cash.group(2))
        summary.details = {
            "holdings": str(money(eq.group(2)) + max(cash_end, 0)),
            "margin_loan": str(-min(cash_end, 0)),
            "margin_loan_start": str(-min(cash_start, 0)),
            "securities_purchased": str(first("Securities purchased")),
            "securities_sold": str(first("Securities sold")),
        }
        if (rate := re.search(r"Margin Interest @ (\d+\.\d+)%", text)):
            summary.details["margin_rate"] = rate.group(1)

    in_funds = False
    for ln in text.splitlines():
        ln = ln.strip()
        if ln == "Funds paid and received":
            in_funds = True
            continue
        if ln in ("Trades", "Lending activity", "Total portfolio"):
            in_funds = False
        if not in_funds:
            continue
        m = ROW.match(ln)
        if not m:
            continue
        rec, _act, body, a = m.groups()
        kind = next((t for t in TYPES if body.startswith(t)), "")
        rest = body[len(kind):].strip()
        desc = _clean(kind, rest)
        summary.transactions.append(Transaction(
            date=datetime.strptime(rec, "%m/%d/%Y").date(), institution=INSTITUTION,
            account=account, account_last4=last4, description=desc,
            description_raw=body, amount=money(a), section=kind or "Funds",
            source_file=path,
        ))
    return summary
