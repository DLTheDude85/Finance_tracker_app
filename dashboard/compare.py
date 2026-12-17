"""Compare two periods: this year vs last year, or a month vs the same month a year earlier."""
from __future__ import annotations

import calendar
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from finance_tracker import analysis as A

from .common import delta_money, grouped_hbar, line, load_data, money, need_data


def _pct(new: float, old: float) -> str | None:
    if not old:
        return None
    return f"{(new - old) / abs(old):+.0%}"


def render():
    st.title("Compare")
    tx, stm = load_data()
    if need_data(tx):
        return

    years = sorted({d.year for d in tx["date"]})
    latest = max(tx["date"])
    mode = st.segmented_control("Compare", ["Years", "Months"], default="Years", key="cmp_mode") or "Years"

    if mode == "Years":
        c1, c2, c3 = st.columns([1, 1, 2])
        yb = c1.selectbox("This year", years[::-1], key="cmp_yb")
        ya_opts = [y for y in range(min(years) - 1, yb)][::-1] or [yb - 1]
        ya = c2.selectbox("Compared with", ya_opts, key="cmp_ya")
        b_end_default = latest if yb == latest.year else date(yb, 12, 31)
        same_dates = c3.toggle(
            f"Same dates only (Jan 1 – {b_end_default:%b %d})", value=b_end_default < date(yb, 12, 31),
            key="cmp_ytd", help="Compares the year so far with the same stretch of the other year. "
                                "Turn off to compare full years.")
        b_start, b_end = date(yb, 1, 1), (b_end_default if same_dates else date(yb, 12, 31))
        a_start = date(ya, 1, 1)
        try:
            a_end = b_end.replace(year=ya)
        except ValueError:
            a_end = date(ya, 2, 28)
        label_b, label_a = str(yb), str(ya)
    else:
        months = sorted({pd.Period(d, "M") for d in tx["date"]})
        c1, c2 = st.columns(2)
        mb = c1.selectbox("This month", months[::-1], format_func=lambda m: m.strftime("%B %Y"), key="cmp_mb")
        ya_default = mb - 12
        opts = sorted(set(months) | {ya_default} | {mb - 1})
        opts = [m for m in opts if m < mb][::-1]
        ma = c2.selectbox("Compared with", opts, index=opts.index(ya_default),
                          format_func=lambda m: m.strftime("%B %Y"), key="cmp_ma")
        b_start, b_end = mb.start_time.date(), mb.end_time.date()
        a_start, a_end = ma.start_time.date(), ma.end_time.date()
        label_b, label_a = mb.strftime("%b %Y"), ma.strftime("%b %Y")

    a = A.period_totals(tx, a_start, a_end)
    b = A.period_totals(tx, b_start, b_end)

    if a["count"] == 0:
        st.info(
            f"There's nothing imported for **{label_a}** yet, so there's nothing to compare with. "
            "Download that period's statements from each bank's website (most keep a year or more "
            "of past statements) and drop them into **Import**. This page fills in automatically.")
    st.caption(f"{label_a}: {a_start:%b %d, %Y} – {a_end:%b %d, %Y}  ·  "
               f"{label_b}: {b_start:%b %d, %Y} – {b_end:%b %d, %Y}")

    m1, m2, m3 = st.columns(3)
    m1.metric(f"Money in · {label_b}", money(b["money_in"]),
              delta=_pct(b["money_in"], a["money_in"]) and f"{_pct(b['money_in'], a['money_in'])} vs {label_a}")
    m2.metric(f"Spending · {label_b}", money(b["spending"]),
              delta=_pct(b["spending"], a["spending"]) and f"{_pct(b['spending'], a['spending'])} vs {label_a}",
              delta_color="inverse")
    left_b, left_a = b["money_in"] - b["spending"], a["money_in"] - a["spending"]
    m3.metric(f"Left over · {label_b}", money(left_b),
              delta=f"{delta_money(left_b - left_a)} vs {label_a}" if a["count"] else None)

    if a["count"]:
        none_a, part_a = A.coverage_gaps(stm, a_start, a_end)
        none_b, part_b = A.coverage_gaps(stm, b_start, b_end)
        none, part = none_a + none_b, part_a + part_b
        if none or part:
            msg = []
            if none:
                msg.append(f"no statements imported for **{A.month_ranges(none)}**")
            if part:
                msg.append(f"only some accounts imported for **{A.month_ranges(part)}**")
            st.warning("These totals may be low: " + "; ".join(msg) +
                       ". For a fair comparison, import the same accounts for both periods.")

    cmp = A.compare_categories(a, b)
    if cmp.empty or a["count"] == 0 or b["count"] == 0:
        return

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Spending by category")
        long = pd.concat([
            cmp[["category", "a"]].rename(columns={"a": "spent"}).assign(period=label_a),
            cmp[["category", "b"]].rename(columns={"b": "spent"}).assign(period=label_b)])
        long = long[long.spent > 0]
        st.altair_chart(grouped_hbar(long, "category", "spent", "period", [label_a, label_b]),
                        width="stretch")
    with right:
        if mode == "Years":
            st.subheader("Spending by month")
            mt = A.monthly_totals_by_year(tx, [int(label_a), int(label_b)])
            if not mt.empty:
                mt["Month"] = mt["month"].map(lambda m: calendar.month_abbr[m])
                mt["Year"] = mt["year"].astype(str)
                ch = line(mt, "Month", "spending", tooltip_title="Spending", series="Year",
                          domain=[label_a, label_b], x_type="N", second_first=True)
                ch = ch.encode(x=alt.X("Month:N", sort=list(calendar.month_abbr)[1:], title=None,
                                       axis=alt.Axis(labelAngle=0)))
                st.altair_chart(ch, width="stretch")
        st.subheader("Biggest changes")
        moved = cmp[(cmp.a > 0) | (cmp.b > 0)].copy()
        moved["abs"] = moved["change"].abs()
        for r in moved.sort_values("abs", ascending=False).head(5).itertuples():
            arrow = "up" if r.change > 0 else "down"
            pct = f" ({r.pct:+.0%})" if r.pct is not None and pd.notna(r.pct) else ""
            st.markdown(f"- **{r.category}**: {arrow} {money(abs(r.change))}{pct}")

    st.subheader("All categories")
    table = cmp.rename(columns={"category": "Category", "a": label_a, "b": label_b,
                                "change": "Change", "pct": "Change %"})
    table["Change %"] = table["Change %"].map(lambda p: None if p is None or pd.isna(p) else p * 100)
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        label_a: st.column_config.NumberColumn(format="dollar"),
        label_b: st.column_config.NumberColumn(format="dollar"),
        "Change": st.column_config.NumberColumn(format="dollar"),
        "Change %": st.column_config.NumberColumn(format="%+.0f%%"),
    })
