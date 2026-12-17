"""Open every page of the dashboard (in demo mode) and make sure none of them errors."""
import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["overview", "spending", "compare", "budgets", "goals", "debt", "recurring", "transactions", "importer"]


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page, monkeypatch):
    monkeypatch.setenv("FINANCE_TRACKER_DEMO", "1")
    at = AppTest.from_string(f"from dashboard import {page}\n{page}.render()", default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.title, "page should show a title"
