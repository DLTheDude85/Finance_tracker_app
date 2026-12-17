"""The demo data must pass the same checks as real statements."""
import sqlite3
from datetime import date

import pytest

from finance_tracker import demo


@pytest.fixture(scope="module")
def db(tmp_path_factory, monkeypatch_module):
    monkeypatch_module.setenv("FINANCE_TRACKER_DEMO", "1")
    path = demo.build(tmp_path_factory.mktemp("demo") / "demo.db", today=date(2026, 12, 16))
    return sqlite3.connect(path)


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_every_statement_adds_up(db):
    rows = db.execute("SELECT account, period_start, period_end, kind, opening_cents, closing_cents "
                      "FROM statements").fetchall()
    assert len(rows) == 8 * demo.MONTHS
    for acct, ps, pe, kind, opening, closing in rows:
        if kind == "investment":
            continue
        total = db.execute("SELECT COALESCE(SUM(amount_cents), 0) FROM transactions "
                           "WHERE account=? AND date BETWEEN ? AND ?", (acct, ps, pe)).fetchone()[0]
        assert opening + total == closing, (acct, ps)


def test_everything_categorized_and_transfers_paired(db):
    assert db.execute("SELECT COUNT(*) FROM transactions WHERE category='Uncategorized'").fetchone()[0] == 0
    unpaired = db.execute("SELECT COUNT(*) FROM transactions WHERE is_transfer=1 AND transfer_match=''"
                          " AND other_side!='not imported'").fetchone()[0]
    assert unpaired == 0


def test_no_account_goes_negative(db):
    low = db.execute("SELECT MIN(closing_cents) FROM statements WHERE kind='cash'").fetchone()[0]
    assert low > 0
