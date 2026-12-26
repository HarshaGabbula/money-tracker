"""Streamlit UI for Statement Import, Cash Spending Modal, Transactions Ledger, and Security."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import socket

import streamlit as st

from config.theme import render_styled_table_html
from db.database import get_active_db_path, get_active_profile_id
from db.profiles import (
    PROFILE_AVATARS,
    delete_profile,
    get_profile,
    rename_profile,
)
from db.repositories import (
    add_manual_cash_transaction,
    clear_pin,
    delete_all_financial_data,
    delete_transaction,
    export_transactions_csv_bytes,
    find_matching_mapping,
    get_all_column_mappings,
    get_category_rules,
    get_import_batches,
    get_setting,
    get_transactions,
    insert_import_batch_and_transactions,
    is_pin_enabled,
    save_column_mapping,
    save_pin,
    undo_import_batch,
)
from services.categorizer import categorize_prepared_rows, classify_transaction
from services.demo_loader import load_demo_sample_data
from services.formatting import (
    format_date_display,
    mask_sensitive_numbers,
    paise_to_inr,
    parse_amount_to_paise,
)
from services.importer import (
    StatementImportError,
    compute_header_signature,
    normalize_description,
    prepare_transactions_from_df,
    read_statement_file,
    suggest_columns,
)
from services.security import hash_passcode, verify_passcode


@st.cache_data(show_spinner=False)
def _cached_transactions(profile_id: str, search: str, direction: str | None, limit: int) -> list[dict]:
    return get_transactions(limit=limit, search=search, direction=direction)


@st.cache_data(show_spinner=False)
def _cached_batches(profile_id: str) -> list[dict]:
    return get_import_batches()


def _clear_data_cache() -> None:
    st.cache_data.clear()


@st.dialog("➕ Add Cash Spending")
def open_cash_spending_dialog() -> None:
    """Modal dialog for adding a manual cash expense."""
    st.caption("Record a cash purchase that does not appear on your bank statements.")
    with st.form("modal_cash_form", clear_on_submit=True):
        tx_date_val = st.date_input("Date (DD/MM/YYYY)", value=date.today(), format="DD/MM/YYYY")
        description = st.text_input("Description *", placeholder="e.g. Local vegetable market")
        amount_str = st.text_input("Amount (₹) *", placeholder="e.g. 250.00")
        notes = st.text_input("Notes (optional)", placeholder="Optional details")
        submitted = st.form_submit_button("Save Cash Expense", type="primary", use_container_width=True)

    if submitted:
        desc_clean = description.strip()
        if not desc_clean:
            st.error("Please enter a description.")
            return
        amount_paise = parse_amount_to_paise(amount_str)
        if not amount_paise:
            st.error("Please enter a valid positive amount in ₹ (e.g. 250 or 250.50).")
            return

        norm_desc = normalize_description(desc_clean)
        auto_cat = classify_transaction(
            norm_desc,
            "debit",
            get_category_rules(active_only=True),
        )
        add_manual_cash_transaction(
            tx_date=tx_date_val.isoformat(),
            description=desc_clean,
            normalized_description=norm_desc,
            amount_paise=amount_paise,
            direction="debit",
            category=auto_cat,
            notes=notes.strip() or None,
        )
        _clear_data_cache()
        st.success(
            f"Saved: **{desc_clean}** — {paise_to_inr(amount_paise)} "
            f"on {format_date_display(tx_date_val.isoformat())}."
        )
        st.rerun()


def render_import_and_ledger_page() -> None:
    h_left, h_right = st.columns([3, 1.2])
    with h_left:
        st.header("Import & Transactions")
        st.caption("Upload bank statements, map columns once, and review every ₹ transaction.")
    with h_right:
        st.write("")
        if st.button("➕ Add Cash Spending", type="primary", key="top_add_cash_btn", use_container_width=True):
            open_cash_spending_dialog()

    tab_upload, tab_ledger, tab_batches, tab_security = st.tabs(
        [
            "Upload Statement",
            "Transactions",
            "Import History",
            "Security & Backup",
        ]
    )

    with tab_upload:
        _render_statement_upload()

    with tab_ledger:
        _render_transactions_ledger()

    with tab_batches:
        _render_import_history()

    with tab_security:
        _render_security_and_backup()


def _render_statement_upload() -> None:
    c_upload, c_map = st.columns([1, 1], gap="large")

    with c_upload:
        with st.container(border=True):
            st.subheader("Upload Bank Statement")
            st.caption("Supports CSV or Excel (.csv, .xlsx, .xls) up to 10 MB. Re-uploads skip duplicates automatically.")
            uploaded = st.file_uploader(
                "Drop CSV or Excel file here",
                type=["csv", "xlsx", "xls"],
                key="statement_uploader",
            )

            if st.button("🚀 Load Sample Data (Demo)", key="upload_load_demo_btn", use_container_width=True):
                res = load_demo_sample_data()
                _clear_data_cache()
                st.success(
                    f"Loaded **{res['imported']}** demo transactions "
                    f"(skipped **{res['skipped']}** already-present row(s)) and "
                    f"**{res['subscriptions_added']}** sample subscriptions!"
                )

            saved_mappings = get_all_column_mappings()
            if saved_mappings:
                with st.expander(f"Saved Bank Mappings ({len(saved_mappings)})"):
                    for m in saved_mappings:
                        st.text(
                            f"• {m['bank_profile']}: Date={m['date_col']}, Desc={m['description_col']}, "
                            f"Debit={m['debit_col'] or 'None'}, Credit={m['credit_col'] or 'None'}"
                        )

    if uploaded is None:
        with c_map:
            with st.container(border=True):
                st.subheader("Column Mapping")
                st.info("Upload a statement on the left to map Date, Description, Debit, and Credit columns.")
        return

    file_bytes = uploaded.getvalue()
    try:
        df = read_statement_file(file_bytes, uploaded.name)
    except StatementImportError as exc:
        st.error(str(exc))
        return

    cols = list(df.columns)
    header_sig = compute_header_signature(cols)
    matched = find_matching_mapping(header_sig)
    suggestions = suggest_columns(cols)

    default_profile = matched["bank_profile"] if matched else Path(uploaded.name).stem.replace("_", " ").title()

    with c_map:
        with st.container(border=True):
            st.subheader("Column Mapping")
            if matched:
                st.success(f"Loaded **{uploaded.name}** ({len(df)} rows) • Matched **{matched['bank_profile']}**.")
            else:
                st.success(f"Loaded **{uploaded.name}** ({len(df)} rows detected).")

            with st.form("column_mapping_form"):
                bank_profile = st.text_input(
                    "Bank / Account Name",
                    value=default_profile,
                    max_chars=60,
                )

                none_opt = "(None)"
                optional_cols = [none_opt] + cols

                def _idx(col_name: str | None, options: list[str], fallback: int = 0) -> int:
                    if col_name and col_name in options:
                        return options.index(col_name)
                    return fallback

                mc1, mc2 = st.columns(2)
                with mc1:
                    date_col = st.selectbox(
                        "Date Column *",
                        options=cols,
                        index=_idx(matched["date_col"] if matched else suggestions["date_col"], cols, 0),
                    )
                    debit_choice = st.selectbox(
                        "Debit / Withdrawal Column",
                        options=optional_cols,
                        index=_idx(
                            matched["debit_col"] if matched else suggestions["debit_col"],
                            optional_cols,
                            0,
                        ),
                    )
                with mc2:
                    desc_col = st.selectbox(
                        "Description Column *",
                        options=cols,
                        index=_idx(
                            matched["description_col"] if matched else suggestions["description_col"],
                            cols,
                            min(1, len(cols) - 1),
                        ),
                    )
                    credit_choice = st.selectbox(
                        "Credit / Deposit Column",
                        options=optional_cols,
                        index=_idx(
                            matched["credit_col"] if matched else suggestions["credit_col"],
                            optional_cols,
                            0,
                        ),
                    )

                remember = st.checkbox("Remember this column mapping for future uploads", value=True)
                submitted = st.form_submit_button("Import Statement", type="primary", use_container_width=True)

    st.subheader("Sample Preview")
    preview_cols = [{"key": c, "label": c, "align": "left", "kind": "text"} for c in cols]
    preview_rows = df.head(5).to_dict(orient="records")
    st.markdown(render_styled_table_html(preview_cols, preview_rows), unsafe_allow_html=True)

    if submitted:
        debit_col = None if debit_choice == none_opt else debit_choice
        credit_col = None if credit_choice == none_opt else credit_choice

        try:
            prepared_rows, warnings = prepare_transactions_from_df(
                df=df,
                bank_profile=bank_profile,
                date_col=date_col,
                description_col=desc_col,
                debit_col=debit_col,
                credit_col=credit_col,
            )
            prepared_rows = categorize_prepared_rows(prepared_rows)
            if remember:
                save_column_mapping(
                    bank_profile=bank_profile,
                    date_col=date_col,
                    description_col=desc_col,
                    debit_col=debit_col,
                    credit_col=credit_col,
                    header_signature=header_sig,
                )
            result = insert_import_batch_and_transactions(
                filename=uploaded.name,
                bank_profile=bank_profile.strip(),
                rows=prepared_rows,
            )
            _clear_data_cache()
        except StatementImportError as exc:
            st.error(str(exc))
            return

        st.success(
            f"Import complete! Added **{result['imported']}** transactions "
            f"(skipped **{result['skipped']}** duplicate(s))."
        )
        if warnings:
            with st.expander(f"Row warnings ({len(warnings)})"):
                for w in warnings[:25]:
                    st.text(w)


def _render_transactions_ledger() -> None:
    st.subheader("Transactions")

    c1, c2, c3 = st.columns([2, 1, 1])
    with c1:
        search = st.text_input("Search merchant, UPI, or notes", key="tx_search")
    with c2:
        dir_filter = st.selectbox("Type", ["All", "Debit (Spending)", "Credit (Income)"], key="tx_dir")
    with c3:
        limit = st.selectbox("Show rows", [100, 250, 500, 1000], index=1, key="tx_limit")

    direction_arg = None
    if dir_filter.startswith("Debit"):
        direction_arg = "debit"
    elif dir_filter.startswith("Credit"):
        direction_arg = "credit"

    rows = _cached_transactions(
        profile_id=get_active_profile_id(),
        search=search,
        direction=direction_arg,
        limit=int(limit),
    )
    if not rows:
        st.info("No transactions found yet. Upload a bank statement or click **➕ Add Cash Spending** above.")
        return

    table_cols = [
        {"key": "date", "label": "Date", "align": "left", "kind": "mono"},
        {"key": "description", "label": "Description", "align": "left", "kind": "text"},
        {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
        {"key": "account", "label": "Account", "align": "left", "kind": "text"},
        {"key": "amount", "label": "Amount", "align": "right", "kind": "amount", "tone_key": "amt_tone"},
    ]
    table_rows = [
        {
            "date": format_date_display(r["tx_date"]),
            "description": mask_sensitive_numbers(r["description"]),
            "category": r["category"],
            "account": r["bank_profile"] or r["source_type"],
            "amount": (
                f"+{paise_to_inr(r['amount_paise'])}"
                if r["direction"] == "credit"
                else f"-{paise_to_inr(r['amount_paise'])}"
            ),
            "amt_tone": "credit" if r["direction"] == "credit" else "debit_neg",
        }
        for r in rows
    ]
    st.markdown(render_styled_table_html(table_cols, table_rows), unsafe_allow_html=True)

    st.write("")
    with st.expander("Delete a single transaction"):
        tx_choices = {
            r["id"]: (
                f"{format_date_display(r['tx_date'])} | "
                f"{mask_sensitive_numbers(r['description'])} | "
                f"{paise_to_inr(r['amount_paise'])}"
            )
            for r in rows
        }
        del_id = st.selectbox(
            "Choose transaction to remove",
            options=list(tx_choices.keys()),
            format_func=lambda tid: tx_choices[tid],
            key="delete_tx_select",
        )
        if st.button("Delete Selected Transaction", key="delete_single_tx_btn"):
            if delete_transaction(int(del_id)):
                _clear_data_cache()
                st.success("Transaction deleted.")
                st.rerun()


def _render_import_history() -> None:
    st.subheader("Import History")
    batches = _cached_batches(profile_id=get_active_profile_id())
    if not batches:
        st.info("No statements imported yet.")
        return

    for b in batches:
        with st.container(border=True):
            col1, col2 = st.columns([4, 1])
            with col1:
                st.markdown(f"**{b['filename']}** ({b['bank_profile']})")
                st.caption(
                    f"Imported: {b['rows_imported']} • Skipped duplicates: {b['rows_skipped_duplicate']} • {b['created_at']}"
                )
            with col2:
                if st.button("Undo Batch", key=f"undo_batch_{b['id']}"):
                    removed = undo_import_batch(int(b["id"]))
                    _clear_data_cache()
                    st.success(f"Removed batch and {removed} transaction(s).")
                    st.rerun()


def _get_local_ip() -> str:
    """Best-effort local LAN IP lookup without sending external traffic."""
    try:
        hostname = socket.gethostname()
        ip = socket.gethostbyname(hostname)
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "YOUR-COMPUTER-IP"


def _render_security_and_backup() -> None:
    st.subheader("Local PIN Lock, Backup Export & Multi-Device Access")

    with st.container(border=True):
        st.markdown("#### 📱 Open on Phone, iPad, or Tablet (Same Wi-Fi)")
        local_ip = _get_local_ip()
        st.caption(
            "By default, Money Tracker binds to `127.0.0.1` (this computer only) for safety. "
            "To open it from your phone, iPad, or tablet on your **home Wi-Fi**, start it with `./run_lan.sh` "
            "(and enable the App PIN Lock below first!):"
        )
        st.code(
            f"./run_lan.sh\n# Then open on your phone/iPad: http://{local_ip}:8501",
            language="bash",
        )

    st.write("")

    st.markdown("#### App PIN / Passcode Lock")
    pin_active = is_pin_enabled()
    if pin_active:
        st.success("Local PIN lock is **enabled** (hashed with scrypt + random salt).")
        with st.form("disable_or_change_pin"):
            current_pin = st.text_input("Current PIN / Passcode", type="password")
            new_pin = st.text_input("New PIN / Passcode (leave blank to disable)", type="password")
            c1, c2 = st.columns(2)
            with c1:
                update_btn = st.form_submit_button("Update PIN", type="primary")
            with c2:
                disable_btn = st.form_submit_button("Disable PIN")

        if update_btn or disable_btn:
            salt = get_setting("pin_salt") or ""
            expected = get_setting("pin_hash") or ""
            if not verify_passcode(current_pin, salt, expected):
                st.error("Current PIN is incorrect.")
            elif disable_btn:
                clear_pin()
                unlocked = set(st.session_state.get("unlocked_profiles", set()))
                unlocked.add(get_active_profile_id())
                st.session_state["unlocked_profiles"] = unlocked
                st.success("PIN lock disabled for this profile.")
                st.rerun()
            else:
                try:
                    new_salt, new_hash = hash_passcode(new_pin)
                    save_pin(new_salt, new_hash)
                    st.success("PIN updated.")
                except ValueError as exc:
                    st.error(str(exc))
    else:
        st.info("Local PIN lock is currently **off** for this profile.")
        with st.form("enable_pin_form"):
            pin1 = st.text_input("Choose a PIN / Passcode (min 4 characters)", type="password")
            pin2 = st.text_input("Confirm PIN / Passcode", type="password")
            if st.form_submit_button("Enable PIN Lock", type="primary"):
                if pin1 != pin2:
                    st.error("PINs do not match.")
                else:
                    try:
                        salt_hex, hash_hex = hash_passcode(pin1)
                        save_pin(salt_hex, hash_hex)
                        unlocked = set(st.session_state.get("unlocked_profiles", set()))
                        unlocked.add(get_active_profile_id())
                        st.session_state["unlocked_profiles"] = unlocked
                        st.success("PIN lock enabled for this profile!")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    st.divider()

    active_pid = get_active_profile_id()
    active_prof = get_profile(active_pid)
    if active_prof:
        st.markdown("#### Profile Settings")
        with st.form("rename_profile_form"):
            pc1, pc2 = st.columns([2, 1])
            with pc1:
                new_pname = st.text_input("Profile Name", value=active_prof["display_name"], max_chars=40)
            with pc2:
                av_idx = PROFILE_AVATARS.index(active_prof["avatar"]) if active_prof["avatar"] in PROFILE_AVATARS else 0
                new_pavatar = st.selectbox("Avatar", PROFILE_AVATARS, index=av_idx)
            if st.form_submit_button("Update Profile"):
                try:
                    rename_profile(active_pid, new_pname, new_pavatar)
                    _clear_data_cache()
                    st.success("Profile updated!")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        if active_pid != "default":
            with st.expander(f"Delete Profile '{active_prof['display_name']}'"):
                st.warning("This permanently deletes this profile and all of its private transactions and receipts.")
                del_prof_confirm = st.text_input("Type DELETE to delete this profile", key="del_prof_confirm")
                if st.button("Delete This Profile", key="delete_profile_btn"):
                    if del_prof_confirm.strip() != "DELETE":
                        st.error("Please type DELETE in all caps to confirm.")
                    else:
                        delete_profile(active_pid)
                        st.session_state["active_profile_id"] = "default"
                        _clear_data_cache()
                        st.success("Profile deleted.")
                        st.rerun()

    st.divider()

    st.markdown("#### Local Backup Export")
    csv_bytes = export_transactions_csv_bytes()
    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            "Download Transactions CSV Backup",
            data=csv_bytes,
            file_name=f"money_tracker_{active_pid}_{date.today().isoformat()}.csv",
            mime="text/csv",
        )
    with c2:
        db_file = Path(get_active_db_path())
        if db_file.exists():
            st.download_button(
                "Download SQLite Database (.db)",
                data=db_file.read_bytes(),
                file_name=f"money_tracker_{active_pid}_{date.today().isoformat()}.db",
                mime="application/octet-stream",
            )

    st.divider()

    st.markdown("#### Danger Zone: Delete This Profile's Data")
    st.warning("This permanently deletes all imported transactions, cash entries, import history, saved mappings, subscriptions, and receipts in the active profile.")
    confirm_text = st.text_input("Type DELETE to confirm", key="confirm_wipe_input")
    keep_pin_opt = st.checkbox("Keep this profile's PIN lock enabled", value=True, key="keep_pin_on_wipe")
    if st.button("Confirm Delete All Data", type="secondary"):
        if confirm_text.strip() != "DELETE":
            st.error("Please type DELETE in all caps to confirm.")
        else:
            delete_all_financial_data(keep_pin=keep_pin_opt)
            _clear_data_cache()
            st.success("All financial data in this profile has been deleted.")
            st.rerun()
