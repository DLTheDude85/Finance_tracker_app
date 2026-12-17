"""Huntington National Bank statements (checking and savings).

Layout notes:
- Text needs x_tolerance=1 or the words run together ("PURCHASECOFFEESHOP#12").
- Dates are MM/DD with no year; the year comes from the statement period.
- Long descriptions wrap: the amount lands at the end of the NEXT line.
- Sections: Deposit/Credit (+), Check Activity (-), Debit Card/POS (-),
  Other Withdrawal/Debit (-). "Balance Activity" is a daily-balance table, not
  transactions, so it is skipped.
"""
from __future__ import annotations

import re
from datetime import date

import pdfplumber

from ..models import StatementSummary, Transaction, money

INSTITUTION = "Huntington"

AMOUNT_AT_END = re.compile(r"\s(-?[\d,]+\.\d{2})$")
DATE_START = re.compile(r"^(\d{2})/(\d{2})\s+(.*)$")
CHECK_ROW = re.compile(r"(\d{3,})\*?\s+([\d,]+\.\d{2})\s+(\d{2})/(\d{2})")
PERIOD = re.compile(r"(\d{2})/(\d{2})/(\d{2})\s*to\s*(\d{2})/(\d{2})/(\d{2})")
ACCOUNT_HDR = re.compile(r"^(.*?)\s*Account\s*Account:\s*-+(\d{4})\s*$")

# section header text -> sign
SECTIONS = {
    "Deposit / Credit Activity": 1,
    "Check Activity": -1,
    "Debit Card / POS Activity": -1,
    "Other Withdrawal / Debit Activity": -1,
}
# lines that end any section
SECTION_END = ("Balance Activity", "In the Event of Errors", "Online Statement",
               "The Huntington National Bank is Member", "Bancshares", "pending.")


def detect(first_page_text: str) -> bool:
    t = first_page_text.replace(" ", "").upper()
    return "HUNTINGTONNATIONALBANK" in t


def _clean(desc: str) -> str:
    """Make Huntington's descriptions readable."""
    d = re.sub(r"X{6,}\d{4}", "", desc)           # masked card / account numbers
    d = re.sub(r"\s+", " ", d).strip()
    if d.startswith("PURCHASE "):
        d = d[len("PURCHASE "):]
        # Huntington repeats the merchant name: "COFFEE SHOP #12 COFFEE SHOP #12 ANYTOWN OH"
        toks = d.split()
        for k in range(len(toks) // 2, 0, -1):
            if toks[:k] == toks[k:2 * k]:
                d = " ".join(toks[k:])
                break
    return d


def _resolve_year(month: int, day: int, start: date, end: date) -> date:
    d = date(start.year, month, day)
    if d < start:  # period crossed into a new year
        d = date(end.year, month, day)
    return d


def parse(path: str) -> StatementSummary:
    with pdfplumber.open(path) as pdf:
        pages = [p.extract_text(x_tolerance=1) or "" for p in pdf.pages]
    text = "\n".join(pages)
    lines = text.splitlines()

    # --- header info -------------------------------------------------------
    account, last4 = "Huntington account", "????"
    for ln in lines:
        m = ACCOUNT_HDR.match(ln.strip())
        if m:
            account, last4 = m.group(1).strip(), m.group(2)
            break
    m = PERIOD.search(text)
    if not m:
        raise ValueError(f"{path}: couldn't find statement period")
    mm1, dd1, yy1, mm2, dd2, yy2 = map(int, m.groups())
    start, end = date(2000 + yy1, mm1, dd1), date(2000 + yy2, mm2, dd2)

    def find_amount(label: str):
        mm = re.search(label + r"\s*\$?(-?[\d,]+\.\d{2})", text)
        return money(mm.group(1)) if mm else None

    summary = StatementSummary(
        institution=INSTITUTION, account=account, account_last4=last4,
        period_start=start, period_end=end,
        opening_balance=find_amount(r"Beginning Balance"),
        closing_balance=find_amount(r"Ending Balance"),
        expected_credits=find_amount(r"Credits\s*\(\+\)"),
        source_file=path,
    )
    debits = find_amount(r"Debits\s*\(-\)") or 0
    fees = find_amount(r"Total Fees\s*\(-\)") or 0
    summary.expected_debits = debits + fees

    # --- transactions ------------------------------------------------------
    section, sign = None, 0
    pending = None  # (date, description-so-far) waiting for its amount

    def emit(d, desc, amt):
        summary.transactions.append(Transaction(
            date=d, institution=INSTITUTION, account=account, account_last4=last4,
            description=_clean(desc), description_raw=desc,
            amount=sign * money(amt), section=section, source_file=path,
        ))

    for raw in lines:
        ln = raw.strip()
        hdr = next((s for s in SECTIONS if ln.startswith(s)), None)
        if hdr:
            section, sign, pending = hdr, SECTIONS[hdr], None
            continue
        if any(ln.startswith(s) or s in ln for s in SECTION_END):
            section, pending = None, None
            continue
        if section is None or not ln or ln.startswith(("Date ", "Check #", "(*)")):
            continue

        if section == "Check Activity":
            for num, amt, mo, dy in CHECK_ROW.findall(ln):
                emit(_resolve_year(int(mo), int(dy), start, end), f"CHECK #{num}", amt)
            continue

        m = DATE_START.match(ln)
        if m:
            mo, dy, rest = int(m.group(1)), int(m.group(2)), m.group(3)
            d = _resolve_year(mo, dy, start, end)
            a = AMOUNT_AT_END.search(rest)
            if a:
                emit(d, rest[: a.start()].strip(), a.group(1))
                pending = None
            else:
                pending = (d, rest)
        elif pending:  # continuation of a wrapped description
            d, desc = pending
            a = AMOUNT_AT_END.search(" " + ln)
            if a:
                tail = (" " + ln)[: a.start()].strip()
                emit(d, f"{desc} {tail}".strip(), a.group(1))
                pending = None
            else:
                pending = (d, f"{desc} {ln}")

    return summary
