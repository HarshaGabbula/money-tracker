"""Streamlit UI for Friendly, Data-Driven Saving Tips."""

from __future__ import annotations

import html

import streamlit as st

from config.theme import category_badge_html, render_kpi_grid_html, status_pill_html
from services.analytics import format_month_label, get_available_months
from services.formatting import paise_to_inr
from services.saving_tips import generate_saving_tips


def render_saving_tips_page() -> None:
    st.header("Saving Tips")
    st.caption(
        "Friendly, personalized ideas based on your real numbers — no guilt, just easy wins with clear math."
    )

    months = get_available_months()
    if not months:
        st.info("Import a bank statement or add transactions first to see personalized saving ideas.")
        return

    selected_ym = st.selectbox(
        "Viewing period",
        options=months,
        format_func=format_month_label,
        index=0,
        key="tips_month_select",
    )

    result = generate_saving_tips(selected_ym)
    tips = result["tips"]

    st.markdown(
        render_kpi_grid_html(
            [
                {"title": "💡 Quick Wins", "value": str(len(tips))},
                {"title": "🐷 Possible Monthly Save", "value": paise_to_inr(result["total_monthly_savings_paise"])},
                {"title": "✨ Yearly Impact", "value": paise_to_inr(result["total_yearly_savings_paise"])},
            ]
        ),
        unsafe_allow_html=True,
    )

    st.write("")

    if not tips:
        st.success(
            f"Looking great in **{result['month_label']}** — no easy cuts or duplicate charges popped up!"
        )
        return

    for idx, tip in enumerate(tips, start=1):
        badge = (
            category_badge_html(tip["tag"])
            if tip["tag"] != "Duplicate Check"
            else status_pill_html("👀 Quick Duplicate Check", tone="warning")
        )
        save_main = f"{paise_to_inr(tip['monthly_savings_paise'])}" + ("/mo" if tip["is_recurring"] else "")
        save_sub = f"{paise_to_inr(tip['yearly_savings_paise'])}/yr" if tip["is_recurring"] else "One-time recovery"

        st.markdown(
            "<div class='mt-card' style='margin-bottom:14px;'>"
            "<div style='display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;'>"
            "<div style='flex:1;min-width:240px;'>"
            f"<div style='margin-bottom:6px;'>{badge}</div>"
            f"<div style='font-family:Alata,sans-serif;font-size:1.15rem;color:#1D1A24;'>{idx}. {html.escape(tip['title'])}</div>"
            "</div>"
            "<div style='text-align:right;'>"
            f"<div class='mt-num' style='font-family:Alata,sans-serif;font-size:1.35rem;color:#006A61;'>{html.escape(save_main)}</div>"
            f"<div style='font-size:0.78rem;font-weight:600;color:#4A4455;'>{html.escape(save_sub)}</div>"
            "</div></div>"
            "<div style='margin-top:10px;padding:10px 14px;border-radius:12px;background:#F3EBF9;color:#1D1A24;font-size:0.88rem;'>"
            f"<b>How it's calculated:</b> {html.escape(tip['how_calculated'])}</div>"
            "</div>",
            unsafe_allow_html=True,
        )
