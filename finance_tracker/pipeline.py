"""Import PDFs into the database, then (re)categorize and pair transfers.
Used by both the command line (import_statements.py) and the dashboard."""
from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from . import store
from .categorize import categorize, load_rules, match_transfers
from .models import DETAILS_VERSION, StatementSummary
from .parsers import parse_statement

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = Path(os.environ.get("FINANCE_TRACKER_DB", ROOT / "data" / "finance.db"))
RULE_FILES = (ROOT / "my_rules.csv", ROOT / "rules.csv")  # your rules win


def is_demo() -> bool:
    """Demo mode: made-up data, no imports. Set FINANCE_TRACKER_DEMO=1."""
    return os.environ.get("FINANCE_TRACKER_DEMO", "") == "1"


def rule_files() -> tuple[Path, ...]:
    """The demo only uses the shared starter rules, never your personal ones."""
    return RULE_FILES[1:] if is_demo() else RULE_FILES


@dataclass
class StatementResult:
    file: str
    institution: str
    account: str
    last4: str
    period: str
    transactions: int
    status: str      # "OK", "MISMATCH", "Already imported"
    detail: str


@dataclass
class ImportReport:
    results: list[StatementResult] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)  # (file, message)
    added: int = 0


def reconcile(s: StatementSummary) -> tuple[bool, str]:
    """Do the parsed transactions add up to what the statement itself says?"""
    credits = sum((t.amount for t in s.transactions if t.amount > 0), Decimal(0))
    debits = -sum((t.amount for t in s.transactions if t.amount < 0), Decimal(0))
    problems = []
    if s.expected_credits is not None and credits != s.expected_credits:
        problems.append(f"money in {credits} vs statement {s.expected_credits}")
    if s.expected_debits is not None and debits != s.expected_debits:
        problems.append(f"money out {debits} vs statement {s.expected_debits}")
    if not s.is_investment and s.opening_balance is not None and s.closing_balance is not None:
        calc = s.opening_balance + credits - debits
        if calc != s.closing_balance:
            problems.append(f"opening + activity = {calc} vs closing {s.closing_balance}")
    detail = f"in ${credits:,.2f} · out ${debits:,.2f}"
    return (not problems, detail + (" — " + "; ".join(problems) if problems else ""))


def assign_ids(s: StatementSummary) -> None:
    occ = Counter()
    for t in s.transactions:
        k = (t.date, t.amount, t.description_raw)
        t.txn_id = t.make_id(occ[k])
        occ[k] += 1


def reclassify(con) -> None:
    """Apply current rules to every unlocked transaction and re-pair transfers."""
    txns, locked = store.load_transactions(con)
    categorize(txns, load_rules(*rule_files()), locked)
    match_transfers(txns)
    store.save_classification(con, txns)
    con.commit()


def import_pdfs(paths, db_path=DEFAULT_DB) -> ImportReport:
    report = ImportReport()
    con = store.connect(db_path)
    try:
        for p in map(Path, paths):
            try:
                summaries = parse_statement(str(p))
            except Exception as e:  # keep going; report at the end
                report.errors.append((p.name, str(e)))
                continue
            for s in summaries:
                s.details["v"] = DETAILS_VERSION
                period = f"{s.period_start:%b %d, %Y} – {s.period_end:%b %d, %Y}"
                base = dict(file=p.name, institution=s.institution, account=s.account,
                            last4=s.account_last4, period=period,
                            transactions=len(s.transactions))
                if store.has_statement(con, s):
                    store.add_statement(con, s)  # refresh balances/details; transactions untouched
                    report.results.append(StatementResult(**base, status="Already imported", detail=""))
                    continue
                ok, detail = reconcile(s)
                assign_ids(s)
                store.add_statement(con, s)
                report.added += store.add_transactions(con, s.transactions)
                report.results.append(StatementResult(
                    **base, status="OK" if ok else "MISMATCH", detail=detail))
        con.commit()
        reclassify(con)
    finally:
        con.close()
    return report


def refresh_stale_details(db_path=DEFAULT_DB, statements_dir=ROOT / "statements") -> int:
    """Re-read PDFs of statements stored by an older version so they gain newer
    details (credit limits, margin loan rate, ...). Transactions are untouched.
    Returns how many statements were refreshed."""
    con = store.connect(db_path)
    try:
        stale = {r["source_file"] for r in con.execute("SELECT source_file, details_json FROM statements")
                 if json.loads(r["details_json"] or "{}").get("v", 0) < DETAILS_VERSION}
        n = 0
        for name in sorted(stale):
            pdf = Path(statements_dir) / (name or "")
            if not name or not pdf.exists():
                continue
            try:
                for s in parse_statement(str(pdf)):
                    s.details["v"] = DETAILS_VERSION
                    if store.has_statement(con, s):
                        store.add_statement(con, s)
                        n += 1
            except Exception:
                continue
        con.commit()
        return n
    finally:
        con.close()
