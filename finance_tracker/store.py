"""SQLite storage: one file (data/finance.db) holding every statement and
transaction you've imported, plus the category fixes you make in the dashboard.

Amounts are stored as whole cents (integers) so totals are always exact.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

from .models import StatementSummary, Transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS statements (
    institution TEXT, account TEXT, account_last4 TEXT,
    period_start TEXT, period_end TEXT,
    kind TEXT, opening_cents INTEGER, closing_cents INTEGER,
    details_json TEXT DEFAULT '{}',
    source_file TEXT, imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (institution, account, account_last4, period_start, period_end)
);
CREATE TABLE IF NOT EXISTS transactions (
    txn_id TEXT PRIMARY KEY,
    date TEXT, institution TEXT, account TEXT, account_last4 TEXT,
    description TEXT, amount_cents INTEGER,
    category TEXT, is_transfer INTEGER, other_side TEXT, transfer_match TEXT,
    category_locked INTEGER DEFAULT 0,   -- 1 = you set it by hand; rules won't change it
    section TEXT, description_raw TEXT, source_file TEXT
);
CREATE INDEX IF NOT EXISTS ix_txn_date ON transactions(date);
CREATE TABLE IF NOT EXISTS budgets (category TEXT PRIMARY KEY, monthly_cents INTEGER);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    target_cents INTEGER NOT NULL,
    target_date TEXT NOT NULL,
    account TEXT,              -- linked account name; progress = its balance
    saved_cents INTEGER,       -- used when no account is linked
    monthly_cents INTEGER,     -- planned amount per month (optional)
    created TEXT DEFAULT CURRENT_DATE
);
"""


def _cents(d: Decimal | None) -> int | None:
    return None if d is None else int((d * 100).to_integral_value())


def _dec(c: int | None) -> Decimal | None:
    return None if c is None else Decimal(c) / 100


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(statements)")}
    if "details_json" not in cols:  # database made by an older version
        con.execute("ALTER TABLE statements ADD COLUMN details_json TEXT DEFAULT '{}'")
    return con


def has_statement(con, s: StatementSummary) -> bool:
    return con.execute(
        "SELECT 1 FROM statements WHERE institution=? AND account=? AND account_last4=? "
        "AND period_start=? AND period_end=?",
        (s.institution, s.account, s.account_last4,
         s.period_start.isoformat(), s.period_end.isoformat())).fetchone() is not None


def add_statement(con, s: StatementSummary) -> None:
    con.execute(
        "INSERT OR REPLACE INTO statements (institution, account, account_last4, period_start, "
        "period_end, kind, opening_cents, closing_cents, details_json, source_file) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (s.institution, s.account, s.account_last4, s.period_start.isoformat(),
         s.period_end.isoformat(), s.kind, _cents(s.opening_balance),
         _cents(s.closing_balance), json.dumps(s.details), Path(s.source_file).name))


def add_transactions(con, txns: list[Transaction]) -> int:
    """Insert new transactions; ones already stored are left alone. Returns # added."""
    before = con.total_changes
    con.executemany(
        "INSERT OR IGNORE INTO transactions (txn_id, date, institution, account, account_last4, "
        "description, amount_cents, category, is_transfer, other_side, transfer_match, section, "
        "description_raw, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(t.txn_id, t.date.isoformat(), t.institution, t.account, t.account_last4,
          t.description, _cents(t.amount), t.category, int(t.is_transfer), t.other_side,
          t.transfer_match, t.section, t.description_raw, Path(t.source_file).name)
         for t in txns])
    return con.total_changes - before


def load_transactions(con) -> tuple[list[Transaction], set[str]]:
    """All stored transactions as objects, plus the IDs whose category is locked."""
    txns, locked = [], set()
    for r in con.execute("SELECT * FROM transactions"):
        t = Transaction(
            date=date.fromisoformat(r["date"]), institution=r["institution"],
            account=r["account"], account_last4=r["account_last4"],
            description=r["description"], amount=_dec(r["amount_cents"]),
            description_raw=r["description_raw"], section=r["section"],
            source_file=r["source_file"], category=r["category"],
            is_transfer=bool(r["is_transfer"]), other_side=r["other_side"] or "",
            transfer_match=r["transfer_match"] or "", txn_id=r["txn_id"])
        txns.append(t)
        if r["category_locked"]:
            locked.add(t.txn_id)
    return txns, locked


def save_classification(con, txns: list[Transaction]) -> None:
    con.executemany(
        "UPDATE transactions SET category=?, is_transfer=?, other_side=?, transfer_match=? "
        "WHERE txn_id=?",
        [(t.category, int(t.is_transfer), t.other_side, t.transfer_match, t.txn_id) for t in txns])


def set_category(con, txn_id: str, category: str, is_transfer: bool) -> None:
    """A category you chose by hand. Locked so future imports keep it."""
    con.execute(
        "UPDATE transactions SET category=?, is_transfer=?, category_locked=1 WHERE txn_id=?",
        (category, int(is_transfer), txn_id))


def unlock_category(con, txn_id: str) -> None:
    con.execute("UPDATE transactions SET category_locked=0 WHERE txn_id=?", (txn_id,))


# ── budgets & settings ──────────────────────────────────────────────────────
def get_budgets(con) -> dict[str, Decimal]:
    return {r["category"]: _dec(r["monthly_cents"])
            for r in con.execute("SELECT * FROM budgets WHERE monthly_cents > 0")}


def set_budgets(con, budgets: dict[str, Decimal | float | None]) -> None:
    con.execute("DELETE FROM budgets")
    con.executemany("INSERT INTO budgets VALUES (?, ?)",
                    [(c, _cents(Decimal(str(v)))) for c, v in budgets.items() if v and float(v) > 0])
    con.commit()


def get_setting(con, key: str, default: str | None = None) -> str | None:
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(con, key: str, value: str) -> None:
    con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
    con.commit()



# ── goals ───────────────────────────────────────────────────────────────────
GOAL_FIELDS = ("name", "target_cents", "target_date", "account", "saved_cents", "monthly_cents")


def get_goals(con) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT * FROM goals ORDER BY target_date, id")]


def save_goal(con, goal: dict, goal_id: int | None = None) -> int:
    vals = [goal.get(f) for f in GOAL_FIELDS]
    if goal_id is None:
        cur = con.execute(f"INSERT INTO goals ({', '.join(GOAL_FIELDS)}) VALUES (?,?,?,?,?,?)", vals)
        goal_id = cur.lastrowid
    else:
        con.execute(f"UPDATE goals SET {', '.join(f + '=?' for f in GOAL_FIELDS)} WHERE id=?", vals + [goal_id])
    con.commit()
    return goal_id


def delete_goal(con, goal_id: int) -> None:
    con.execute("DELETE FROM goals WHERE id=?", (goal_id,))
    con.commit()
