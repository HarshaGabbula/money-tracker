"""Streamlit UI for Monthly Summary matching Stitch Design System."""

from __future__ import annotations

import html

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from config.defaults import CATEGORIES
from config.theme import (
    CATEGORY_STYLE,
    budget_bar_color,
    category_badge_html,
    category_color_map,
    category_label,
    render_empty_state_html,
    render_kpi_grid_html,
    render_progress_bar_html,
    render_styled_table_html,
    status_pill_html,
)
from db.repositories import (
    get_category_budgets,
    get_savings_goal_paise,
    set_category_budget,
    set_savings_goal_paise,
)
from services.analytics import (
    format_month_label,
    get_available_months,
    get_month_summary,
    get_month_transactions,
    get_monthly_trend,
)
from services.demo_loader import load_demo_sample_data
from services.formatting import (
    format_date_display,
    mask_sensitive_numbers,
    paise_to_inr,
    parse_amount_to_paise,
)
from views.import_view import open_cash_spending_dialog


def _format_mom_pill(delta_paise: int, pct: float | None, invert: bool = False) -> tuple[str, str]:
    if pct is None:
        return ("New", "neutral")
    sign = "+" if pct > 0 else ""
    text = f"{sign}{pct:.0f}% vs last mo"
    if delta_paise == 0:
        return ("0% vs last mo", "neutral")
    is_good = (delta_paise < 0) if invert else (delta_paise > 0)
    return (text, "success" if is_good else "danger")


def _kpi_card_html(title: str, value: str, pill_text: str, pill_tone: str) -> str:
    pill = status_pill_html(pill_text, tone=pill_tone)
    return (
        "<div class='mt-card' style='height:100%;'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;'>"
        f"<div class='mt-kpi-label' style='margin:0;'>{html.escape(title)}</div>"
        f"{pill}"
        "</div>"
        f"<div class='mt-kpi-value'>{html.escape(value)}</div>"
        "</div>"
    )


