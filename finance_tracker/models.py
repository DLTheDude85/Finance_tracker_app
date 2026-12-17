"""Shared data shapes every parser produces.

Sign convention everywhere: amount > 0 means money came INTO the account,
amount < 0 means money went OUT.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import date
from decimal import Decimal


@dataclass
class Transaction:
    date: date
    institution: str          # "Huntington", "M1", "Betterment"
    account: str              # human name, e.g. "Asterisk-Free Checking"
    account_last4: str        # never store the full account number
    description: str          # cleaned, readable
    amount: Decimal           # signed: + in, - out
    description_raw: str = ""  # exactly as on the statement
    section: str = ""          # statement section it came from
    source_file: str = ""
    # filled in later by the categorizer / transfer matcher
    category: str = "Uncategorized"
    is_transfer: bool = False
    other_side: str = ""       # institution the transfer should land at
    transfer_match: str = ""   # txn_id of the other side, if found
    txn_id: str = ""

    def make_id(self, occurrence: int = 0) -> str:
        """Stable ID so re-importing the same statement never duplicates rows.
        `occurrence` separates genuinely identical same-day transactions."""
        key = "|".join([
            self.institution, self.account_last4, self.date.isoformat(),
            str(self.amount), self.description_raw or self.description, str(occurrence),
        ])
        return hashlib.sha1(key.encode()).hexdigest()[:12]

    def to_row(self) -> dict:
        d = asdict(self)
        d["date"] = self.date.isoformat()
        d["amount"] = f"{self.amount:.2f}"
        return d


# Bump when parsers start pulling new `details` out of statements. Statements
# stored by an older version are then refreshed from their PDFs automatically.
DETAILS_VERSION = 2


@dataclass
class StatementSummary:
    """What the statement itself says the totals are, used to verify parsing."""
    institution: str
    account: str
    account_last4: str
    period_start: date
    period_end: date
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    # Totals printed on the statement (positive numbers)
    expected_credits: Decimal | None = None
    expected_debits: Decimal | None = None
    # "cash", "investment" or "credit".
    # Investment balances move with the market, so transactions alone won't
    # add up to the closing balance. Credit card balances are stored as
    # NEGATIVE numbers (money you owe), so totals give your net worth.
    kind: str = "cash"
    # Extra numbers some statements give, e.g. {"holdings": ..., "margin_loan": ...}
    details: dict = field(default_factory=dict)
    source_file: str = ""
    transactions: list[Transaction] = field(default_factory=list)

    @property
    def is_investment(self) -> bool:
        return self.kind == "investment"

    def key(self) -> tuple:
        return (self.institution, self.account, self.account_last4,
                self.period_start, self.period_end)


def money(text: str) -> Decimal:
    """'$1,234.56', '-$2,000.00', '1,234.56', '$(400.00)', '- $9.24' -> Decimal"""
    t = text.strip().replace("$", "").replace(",", "").replace(" ", "")
    if t.startswith("(") and t.endswith(")"):  # accounting-style negative
        t = "-" + t[1:-1]
    return Decimal(t)
