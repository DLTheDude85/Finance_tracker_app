"""Shared helpers for the dashboard pages: data loading, colors, formatting."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from finance_tracker import store
from finance_tracker.categorize import load_rules
import shutil
import tempfile
import uuid
from datetime import date
from pathlib import Path

from finance_tracker.pipeline import DEFAULT_DB, ROOT, is_demo, rule_files

STATEMENTS_DIR = ROOT / "statements"
MY_RULES = ROOT / "my_rules.csv"


# ── colors (validated reference palette; dark mode has its own steps) ──────
def colors() -> dict:
    """Chart colors for the current light/dark mode (s1 green, s2 periwinkle/violet)."""
    from .theme import CHART, mode
    return CHART[mode()]


# ── formatting ─────────────────────────────────────────────────────────────
def delta_money(x: float) -> str:
    """For st.metric deltas: needs a plain '-' so the arrow points the right way."""
    return f"-${abs(x):,.2f}" if x < 0 else f"+${x:,.2f}"


def money(x: float, cents: bool = True) -> str:
    fmt = f"{abs(x):,.2f}" if cents else f"{abs(x):,.0f}"
    return f"−${fmt}" if x < 0 else f"${fmt}"


DATE_COL = dict(format="MMM D, YYYY")


# ── data ───────────────────────────────────────────────────────────────────
@st.cache_resource(show_spinner="Building demo data…")
def _demo_template(day: date) -> Path:
    """One freshly generated demo database per day (dates stay current)."""
    from finance_tracker import demo
    return demo.build(Path(tempfile.gettempdir()) / f"finance_tracker_demo_{day.isoformat()}.db", today=day)


def db_path() -> Path:
    """Your database, or in demo mode a private copy for this browser tab so
    visitors to a public demo can't change what others see."""
    if not is_demo():
        return DEFAULT_DB
    p = st.session_state.get("demo_db")
    if not p or not Path(p).exists():
        p = Path(tempfile.gettempdir()) / f"finance_tracker_demo_{uuid.uuid4().hex}.db"
        shutil.copy(_demo_template(date.today()), p)
        st.session_state["demo_db"] = str(p)
    return Path(p)


def get_con():
    return store.connect(db_path())


def load_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    con = get_con()
    tx = pd.read_sql("SELECT * FROM transactions", con)
    stm = pd.read_sql("SELECT * FROM statements", con)
    con.close()
    if not tx.empty:
        tx["date"] = pd.to_datetime(tx["date"]).dt.date
        tx["amount"] = tx["amount_cents"] / 100
        tx["is_transfer"] = tx["is_transfer"].astype(bool)
        tx["transfer_match"] = tx["transfer_match"].fillna("")
        tx["other_side"] = tx["other_side"].fillna("")
        tx["paired"] = tx["transfer_match"] != ""
    return tx, stm


def all_categories(tx: pd.DataFrame) -> list[str]:
    cats = {r.category for r in load_rules(*rule_files())}
    if not tx.empty:
        cats |= set(tx["category"].dropna())
    cats |= set(st.session_state.get("extra_categories", []))
    cats.add("Uncategorized")
    return sorted(cats)


def need_data(tx: pd.DataFrame) -> bool:
    """Show a friendly message and return True when nothing is imported yet."""
    if tx.empty:
        st.info("No statements imported yet. Go to **Import** in the menu and drop in your PDF statements.")
        return True
    return False


# ── charts ─────────────────────────────────────────────────────────────────
def hbar(df: pd.DataFrame, cat: str, val: str, tooltip_title: str = "Amount") -> alt.Chart:
    """Single-series horizontal bars, sorted, with value labels at the bar ends."""
    c = colors()
    base = alt.Chart(df).encode(
        y=alt.Y(f"{cat}:N", sort="-x", title=None,
                axis=alt.Axis(labelLimit=220, ticks=False, domain=False)),
        x=alt.X(f"{val}:Q", title=None, axis=alt.Axis(format="$,.0f", tickCount=4, domain=False)),
        tooltip=[alt.Tooltip(f"{cat}:N", title=" "),
                 alt.Tooltip(f"{val}:Q", title=tooltip_title, format="$,.2f")],
    )
    bars = base.mark_bar(color=c["s1"], cornerRadiusEnd=4, height=16)
    labels = base.mark_text(align="left", dx=6, color=c["text"], fontSize=12).encode(
        text=alt.Text(f"{val}:Q", format="$,.0f"))
    return (bars + labels).properties(height=max(120, 30 * len(df)))