def render_summary_page() -> None:
    h_left, h_right = st.columns([3, 1.2])
    with h_left:
        st.header("Monthly Summary")
        st.caption("Track income, spending breakdown, category budgets, and savings goals.")
    with h_right:
        st.write("")
        if st.button("➕ Add Cash Spending", type="primary", key="summary_add_cash_btn", use_container_width=True):
            open_cash_spending_dialog()

    months = get_available_months()
    if not months:
        st.markdown(
            render_empty_state_html(
                "✨",
                "Welcome! Ready to track your money",
                "Upload your bank statement in Import & Transactions, or load realistic Indian UPI sample data in one click.",
            ),
            unsafe_allow_html=True,
        )
        st.write("")
        _, c_btn, _ = st.columns([1, 1.5, 1])
        with c_btn:
            if st.button("🚀 Load Sample Data", type="primary", key="summary_load_demo_btn", use_container_width=True):
                res = load_demo_sample_data()
                st.cache_data.clear()
                st.success(
                    f"Loaded {res['imported']} sample transactions and {res['subscriptions_added']} subscriptions!"
                )
                st.rerun()
        return

    c_sel, c_note = st.columns([1.2, 2.5])
    with c_sel:
        selected_ym = st.selectbox(
            "Viewing period",
            options=months,
            format_func=format_month_label,
            index=0,
        )

    summary = get_month_summary(selected_ym)
    trend = get_monthly_trend()

    with c_note:
        st.write("")
        if summary["transfer_paise"] > 0:
            st.caption(
                f"💸 Self-transfers ({paise_to_inr(summary['transfer_paise'])} in {summary['month_label']}) "
                "are excluded from Income & Spent."
            )

    # 3 Big Summary Cards: 💰 Income, 💸 Spent, 🐷 Saved (responsive CSS Grid)
    inc_pill, inc_tone = _format_mom_pill(summary["income_delta_paise"], summary["income_pct_change"], invert=False)
    spd_pill, spd_tone = _format_mom_pill(summary["spending_delta_paise"], summary["spending_pct_change"], invert=True)
    sav_pill = f"{summary['savings_rate_pct']:.1f}% rate"
    sav_tone = "secondary" if summary["savings_rate_pct"] >= 20 else "warning"

    st.markdown(
        render_kpi_grid_html(
            [
                {
                    "title": "💰 Income",
                    "value": paise_to_inr(summary["income_paise"]),
                    "pill_text": inc_pill,
                    "pill_tone": inc_tone,
                },
                {
                    "title": "💸 Spent",
                    "value": paise_to_inr(summary["spending_paise"]),
                    "pill_text": spd_pill,
                    "pill_tone": spd_tone,
                },
                {
                    "title": "🐷 Saved",
                    "value": paise_to_inr(summary["savings_paise"]),
                    "pill_text": sav_pill,
                    "pill_tone": sav_tone,
                },
            ]
        ),
        unsafe_allow_html=True,
    )

    st.write("")

    # Monthly Savings Goal Card
    goal_paise = get_savings_goal_paise()
    saved_paise = summary["savings_paise"]
    goal_pct = (saved_paise / goal_paise * 100.0) if goal_paise > 0 else 0.0
    if goal_pct >= 100.0:
        goal_pill = status_pill_html("Goal exceeded", "success")
        goal_bar_clr = "#16A34A"
    elif goal_pct >= 50.0:
        goal_pill = status_pill_html("On track", "primary")
        goal_bar_clr = "#5300B7"
    else:
        goal_pill = status_pill_html("In progress", "warning")
        goal_bar_clr = "#EAB308"

    goal_right = f"{paise_to_inr(saved_paise)} / {paise_to_inr(goal_paise)}"
    st.markdown(
        render_progress_bar_html(
            "<span>🐷 Monthly Savings Goal</span>",
            goal_right,
            max(0.0, goal_pct),
            goal_bar_clr,
            pill_html=goal_pill,
        ),
        unsafe_allow_html=True,
    )

    with st.expander("Update Monthly Savings Goal"):
        with st.form("update_goal_form"):
            goal_in = st.text_input(
                "Monthly Savings Goal (₹)",
                value=paise_to_inr(goal_paise, include_symbol=False),
            )
            if st.form_submit_button("Save Goal", type="primary"):
                new_goal = parse_amount_to_paise(goal_in)
                if new_goal is None:
                    st.error("Please enter a valid positive amount in ₹.")
                else:
                    set_savings_goal_paise(new_goal)
                    st.success(f"Updated savings goal to {paise_to_inr(new_goal)}.")
                    st.rerun()

    st.write("")

    # "Where did my money go?" Donut Chart + Top 3 Categories
    breakdown = summary["category_breakdown"]
    active_cats = [b for b in breakdown if b["current_paise"] > 0]
    color_map = category_color_map()

    c_donut, c_top3 = st.columns([1.25, 1], gap="large")
    with c_donut:
        with st.container(border=True):
            st.subheader("Where did my money go?")
            if active_cats:
                donut_df = pd.DataFrame(
                    [
                        {
                            "CategoryLabel": category_label(b["category"]),
                            "Amount (₹)": b["current_paise"] / 100.0,
                        }
                        for b in active_cats
                    ]
                )
                fig_donut = px.pie(
                    donut_df,
                    names="CategoryLabel",
                    values="Amount (₹)",
                    hole=0.58,
                    color="CategoryLabel",
                    color_discrete_map=color_map,
                )
                fig_donut.update_traces(
                    textposition="inside",
                    textinfo="percent",
                    hovertemplate="%{label}<br>₹%{value:,.2f} (%{percent})<extra></extra>",
                )
                fig_donut.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    margin=dict(l=6, r=6, t=6, b=40),
                    height=350,
                    legend=dict(
                        orientation="h",
                        yanchor="top",
                        y=-0.06,
                        xanchor="center",
                        x=0.5,
                        font=dict(color="#1D1A24"),
                    ),
                    annotations=[
                        dict(
                            text=(
                                "<span style='font-size:11px;color:#4A4455;'>Total Spent</span><br>"
                                f"<b style='font-size:15px;color:#1D1A24;'>{paise_to_inr(summary['spending_paise'])}</b>"
                            ),
                            x=0.5,
                            y=0.5,
                            showarrow=False,
                            xanchor="center",
                            yanchor="middle",
                        )
                    ],
                )
                st.plotly_chart(fig_donut, use_container_width=True)
            else:
                st.info("No spending recorded for this month.")

    with c_top3:
        st.subheader("Top 3 Categories")
        top3 = active_cats[:3]
        if not top3:
            st.caption("No category spending yet this month.")
        else:
            for rank, item in enumerate(top3, start=1):
                cat = item["category"]
                style = CATEGORY_STYLE.get(cat, CATEGORY_STYLE["Other"])
                badge = category_badge_html(cat)
                st.markdown(
                    f"<div class='mt-card' style='margin-bottom:12px;background:{style['bg']}E6;"
                    f"border-left:5px solid {style['color']};padding:14px 16px;'>"
                    "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;'>"
                    f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:nowrap;'>{badge}"
                    f"<span style='font-size:0.80rem;font-weight:700;color:{style['text']};white-space:nowrap;'>#{rank} • {item['share_pct']:.1f}%</span></div>"
                    f"<div class='mt-num' style='font-family:Alata,sans-serif;font-size:1.10rem;color:{style['text']};white-space:nowrap;'>"
                    f"{html.escape(paise_to_inr(item['current_paise']))}</div>"
                    "</div></div>",
                    unsafe_allow_html=True,
                )

    st.write("")

    # Monthly Budgets (green <70%, yellow 70-100%, red >100%)
    bh_left, bh_right = st.columns([2, 1])
    with bh_left:
        st.subheader("Monthly Budgets")
    with bh_right:
        st.caption("🟢 <70% • 🟡 70–100% • 🔴 >100%")

    budgets = get_category_budgets()
    spending_cats = [c for c in CATEGORIES if c not in ("Income", "Transfers")]
    spent_map = {b["category"]: b["current_paise"] for b in breakdown}
    shown_budget_cats = [c for c in spending_cats if budgets.get(c, 0) > 0 and (spent_map.get(c, 0) > 0 or budgets.get(c, 0) > 0)]

    budget_cards_html: list[str] = []
    for cat in shown_budget_cats:
        limit_p = budgets.get(cat, 0)
        if limit_p <= 0:
            continue
        spent_p = spent_map.get(cat, 0)
        pct = (spent_p / limit_p) * 100.0
        bar_clr = budget_bar_color(pct)
        tone = "success" if pct < 70 else ("warning" if pct <= 100 else "danger")
        pct_pill = status_pill_html(f"{pct:.0f}%", tone=tone)
        budget_cards_html.append(
            render_progress_bar_html(
                category_badge_html(cat),
                f"{paise_to_inr(spent_p)} / {paise_to_inr(limit_p)}",
                pct,
                bar_clr,
                pill_html=pct_pill,
                margin_bottom="0",
            )
        )
    if budget_cards_html:
        st.markdown("<div class='mt-budget-grid'>" + "".join(budget_cards_html) + "</div>", unsafe_allow_html=True)

    with st.expander("Edit Category Budgets"):
        with st.form("edit_budgets_form"):
            edit_cols = st.columns(3)
            new_inputs: dict[str, str] = {}
            for idx, cat in enumerate(spending_cats):
                with edit_cols[idx % 3]:
                    new_inputs[cat] = st.text_input(
                        category_label(cat),
                        value=paise_to_inr(budgets.get(cat, 0), include_symbol=False),
                        key=f"budget_in_{cat}",
                    )
            if st.form_submit_button("Save Budgets", type="primary"):
                for cat, raw in new_inputs.items():
                    if not raw.strip() or raw.strip() in {"0", "0.00"}:
                        set_category_budget(cat, 0)
                    else:
                        parsed = parse_amount_to_paise(raw)
                        if parsed is not None:
                            set_category_budget(cat, parsed)
                st.success("Saved monthly budgets!")
                st.rerun()

    st.write("")

    # Monthly Income vs Spending Trend
    if trend:
        with st.container(border=True):
            st.subheader("Monthly Income vs. Spending")
            trend_df = pd.DataFrame(
                [
                    {
                        "Month": t["month_label"],
                        "Income (₹)": t["income_paise"] / 100.0,
                        "Spending (₹)": t["spending_paise"] / 100.0,
                    }
                    for t in trend
                ]
            )
            fig_trend = go.Figure(
                data=[
                    go.Bar(name="💰 Income", x=trend_df["Month"], y=trend_df["Income (₹)"], marker_color="#22C55E"),
                    go.Bar(name="💸 Spent", x=trend_df["Month"], y=trend_df["Spending (₹)"], marker_color="#EC4899"),
                ]
            )
            fig_trend.update_layout(
                barmode="group",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(255,255,255,0.55)",
                margin=dict(l=10, r=10, t=10, b=10),
                height=310,
                yaxis_title="Amount (₹)",
            )
            st.plotly_chart(fig_trend, use_container_width=True)

    st.write("")

    # Month-over-Month Comparison Table (colored badges, no ID, right-aligned ₹)
    st.subheader(f"Month-over-Month Comparison ({summary['month_label']} vs. {summary['prev_month_label']})")
    if breakdown:
        comp_cols = [
            {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
            {"key": "prev", "label": summary["prev_month_label"], "align": "right", "kind": "amount"},
            {"key": "curr", "label": summary["month_label"], "align": "right", "kind": "amount"},
            {"key": "diff", "label": "Difference", "align": "right", "kind": "amount", "tone_key": "diff_tone"},
            {"key": "share", "label": "Share", "align": "right", "kind": "mono"},
        ]
        comp_rows = []
        for b in breakdown:
            delta_p = b["delta_paise"]
            sign = "+" if delta_p > 0 else ""
            comp_rows.append(
                {
                    "category": b["category"],
                    "prev": paise_to_inr(b["prev_paise"]),
                    "curr": paise_to_inr(b["current_paise"]),
                    "diff": f"{sign}{paise_to_inr(delta_p)}",
                    "diff_tone": "debit_neg" if delta_p > 0 else ("credit" if delta_p < 0 else ""),
                    "share": f"{b['share_pct']:.1f}%",
                }
            )
        st.markdown(render_styled_table_html(comp_cols, comp_rows), unsafe_allow_html=True)

    st.write("")
    st.subheader("Inspect Month Transactions")
    cat_choices = ["All"] + [b["category"] for b in breakdown]
    selected_cat = st.selectbox(
        "Filter Category",
        options=cat_choices,
        format_func=lambda c: "All Categories" if c == "All" else category_label(c),
        key="summary_drill_cat",
    )
    txs = get_month_transactions(selected_ym, category=selected_cat)
    tx_cols = [
        {"key": "date", "label": "Date", "align": "left", "kind": "mono"},
        {"key": "description", "label": "Description", "align": "left", "kind": "text"},
        {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
        {"key": "amount", "label": "Amount", "align": "right", "kind": "amount", "tone_key": "amt_tone"},
    ]
    tx_rows = [
        {
            "date": format_date_display(t["tx_date"]),
            "description": mask_sensitive_numbers(t["description"]),
            "category": t["category"],
            "amount": (
                f"+{paise_to_inr(t['amount_paise'])}"
                if t["direction"] == "credit"
                else f"-{paise_to_inr(t['amount_paise'])}"
            ),
            "amt_tone": "credit" if t["direction"] == "credit" else "debit_neg",
        }
        for t in txs
    ]
    st.markdown(
        render_styled_table_html(tx_cols, tx_rows, "No transactions in this category for the selected month."),
        unsafe_allow_html=True,
    )
