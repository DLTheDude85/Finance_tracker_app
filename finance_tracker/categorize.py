"""Rule-based categorizer + transfer matcher.

Rules come from two files, checked in this order (first match wins):
  my_rules.csv  rules you add from the dashboard ("always categorize X as Y")
  rules.csv     the starter rules
Transactions whose category you changed by hand in the dashboard are
"locked" and never re-categorized.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .models import Transaction

TRANSFER_PREFIXES = ("Transfer", "Credit card payment")


def is_transfer_category(category: str) -> bool:
    return category.startswith(TRANSFER_PREFIXES)


@dataclass
class Rule:
    pattern: re.Pattern
    category: str
    is_transfer: bool
    other_side: str = ""
    amount: Decimal | None = None  # optional: only match this exact amount (either sign)

    def matches(self, t: Transaction) -> bool:
        if self.amount is not None and abs(t.amount) != self.amount:
            return False
        return any(self.pattern.search(h) for h in (t.description, t.description_raw) if h)


def load_rules(*paths: str | Path) -> list[Rule]:
    rules: list[Rule] = []
    for path in paths:
        if not path or not Path(path).exists():
            continue
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                pat = (row.get("pattern") or "").strip()
                if not pat or pat.startswith("#"):
                    continue
                cat = (row.get("category") or "").strip()
                flag = (row.get("is_transfer") or "").strip().lower()
                amt = (row.get("amount") or "").strip().replace("$", "")
                rules.append(Rule(
                    pattern=re.compile(pat, re.I), category=cat,
                    is_transfer=flag == "yes" if flag else is_transfer_category(cat),
                    other_side=(row.get("other_side") or "").strip(),
                    amount=Decimal(amt) if amt else None,
                ))
    return rules


def categorize(txns: list[Transaction], rules: list[Rule], locked: set[str] = frozenset()) -> None:
    for t in txns:
        if t.txn_id in locked:
            continue
        t.category, t.is_transfer, t.other_side = "Uncategorized", False, ""
        for r in rules:
            if r.matches(t):
                t.category, t.is_transfer, t.other_side = r.category, r.is_transfer, r.other_side
                break


def _fits(t: Transaction, other: Transaction) -> bool:
    """Is `other` in the account t's rule says the money goes to?
    other_side is a pattern matched against "institution account", e.g.
    "Huntington", "Brokerage", "Savings"."""
    if not t.other_side:
        return True
    return re.search(t.other_side, f"{other.institution} {other.account}", re.I) is not None


def match_transfers(txns: list[Transaction], window_days: int = 4) -> None:
    """Pair each outgoing transfer with an incoming one of the same amount in a
    different account within a few days, in the account the rule names.
    Unpaired transfers usually mean the other account's statement for that
    period hasn't been imported (yet)."""
    for t in txns:
        t.transfer_match = ""
    live = [t for t in txns if t.is_transfer and t.other_side != "not imported"]
    outs = [t for t in live if t.amount < 0]
    ins = [t for t in live if t.amount > 0]
    used = set()
    for o in sorted(outs, key=lambda t: t.date):
        best = None
        for i in ins:
            if i.txn_id in used or i.amount != -o.amount:
                continue
            if (i.institution, i.account) == (o.institution, o.account):
                continue
            if not (_fits(o, i) and _fits(i, o)):
                continue
            gap = abs((i.date - o.date).days)
            if gap <= window_days and (best is None or gap < best[0]):
                best = (gap, i)
        if best:
            i = best[1]
            used.add(i.txn_id)
            o.transfer_match, i.transfer_match = i.txn_id, o.txn_id
