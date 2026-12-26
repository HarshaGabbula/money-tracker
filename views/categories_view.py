"""Streamlit UI for Categories, Transaction Recategorization, and Editable Rules."""

from __future__ import annotations

import streamlit as st

from config.defaults import CATEGORIES
from config.theme import category_label, render_styled_table_html
from db.database import get_active_profile_id
from db.repositories import (
    delete_category_rule,
    get_category_rules,
    get_transactions,
    seed_default_category_rules,
    update_category_rule,
    upsert_category_rule,
)
from services.categorizer import (
    extract_merchant_keyword,
    learn_from_correction,
    reapply_all_rules,
)
from services.formatting import (
    format_date_display,
    mask_sensitive_numbers,
    paise_to_inr,
)


@st.cache_data(show_spinner=False)
def _cached_cat_transactions(profile_id: str, search: str) -> list[dict]:
    return get_transactions(limit=500, search=search)


@st.cache_data(show_spinner=False)
def _cached_rules(profile_id: str) -> list[dict]:
    return get_category_rules(active_only=False)


def _clear_cache() -> None:
    st.cache_data.clear()


def render_categories_page() -> None:
    st.header("Categories & Keyword Rules")
    st.caption(
        "Auto-grouped using editable UPI & merchant rules. Correcting a category teaches Money Tracker "
        "to tag similar transactions automatically. Items in 💸 Transfers are excluded from totals."
    )

    tab_review, tab_rules = st.tabs(["Review & Correct Categories", "Keyword Rules"])

    with tab_review:
        _render_review_and_correct()

    with tab_rules:
        _render_rules_manager()


