"""The "Money green" look: a dark version (default) and a light version, with a
switch in the side menu. The choice is saved in the database.

Streamlit sends the theme to the browser at the start of every page refresh,
so switching = change the theme options here, then refresh.
"""
from __future__ import annotations

import streamlit as st
from streamlit import config as _config

from finance_tracker import store

# Fonts, corner rounding etc. that don't change between modes live in
# .streamlit/config.toml. These are the colors that do.
THEMES: dict[str, dict] = {
    "dark": {
        "base": "dark",
        "primaryColor": "#22c55e",
        "backgroundColor": "#0e1311",
        "secondaryBackgroundColor": "#18201b",
        "textColor": "#e6ede8",
        "borderColor": "#26312a",
        "linkColor": "#4ade80",
        "greenColor": "#22c55e",
        "orangeColor": "#f5b942",
        "yellowColor": "#f5b942",
        "redColor": "#f87171",
        "blueColor": "#2dd4bf",
        "dataframeHeaderBackgroundColor": "#151c18",
        "dataframeBorderColor": "#232d27",
        "chartCategoricalColors": ["#16a34a", "#8b8cf6"],
        "sidebar.backgroundColor": "#0a0e0c",
        "sidebar.secondaryBackgroundColor": "#141b17",
        "sidebar.textColor": "#cfdad3",
        "sidebar.primaryColor": "#22c55e",
        "sidebar.borderColor": "#1d2621",
    },
    "light": {
        "base": "light",
        "primaryColor": "#15803d",
        "backgroundColor": "#f3f7f4",
        "secondaryBackgroundColor": "#e5eee8",
        "textColor": "#14201a",
        "borderColor": "#d2ded5",
        "linkColor": "#15803d",
        "greenColor": "#15803d",
        "orangeColor": "#b45309",
        "yellowColor": "#b45309",
        "redColor": "#b91c1c",
        "blueColor": "#0f766e",
        "dataframeHeaderBackgroundColor": "#e9f1eb",
        "dataframeBorderColor": "#d7e3da",
        "chartCategoricalColors": ["#15803d", "#6d5bd0"],
        "sidebar.backgroundColor": "#0f2a1c",
        "sidebar.secondaryBackgroundColor": "#17402a",
        "sidebar.textColor": "#dcebe1",
        "sidebar.primaryColor": "#4ade80",
        "sidebar.borderColor": "#1f4a33",
    },
}

# Chart colors (validated for color-blind readers against each background).
CHART = {
    "dark": {"s1": "#16a34a", "s2": "#8b8cf6", "text": "#e6ede8", "muted": "#9aa8a0"},
    "light": {"s1": "#15803d", "s2": "#6d5bd0", "text": "#14201a", "muted": "#5b6b61"},
}
GOLD = {"dark": "#f5b942", "light": "#c2860f"}


def mode() -> str:
    if "theme_mode" not in st.session_state:
        from .common import get_con
        con = get_con()
        st.session_state["theme_mode"] = store.get_setting(con, "theme", "dark")
        con.close()
    m = st.session_state["theme_mode"]
    return m if m in THEMES else "dark"


def set_mode(m: str) -> None:
    from .common import get_con
    st.session_state["theme_mode"] = m
    con = get_con()
    store.set_setting(con, "theme", m)
    con.close()


def apply() -> bool:
    """Make Streamlit's theme match the chosen mode. True if anything changed
    (the page must then refresh to show it)."""
    changed = False
    for key, value in THEMES[mode()].items():
        opt = f"theme.{key}"
        if _config.get_option(opt) != value:
            _config.set_option(opt, value)
            changed = True
    return changed


def inject_css() -> None:
    m = mode()
    t, gold = THEMES[m], GOLD[m]
    glow = "rgba(34,197,94,0.10)" if m == "dark" else "rgba(21,128,61,0.08)"
    shadow = "0 1px 2px rgba(0,0,0,0.35)" if m == "dark" else "0 1px 3px rgba(16,40,26,0.08)"
    st.html(f"""<style>
    [data-testid="stApp"] {{
        background:
          radial-gradient(1100px 420px at 15% -8%, {glow}, transparent 60%),
          {t['backgroundColor']};
    }}
    [data-testid="stMain"] h1 {{ letter-spacing: -0.02em; }}
    [data-testid="stMain"] h1::after {{
        content: ""; display: block; width: 64px; height: 4px; margin-top: 10px;
        border-radius: 4px; background: linear-gradient(90deg, {t['primaryColor']}, {gold});
    }}
    [data-testid="stMetric"] {{
        background: {t['secondaryBackgroundColor']};
        border: 1px solid {t['borderColor']};
        border-left: 3px solid {t['primaryColor']};
        border-radius: 14px; padding: 14px 18px; box-shadow: {shadow};
        height: 100%; box-sizing: border-box;
    }}
    [data-testid="stColumn"]:has(> div > [data-testid="stElementContainer"] > [data-testid="stMetric"]) > div,
    [data-testid="stColumn"]:has([data-testid="stMetric"]) [data-testid="stElementContainer"]:has([data-testid="stMetric"]) {{
        height: 100%;
    }}
    [data-testid="stMetricValue"] {{ font-variant-numeric: tabular-nums; }}
    [data-testid="stSidebarNav"] a[aria-current="page"] {{
        box-shadow: inset 3px 0 0 {t['sidebar.primaryColor']};
    }}
    </style>""")
