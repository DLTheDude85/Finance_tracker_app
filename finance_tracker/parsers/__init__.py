"""Pick the right parser for a PDF by looking at its first page.

To support a new bank: add a module with detect(first_page_text) and
parse(path), then add it to PARSERS.
"""
from __future__ import annotations

import pdfplumber

from ..models import StatementSummary
from . import betterment, capital_one, huntington, m1, m1_brokerage, self_card

# order matters: more specific detectors first
PARSERS = [huntington, m1_brokerage, m1, betterment, capital_one, self_card]


def parse_statement(path: str) -> list[StatementSummary]:
    with pdfplumber.open(path) as pdf:
        first = pdf.pages[0].extract_text() or ""
    for p in PARSERS:
        if p.detect(first):
            result = p.parse(path)
            return result if isinstance(result, list) else [result]
    raise ValueError(f"No parser recognizes {path}. Add one in finance_tracker/parsers/.")