def _render_review_and_correct() -> None:
    st.subheader("Review & Correct Transaction Categories")

    c1, c2 = st.columns([1, 2])
    with c1:
        cat_filter = st.selectbox(
            "Filter by Category",
            ["All"] + CATEGORIES,
            format_func=lambda c: "All Categories" if c == "All" else category_label(c),
            key="cat_review_filter",
        )
    with c2:
        search = st.text_input("Search description", key="cat_review_search")

    all_tx = _cached_cat_transactions(profile_id=get_active_profile_id(), search=search)
    filtered_tx = [t for t in all_tx if t["category"] == cat_filter] if cat_filter != "All" else all_tx

    if not filtered_tx:
        st.info("No matching transactions found. Import a statement or adjust your filter.")
        return

    table_cols = [
        {"key": "date", "label": "Date", "align": "left", "kind": "mono"},
        {"key": "description", "label": "Description", "align": "left", "kind": "text"},
        {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
        {"key": "transfer", "label": "Transfer", "align": "left", "kind": "pill", "tone_key": "tr_tone"},
        {"key": "amount", "label": "Amount", "align": "right", "kind": "amount", "tone_key": "amt_tone"},
    ]
    table_rows = [
        {
            "date": format_date_display(t["tx_date"]),
            "description": mask_sensitive_numbers(t["description"]),
            "category": t["category"],
            "transfer": "Excluded" if t["is_transfer"] else "Counted",
            "tr_tone": "neutral" if t["is_transfer"] else "success",
            "amount": (
                f"+{paise_to_inr(t['amount_paise'])}"
                if t["direction"] == "credit"
                else f"-{paise_to_inr(t['amount_paise'])}"
            ),
            "amt_tone": "credit" if t["direction"] == "credit" else "debit_neg",
        }
        for t in filtered_tx
    ]
    st.markdown(render_styled_table_html(table_cols, table_rows), unsafe_allow_html=True)

    st.write("")
    with st.container(border=True):
        st.markdown("#### Correct a Transaction's Category")

        tx_options = {
            t["id"]: (
                f"{format_date_display(t['tx_date'])} | "
                f"{mask_sensitive_numbers(t['description'])} | "
                f"{paise_to_inr(t['amount_paise'])} ({category_label(t['category'])})"
            )
            for t in filtered_tx
        }

        selected_id = st.selectbox(
            "Select transaction to update",
            options=list(tx_options.keys()),
            format_func=lambda tid: tx_options[tid],
            key="cat_select_tx",
        )
        selected_tx = next(t for t in filtered_tx if t["id"] == selected_id)
        suggested_kw = extract_merchant_keyword(selected_tx["description"])

        with st.form("correct_category_form"):
            col1, col2 = st.columns(2)
            with col1:
                current_idx = CATEGORIES.index(selected_tx["category"]) if selected_tx["category"] in CATEGORIES else CATEGORIES.index("Other")
                new_category = st.selectbox("New Category", CATEGORIES, index=current_idx, format_func=category_label)
            with col2:
                learned_kw = st.text_input(
                    "Merchant keyword to remember",
                    value=suggested_kw,
                    help="Used to automatically match similar existing and future transactions.",
                )

            apply_similar = st.checkbox(
                "Remember this rule and apply to similar existing & future transactions",
                value=True,
            )
            save_btn = st.form_submit_button("Save Category", type="primary")

        if save_btn:
            try:
                res = learn_from_correction(
                    tx_id=int(selected_id),
                    new_category=new_category,
                    custom_keyword=learned_kw,
                    apply_to_similar=apply_similar,
                )
                _clear_cache()
                msg = f"Updated transaction to **{category_label(res['new_category'])}**."
                if res["learned_keyword"]:
                    msg += (
                        f" Saved rule for `{res['learned_keyword']}` "
                        f"(applied to {res['similar_updated']} matching transaction(s))."
                    )
                st.success(msg)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def _render_rules_manager() -> None:
    st.subheader("Editable Keyword Rules")

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Re-apply Rules to All Transactions", type="primary", use_container_width=True):
            count = reapply_all_rules()
            _clear_cache()
            st.success(f"Re-evaluated all transactions. Updated **{count}** transaction(s).")
    with b2:
        if st.button("Restore Default Rules", use_container_width=True):
            seed_default_category_rules(force_reset=True)
            _clear_cache()
            st.success("Restored default category rules.")
            st.rerun()

    st.write("")
    with st.container(border=True):
        st.markdown("#### Add New Rule")
        with st.form("add_rule_form", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
            with c1:
                kw_input = st.text_input("Keyword / UPI Merchant", placeholder="e.g. ZEPTO or CHAI POINT")
            with c2:
                cat_input = st.selectbox("Category", CATEGORIES, format_func=category_label, key="add_rule_cat")
            with c3:
                dir_input = st.selectbox("Applies To", ["any", "debit", "credit"], key="add_rule_dir")
            with c4:
                prio_input = st.number_input("Priority", min_value=1, max_value=200, value=110)

            if st.form_submit_button("Add / Update Rule", type="primary"):
                try:
                    upsert_category_rule(
                        keyword=kw_input,
                        category=cat_input,
                        direction_filter=dir_input,
                        priority=int(prio_input),
                        is_user_defined=True,
                    )
                    _clear_cache()
                    st.success(f"Saved rule: `{kw_input.strip().upper()}` → **{category_label(cat_input)}**.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    st.write("")
    rules = _cached_rules(profile_id=get_active_profile_id())
    st.markdown(f"#### Current Rules ({len(rules)})")

    rules_cols = [
        {"key": "keyword", "label": "Keyword", "align": "left", "kind": "mono"},
        {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
        {"key": "direction", "label": "Applies To", "align": "left", "kind": "pill", "tone_key": "dir_tone"},
        {"key": "priority", "label": "Priority", "align": "right", "kind": "mono"},
        {"key": "status", "label": "Status", "align": "left", "kind": "pill", "tone_key": "st_tone"},
        {"key": "source", "label": "Source", "align": "left", "kind": "text"},
    ]
    rules_rows = [
        {
            "keyword": r["keyword"],
            "category": r["category"],
            "direction": r["direction_filter"].upper(),
            "dir_tone": "primary" if r["direction_filter"] != "any" else "neutral",
            "priority": str(r["priority"]),
            "status": "Active" if r["is_active"] else "Paused",
            "st_tone": "success" if r["is_active"] else "warning",
            "source": "Learned / Custom" if r["is_user_defined"] else "Default",
        }
        for r in rules
    ]
    st.markdown(render_styled_table_html(rules_cols, rules_rows), unsafe_allow_html=True)

    st.write("")
    with st.expander("Edit or Delete a Rule"):
        rule_map = {r["id"]: f"{r['keyword']} → {category_label(r['category'])} ({r['direction_filter']})" for r in rules}
        if rule_map:
            sel_rule_id = st.selectbox(
                "Select Rule",
                options=list(rule_map.keys()),
                format_func=lambda rid: rule_map[rid],
                key="edit_rule_select",
            )
            sel_rule = next(r for r in rules if r["id"] == sel_rule_id)
            with st.form("edit_rule_form"):
                ec1, ec2, ec3, ec4 = st.columns([2, 2, 1, 1])
                with ec1:
                    e_kw = st.text_input("Keyword", value=sel_rule["keyword"])
                with ec2:
                    e_cat = st.selectbox(
                        "Category",
                        CATEGORIES,
                        index=CATEGORIES.index(sel_rule["category"]),
                        format_func=category_label,
                    )
                with ec3:
                    e_dir = st.selectbox(
                        "Direction",
                        ["any", "debit", "credit"],
                        index=["any", "debit", "credit"].index(sel_rule["direction_filter"]),
                    )
                with ec4:
                    e_prio = st.number_input("Priority", min_value=1, max_value=200, value=int(sel_rule["priority"]))
                e_active = st.checkbox("Active", value=bool(sel_rule["is_active"]))

                col_save, col_del = st.columns(2)
                with col_save:
                    save_rule = st.form_submit_button("Update Rule", type="primary")
                with col_del:
                    del_rule = st.form_submit_button("Delete Rule")

            if save_rule:
                try:
                    update_category_rule(
                        rule_id=int(sel_rule_id),
                        keyword=e_kw,
                        category=e_cat,
                        direction_filter=e_dir,
                        priority=int(e_prio),
                        is_active=e_active,
                    )
                    _clear_cache()
                    st.success("Rule updated.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            elif del_rule:
                delete_category_rule(int(sel_rule_id))
                _clear_cache()
                st.success("Rule deleted.")
                st.rerun()