def line(df: pd.DataFrame, x: str, y: str, x_title=None, tooltip_title="Value",
         series: str | None = None, domain: list | None = None, x_type="T",
         second_first: bool = False) -> alt.Chart:
    """Line chart, 2px lines, 8px points, hover tooltip. Optional second series."""
    c = colors()
    if x_type == "T":
        dates = pd.to_datetime(df[x]).drop_duplicates().sort_values()
        span = (dates.max() - dates.min()).days if len(dates) else 0
        fmt = "%b %d" if span <= 120 else "%b %Y"
        if len(dates) <= 8:  # label exactly the dates that have points
            axis = alt.Axis(format=fmt, labelAngle=0,
                            values=[alt.DateTime(year=d.year, month=d.month, date=d.day) for d in dates])
        else:
            axis = alt.Axis(format=fmt, labelAngle=0, tickCount=6)
    else:
        axis = alt.Axis(labelAngle=0)
    enc = dict(
        x=alt.X(f"{x}:{x_type}", title=x_title, axis=axis),
        y=alt.Y(f"{y}:Q", title=None, scale=alt.Scale(zero=False),
                axis=alt.Axis(format="$,.0f", tickCount=4, domain=False)),
        tooltip=[alt.Tooltip(f"{x}:{x_type}", title=" ", **({"format": "%b %d, %Y"} if x_type == "T" else {})),
                 alt.Tooltip(f"{y}:Q", title=tooltip_title, format="$,.2f")],
    )
    if series:
        rng = [c["s2"], c["s1"]] if second_first else [c["s1"], c["s2"]]
        enc["color"] = alt.Color(f"{series}:N", scale=alt.Scale(domain=domain, range=rng),
                                 legend=alt.Legend(orient="top", title=None))
        enc["tooltip"] = [alt.Tooltip(f"{series}:N", title=" ")] + enc["tooltip"]
        mark = alt.Chart(df).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=64, filled=True))
    else:
        mark = alt.Chart(df).mark_line(strokeWidth=2, color=c["s1"],
                                       point=alt.OverlayMarkDef(size=64, filled=True, color=c["s1"]))
    return mark.encode(**enc).properties(height=280)


def grouped_hbar(df: pd.DataFrame, cat: str, val: str, series: str, order: list[str]) -> alt.Chart:
    """Two-series horizontal bars side by side (e.g. last year vs this year)."""
    c = colors()
    sort = (df[df[series] == order[-1]].sort_values(val, ascending=False)[cat].tolist())
    return alt.Chart(df).mark_bar(cornerRadiusEnd=3, height=9).encode(
        y=alt.Y(f"{cat}:N", sort=sort, title=None, axis=alt.Axis(labelLimit=220, ticks=False, domain=False)),
        yOffset=alt.YOffset(f"{series}:N", sort=order, scale=alt.Scale(paddingInner=0.15)),
        x=alt.X(f"{val}:Q", title=None, axis=alt.Axis(format="$,.0f", tickCount=4, domain=False)),
        color=alt.Color(f"{series}:N", scale=alt.Scale(domain=order, range=[c["s2"], c["s1"]]),
                        sort=order, legend=alt.Legend(orient="top", title=None)),
        tooltip=[alt.Tooltip(f"{cat}:N", title=" "), alt.Tooltip(f"{series}:N", title="Period"),
                 alt.Tooltip(f"{val}:Q", title="Spent", format="$,.2f")],
    ).properties(height=alt.Step(13))
