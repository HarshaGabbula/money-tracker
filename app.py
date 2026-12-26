"""Money Tracker — Local-first personal finance tracker with isolated user profiles."""

from __future__ import annotations

import html

import streamlit as st

from config.defaults import APP_NAME
from config.theme import inject_theme_css
from db.database import init_db, set_active_profile_context
from db.profiles import (
    PROFILE_AVATARS,
    create_profile,
    get_profile_paths,
    init_profiles_db,
    list_profiles,
)
from db.repositories import get_setting, is_pin_enabled
from services.analytics import get_latest_month_spending_badge
from services.formatting import paise_to_inr
from services.security import verify_passcode
from views.categories_view import render_categories_page
from views.import_view import render_import_and_ledger_page
from views.receipts_view import render_receipts_page
from views.subscriptions_view import render_subscriptions_and_alerts_page
from views.summary_view import render_summary_page
from views.tips_view import render_saving_tips_page

st.set_page_config(
    page_title=APP_NAME,
    page_icon="✨",
    layout="wide",
    initial_sidebar_state="expanded",
)

_NAV_ITEMS: list[tuple[str, str, str]] = [
    ("import", "📤", "Import & Transactions"),
    ("categories", "🏷️", "Categories & Rules"),
    ("summary", "🍩", "Monthly Summary"),
    ("alerts", "🔔", "Subscriptions & Alerts"),
    ("tips", "💡", "Saving Tips"),
    ("receipts", "🧾", "Receipt OCR"),
]


@st.cache_data(show_spinner=False)
def _cached_sidebar_spending(profile_id: str) -> dict:
    return get_latest_month_spending_badge()


@st.dialog("👤 Create User Profile")
def _open_create_profile_dialog() -> None:
    st.caption("Each profile has its own private database, transactions, budgets, and summary.")
    with st.form("create_profile_form"):
        name_in = st.text_input("Profile Name *", placeholder="e.g. Riya, Family, Freelance", max_chars=40)
        avatar_in = st.selectbox("Avatar", PROFILE_AVATARS, index=1)
        pin_in = st.text_input("Optional PIN / Passcode (min 4 chars)", type="password")
        pin_confirm = st.text_input("Confirm PIN (if set)", type="password")
        submitted = st.form_submit_button("Create & Switch Profile", type="primary", use_container_width=True)

    if submitted:
        if pin_in and pin_in != pin_confirm:
            st.error("PINs do not match.")
            return
        try:
            created = create_profile(
                display_name=name_in,
                avatar=avatar_in,
                passcode=pin_in.strip() or None,
            )
            st.session_state["active_profile_id"] = created["id"]
            unlocked = set(st.session_state.get("unlocked_profiles", set()))
            unlocked.add(created["id"])
            st.session_state["unlocked_profiles"] = unlocked
            st.cache_data.clear()
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def _check_pin_gate(active_profile: dict, all_profiles: list[dict]) -> bool:
    """Block access to the active profile when its PIN lock is enabled."""
    pid = active_profile["id"]
    if not is_pin_enabled():
        return True
    unlocked: set[str] = set(st.session_state.get("unlocked_profiles", set()))
    if pid in unlocked:
        return True

    st.title(f"🔒 {active_profile['avatar']} {active_profile['display_name']}")
    st.caption("This profile is locked. Enter its PIN/passcode to unlock, or switch to another profile.")

    with st.form("pin_unlock_form"):
        entered = st.text_input("PIN / Passcode", type="password")
        if st.form_submit_button("Unlock Profile", type="primary"):
            salt = get_setting("pin_salt") or ""
            expected = get_setting("pin_hash") or ""
            if verify_passcode(entered, salt, expected):
                unlocked.add(pid)
                st.session_state["unlocked_profiles"] = unlocked
                st.rerun()
            else:
                st.error("Incorrect PIN / passcode.")

    if len(all_profiles) > 1:
        st.write("")
        other_profiles = [p for p in all_profiles if p["id"] != pid]
        opts = {p["id"]: f"{p['avatar']} {p['display_name']}" for p in other_profiles}
        target = st.selectbox("Or switch to another profile", options=list(opts.keys()), format_func=lambda k: opts[k])
        if st.button("Switch Profile"):
            st.session_state["active_profile_id"] = target
            st.session_state["sidebar_profile_select"] = target
            st.rerun()

    return False


