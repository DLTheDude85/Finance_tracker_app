from __future__ import annotations

import csv
import re

import streamlit as st

from finance_tracker import store
from finance_tracker.categorize import is_transfer_category
from finance_tracker.pipeline import reclassify

from .common import DATE_COL, MY_RULES, all_categories, get_con, load_data, money, need_data


def render():
    st.title("Transactions")
    tx, _ = load_data()
    if need_data(tx):
        return
    cats = all_categories(tx)
    n_unc = int((tx.category == "Uncategorized").sum())
    if n_unc:
        st.warning(f"{n_unc} transaction(s) need a category. Tick **Only uncategorized** to see them.")

    a, b, c, d = st.columns([2, 2, 2, 1.3])
    q = a.text_input("Search descriptions", key="tx_q")
    f_cat = b.multiselect("Categories", cats, key="tx_cats")
    f_acc = c.multiselect("Accounts", sorted(tx["account"].unique()), key="tx_accts")
    only_unc = d.checkbox("Only uncategorized", key="tx_unc")
    hide_tr = d.checkbox("Hide transfers", key="tx_hide")

    view = tx.copy()
    if q:
        view = view[view.description.str.contains(q, case=False, regex=False)
                    | view.description_raw.str.contains(q, case=False, regex=False)]
    if f_cat:
        view = view[view.category.isin(f_cat)]
    if f_acc:
        view = view[view.account.isin(f_acc)]
    if only_unc:
        view = view[view.category == "Uncategorized"]
    if hide_tr:
        view = view[~view.is_transfer]
    view = (view.sort_values(["date", "account"], ascending=[False, True])
                .set_index("txn_id")[["date", "account", "description", "amount", "category", "is_transfer", "paired"]])

    st.caption(f"{len(view)} transactions · total {money(view['amount'].sum())}. "
               "Change a category by clicking it. Your change is saved and kept on future imports.")
    ver = st.session_state.setdefault("ed_ver", 0)
    edited = st.data_editor(
        view, key=f"editor_{ver}", width="stretch", hide_index=True, height=520,
        disabled=["date", "account", "description", "amount", "is_transfer", "paired"],
        column_config={
            "date": st.column_config.DateColumn("Date", **DATE_COL),
            "account": "Account",
            "description": st.column_config.TextColumn("Description", width="large"),
            "amount": st.column_config.NumberColumn("Amount", format="dollar"),
            "category": st.column_config.SelectboxColumn("Category", options=cats, required=True),
            "is_transfer": st.column_config.CheckboxColumn("Transfer", help="Money moving between your own accounts"),
            "paired": st.column_config.CheckboxColumn("Paired", help="The other side of this transfer was found in another imported account"),
        })
    changed = edited.index[edited["category"] != view["category"]]
    if len(changed):
        con = get_con()
        for tid in changed:
            cat = edited.at[tid, "category"]
            store.set_category(con, tid, cat, is_transfer_category(cat))
        con.commit()
        reclassify(con)
        con.close()
        st.session_state["ed_ver"] = ver + 1
        st.toast(f"Saved {len(changed)} change(s)")
        st.rerun()

    e1, e2 = st.columns(2)
    with e1.expander("Add a new category"):
        new_cat = st.text_input("Category name", key="new_cat",
                                help="Start with 'Income' for money in, 'Transfer' for moves between your accounts.")
        if st.button("Add", key="add_cat") and new_cat.strip():
            st.session_state.setdefault("extra_categories", []).append(new_cat.strip())
            st.rerun()
    with e2.expander("Always categorize something the same way"):
        with st.form("rule_form", clear_on_submit=True):
            text = st.text_input("When the description contains", placeholder="e.g. STARBUCKS")
            rcat = st.selectbox("Set the category to", cats, index=None, placeholder="Choose a category")
            if st.form_submit_button("Save rule") and text.strip() and rcat:
                new = not MY_RULES.exists()
                with open(MY_RULES, "a", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    if new:
                        w.writerow(["pattern", "category", "is_transfer", "other_side", "amount"])
                    w.writerow([re.escape(text.strip()), rcat, "", "", ""])
                con = get_con()
                reclassify(con)
                con.close()
                st.toast(f"Rule saved: “{text.strip()}” → {rcat}")
                st.rerun()
        st.caption("Rules apply to everything you've imported and to future imports. "
                   "Categories you picked by hand stay as you set them.")
