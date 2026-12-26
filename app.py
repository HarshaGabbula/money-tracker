"""Money Tracker — Private, isolated personal finance workspaces."""

from __future__ import annotations

import html

import streamlit as st

from config.defaults import APP_NAME
from config.theme import inject_theme_css
from db.database import init_db, set_active_profile_context
from db.workspaces import (
    authenticate_workspace,
    create_ephemeral_demo_workspace,
    get_workspace_by_id,
    get_workspace_paths,
    has_unclaimed_legacy_local_data,
    init_workspaces_db,
    register_workspace,
)
from services.analytics import get_latest_month_spending_badge
from services.formatting import paise_to_inr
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
def _cached_sidebar_spending(workspace_id: str) -> dict:
    return get_latest_month_spending_badge()


def _sign_into_workspace(ws: dict) -> None:
    st.session_state["active_workspace_id"] = ws["id"]
    st.session_state["active_workspace_kind"] = ws["kind"]
    st.session_state["active_workspace_name"] = ws["display_name"]
    st.session_state["active_workspace_user"] = ws["username"]
    st.session_state["active_page"] = "summary"


def sign_out_workspace() -> None:
    for key in (
        "active_workspace_id",
        "active_workspace_kind",
        "active_workspace_name",
        "active_workspace_user",
    ):
        st.session_state.pop(key, None)


def _render_private_auth_gate() -> None:
    """Private landing screen — never exposes any other user's name or data."""
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.markdown(
            "<div class='mt-card' style='text-align:center;margin-bottom:18px;'>"
            "<div style='width:52px;height:52px;margin:0 auto 10px auto;border-radius:16px;"
            "background:linear-gradient(135deg,#5300B7,#006A61);display:flex;align-items:center;"
            "justify-content:center;color:#FFF;font-size:1.5rem;box-shadow:0 6px 18px rgba(83,0,183,0.22);'>₹</div>"
            f"<h1 style='margin:0 0 6px 0;font-size:1.9rem;'>{html.escape(APP_NAME)}</h1>"
            "<p style='margin:0;color:#4A4455;font-size:0.94rem;'>"
            "Private personal finance tracker • INR (₹) • DD/MM/YYYY<br>"
            "<b>Your workspace is private.</b> Other visitors cannot see your profile or transactions."
            "</p></div>",
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            st.markdown("#### 🚀 Instant Private Demo")
            st.caption(
                "Try Money Tracker with 46 sample Indian UPI/bank transactions in a separate, "
                "temporary sandbox created just for your browser session."
            )
            if st.button("🚀 Try Instant Private Demo", type="primary", use_container_width=True, key="btn_start_demo"):
                demo_ws = create_ephemeral_demo_workspace()
                _sign_into_workspace(demo_ws)
                st.rerun()

        st.write("")

        tab_signin, tab_signup = st.tabs(["🔐 Sign In", "✨ Create Private Account"])

        with tab_signin:
            with st.container(border=True):
                st.caption("Sign in to your private workspace. No profile list is shown publicly.")
                with st.form("private_signin_form"):
                    user_in = st.text_input("Username", placeholder="e.g. harsha2026")
                    pass_in = st.text_input("Passcode / Password", type="password")
                    if st.form_submit_button("Sign In to My Workspace", type="primary", use_container_width=True):
                        ws = authenticate_workspace(user_in, pass_in)
                        if not ws:
                            st.error("Invalid username or passcode.")
                        else:
                            _sign_into_workspace(ws)
                            st.rerun()

        with tab_signup:
            with st.container(border=True):
                st.caption("Create your own password-protected workspace with a separate private database.")
                legacy_available = has_unclaimed_legacy_local_data()
                with st.form("private_signup_form"):
                    disp_in = st.text_input("Your Name", placeholder="e.g. Harsha")
                    new_user_in = st.text_input("Choose a Username *", placeholder="letters, numbers, ., _, -")
                    p1 = st.text_input("Choose a Passcode / Password * (min 6 chars)", type="password")
                    p2 = st.text_input("Confirm Passcode / Password *", type="password")
                    claim_legacy = (
                        st.checkbox(
                            "Protect & attach my existing local Money Tracker transactions to this account",
                            value=True,
                        )
                        if legacy_available
                        else False
                    )
                    if st.form_submit_button("Create Private Account", type="primary", use_container_width=True):
                        if p1 != p2:
                            st.error("Passcodes do not match.")
                        else:
                            try:
                                ws = register_workspace(
                                    username=new_user_in,
                                    display_name=disp_in,
                                    passcode=p1,
                                    claim_legacy_local=claim_legacy,
                                )
                                _sign_into_workspace(ws)
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))

        st.markdown(
            "<div class='mt-footer'>🔒 Private Session Isolation • On public cloud hosting, use sample data for demos; run locally on your own computer for permanent personal banking history.</div>",
            unsafe_allow_html=True,
        )


def main() -> None:
    init_workspaces_db()
    inject_theme_css()

    wid = st.session_state.get("active_workspace_id")
    wkind = st.session_state.get("active_workspace_kind", "private")

    if not wid:
        _render_private_auth_gate()
        return

    # Verify the signed-in workspace still exists
    if wkind in ("private", "legacy"):
        ws_record = get_workspace_by_id(wid)
        if not ws_record:
            sign_out_workspace()
            _render_private_auth_gate()
            return
        wkind = ws_record["kind"]
        display_name = ws_record["display_name"]
        username = ws_record["username"]
    else:
        display_name = st.session_state.get("active_workspace_name", "Private Demo Session")
        username = "demo"

    db_path, receipts_dir = get_workspace_paths(wid, kind=wkind)
    set_active_profile_context(wid, db_path, receipts_dir)
    init_db(db_path)

    active_page = st.session_state.get("active_page", "summary")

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

        # Private identity badge (shows ONLY the current signed-in user)
        badge_icon = "🚀" if wkind == "demo" else "🔒"
        sub_line = "Temporary private demo" if wkind == "demo" else f"@{username} • Private"
        st.markdown(
            "<div class='mt-card' style='padding:10px 14px;margin-bottom:10px;'>"
            f"<div style='font-weight:700;font-size:0.90rem;color:#1D1A24;'>{badge_icon} {html.escape(display_name)}</div>"
            f"<div style='font-size:0.74rem;color:#4A4455;'>{html.escape(sub_line)}</div>"
            "</div>",
            unsafe_allow_html=True,
        )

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
        spend_badge = _cached_sidebar_spending(workspace_id=wid)
        st.markdown(
            "<div class='mt-card' style='padding:14px 16px;margin-top:8px;'>"
            "<div style='font-size:0.76rem;font-weight:600;color:#4A4455;'>This Month's Spending</div>"
            f"<div class='mt-num' style='font-family:Alata,sans-serif;font-size:1.45rem;color:#1D1A24;margin:4px 0;'>"
            f"{html.escape(paise_to_inr(spend_badge['spending_paise']))}</div>"
            f"<div style='font-size:0.75rem;color:#4A4455;'>{html.escape(spend_badge['month_label'])} • {spend_badge['entry_count']} entries</div>"
            "</div>",
            unsafe_allow_html=True,
        )

        st.write("")
        if st.button("🚪  Sign Out / Switch", key="nav_signout_btn", use_container_width=True):
            sign_out_workspace()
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
        f"<div class='mt-footer'>✨ Money Tracker • {badge_icon} {html.escape(display_name)} • Private Workspace • INR (₹) • DD/MM/YYYY</div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