def main() -> None:
    init_profiles_db()
    inject_theme_css()

    profiles = list_profiles()
    profile_ids = [p["id"] for p in profiles]

    active_pid = st.session_state.get("active_profile_id", "default")
    if active_pid not in profile_ids:
        active_pid = profile_ids[0]
        st.session_state["active_profile_id"] = active_pid

    active_profile = next(p for p in profiles if p["id"] == active_pid)
    db_path, receipts_dir = get_profile_paths(active_pid)
    set_active_profile_context(active_pid, db_path, receipts_dir)
    init_db(db_path)

    if not _check_pin_gate(active_profile, profiles):
        return

    if "active_page" not in st.session_state:
        st.session_state["active_page"] = "summary"

    active_page = st.session_state["active_page"]

    with st.sidebar:
        st.markdown(
            "<div style='display:flex;align-items:center;gap:10px;padding:4px 4px 10px 4px;'>"
            "<div style='width:40px;height:40px;border-radius:12px;"
            "background:linear-gradient(135deg,#5300B7,#006A61);"
            "display:flex;align-items:center;justify-content:center;color:#FFF;font-size:1.15rem;"
            "box-shadow:0 4px 12px rgba(83,0,183,0.22);'>₹</div>"
            "<div>"
            f"<div style='font-family:Alata,sans-serif;font-size:1.12rem;color:#1D1A24;line-height:1.1;'>{html.escape(APP_NAME)}</div>"
            "<div style='font-size:0.74rem;font-weight:600;color:#4A4455;'>India • INR ₹ • DD/MM/YYYY</div>"
            "</div></div>",
            unsafe_allow_html=True,
        )

        # Profile Switcher & "+ New Profile"
        prof_labels = {p["id"]: f"{p['avatar']} {p['display_name']}" for p in profiles}
        if st.session_state.get("sidebar_profile_select") not in profile_ids:
            st.session_state["sidebar_profile_select"] = active_pid
        elif st.session_state.get("sidebar_profile_select") != active_pid:
            st.session_state["sidebar_profile_select"] = active_pid

        def _on_profile_change() -> None:
            st.session_state["active_profile_id"] = st.session_state["sidebar_profile_select"]

        st.selectbox(
            "Active Profile",
            options=profile_ids,
            format_func=lambda k: prof_labels[k],
            key="sidebar_profile_select",
            on_change=_on_profile_change,
        )

        if st.button("👤  New Profile", key="sidebar_new_profile_btn", use_container_width=True):
            _open_create_profile_dialog()

        st.write("")

        for key, icon, label in _NAV_ITEMS:
            is_active = active_page == key
            if st.button(
                f"{icon}  {label}",
                key=f"nav_{key}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                st.session_state["active_page"] = key
                st.rerun()

        st.write("")
        badge = _cached_sidebar_spending(profile_id=active_pid)
        st.markdown(
            "<div class='mt-card' style='padding:14px 16px;margin-top:12px;'>"
            f"<div style='font-size:0.76rem;font-weight:600;color:#4A4455;'>{html.escape(active_profile['avatar'])} {html.escape(active_profile['display_name'])} • Spending</div>"
            f"<div class='mt-num' style='font-family:Alata,sans-serif;font-size:1.45rem;color:#1D1A24;margin:4px 0;'>"
            f"{html.escape(paise_to_inr(badge['spending_paise']))}</div>"
            f"<div style='font-size:0.75rem;color:#4A4455;'>{html.escape(badge['month_label'])} • {badge['entry_count']} entries</div>"
            "</div>",
            unsafe_allow_html=True,
        )

        if is_pin_enabled():
            st.write("")
            if st.button("🔒  Lock Profile Now", key="nav_lock_btn", use_container_width=True):
                unlocked = set(st.session_state.get("unlocked_profiles", set()))
                unlocked.discard(active_pid)
                st.session_state["unlocked_profiles"] = unlocked
                st.rerun()

    if active_page == "import":
        render_import_and_ledger_page()
    elif active_page == "categories":
        render_categories_page()
    elif active_page == "summary":
        render_summary_page()
    elif active_page == "alerts":
        render_subscriptions_and_alerts_page()
    elif active_page == "tips":
        render_saving_tips_page()
    elif active_page == "receipts":
        render_receipts_page()

    st.markdown(
        f"<div class='mt-footer'>✨ Money Tracker • {html.escape(active_profile['avatar'])} {html.escape(active_profile['display_name'])} • 100% Local &amp; Private • INR (₹) • DD/MM/YYYY</div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
