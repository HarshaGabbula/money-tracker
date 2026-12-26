"""Streamlit UI for Subscriptions Management, Recurring Detection, and Waste Alerts."""

from __future__ import annotations

import html
from datetime import date

import streamlit as st

from config.defaults import BILLING_CYCLES, SUBSCRIPTION_TYPES
from config.theme import (
    category_badge_html,
    render_kpi_grid_html,
    render_styled_table_html,
    status_pill_html,
)
from db.repositories import (
    add_subscription,
    delete_subscription,
    get_subscriptions,
    toggle_subscription_active,
)
from services.alerts import get_all_waste_alerts
from services.analytics import format_month_label, get_available_months
from services.formatting import (
    format_date_display,
    paise_to_inr,
    parse_amount_to_paise,
)
from services.subscriptions import (
    detect_recurring_payments,
    monthly_equivalent_paise,
    yearly_equivalent_paise,
)


def _clear_cache() -> None:
    st.cache_data.clear()


def render_subscriptions_and_alerts_page() -> None:
    st.header("Subscriptions & Waste Alerts")
    st.caption("Spot duplicate charges, track recurring plans, and catch spending spikes early.")

    tab_alerts, tab_subs = st.tabs(["Waste Alerts", "Subscriptions"])

    with tab_alerts:
        _render_waste_alerts()

    with tab_subs:
        _render_subscriptions_manager()


def _render_waste_alerts() -> None:
    st.subheader("Monthly Waste Alerts")
    months = get_available_months()
    if not months:
        st.info("Import a bank statement first to see waste alerts for your spending.")
        return

    selected_ym = st.selectbox(
        "Check Alerts for Month",
        options=months,
        format_func=format_month_label,
        index=0,
        key="alerts_month_select",
    )

    alerts = get_all_waste_alerts(selected_ym)
    if alerts["total_alerts"] == 0:
        st.success(f"All clear in **{format_month_label(selected_ym)}** — no duplicate charges or surprises spotted!")
    else:
        st.info(
            f"Spot-check: found **{alerts['total_alerts']}** helpful heads-up(s) in **{format_month_label(selected_ym)}**."
        )

    # 1. Possible Duplicate Charges
    st.markdown("#### 1. Possible Duplicate Charges")
    dups = alerts["duplicate_charges"]
    if not dups:
        st.caption("No duplicate charges spotted.")
    else:
        for d in dups:
            date_info = (
                f"both on {format_date_display(d['first_date'])}"
                if d["days_apart"] == 0
                else f"on {format_date_display(d['first_date'])} and {format_date_display(d['second_date'])}"
            )
            st.markdown(
                "<div class='mt-card' style='margin-bottom:10px;border-left:5px solid #EAB308;'>"
                f"👀 <b>Heads up!</b> <b>{html.escape(d['merchant'])}</b> charged "
                f"<span class='mt-num'><b>{html.escape(paise_to_inr(d['amount_paise']))}</b></span> twice "
                f"({html.escape(date_info)}) — worth a quick look in your Transactions tab.</div>",
                unsafe_allow_html=True,
            )

    # 2. Overlapping Subscriptions
    st.markdown("#### 2. Similar Subscriptions")
    overlaps = alerts["overlapping_subscriptions"]
    if not overlaps:
        st.caption("No overlapping subscription types right now.")
    else:
        for o in overlaps:
            names = ", ".join(o["names"])
            st.markdown(
                "<div class='mt-card' style='margin-bottom:10px;border-left:5px solid #A855F7;'>"
                f"🔁 You have <b>{o['count']} {html.escape(o['sub_type'])}</b> plans ({html.escape(names)}) totaling "
                f"<span class='mt-num'><b>{html.escape(paise_to_inr(o['monthly_total_paise']))}/mo</b></span> "
                f"({html.escape(paise_to_inr(o['yearly_total_paise']))}/yr) — see if you still use all of them!</div>",
                unsafe_allow_html=True,
            )

    # 3. Category Spikes (>25% above 3-month average)
    st.markdown("#### 3. Categories Trending Higher")
    spikes = alerts["category_spikes"]
    if not spikes:
        st.caption("All categories are within your normal 3-month range.")
    else:
        for s in spikes:
            badge = category_badge_html(s["category"])
            pill = status_pill_html(f"+{s['pct_over']:.1f}%", tone="warning")
            st.markdown(
                "<div class='mt-card' style='margin-bottom:10px;border-left:5px solid #EC4899;'>"
                f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;'>{badge}{pill}</div>"
                f"Spent <span class='mt-num'><b>{html.escape(paise_to_inr(s['current_paise']))}</b></span> this month "
                f"(vs. {html.escape(paise_to_inr(s['avg_3m_paise']))} avg). Just a friendly heads-up in case that was a one-off!</div>",
                unsafe_allow_html=True,
            )

    # 4. Frequent Small Purchases
    st.markdown("#### 4. Little Treats That Add Up")
    small = alerts["frequent_small_purchases"]
    if not small:
        st.caption("No frequent small-purchase clusters (5+ purchases ≤ ₹300 at one spot).")
    else:
        cols = [
            {"key": "merchant", "label": "Merchant", "align": "left", "kind": "text"},
            {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
            {"key": "visits", "label": "Visits", "align": "right", "kind": "mono"},
            {"key": "avg", "label": "Avg", "align": "right", "kind": "amount"},
            {"key": "month_total", "label": "Month Total", "align": "right", "kind": "amount"},
            {"key": "yearly_pace", "label": "Yearly Pace", "align": "right", "kind": "amount"},
        ]
        rows = [
            {
                "merchant": f["merchant"],
                "category": f["category"],
                "visits": str(f["count"]),
                "avg": paise_to_inr(f["avg_paise"]),
                "month_total": paise_to_inr(f["total_paise"]),
                "yearly_pace": paise_to_inr(f["total_paise"] * 12),
            }
            for f in small
        ]
        st.markdown(render_styled_table_html(cols, rows), unsafe_allow_html=True)


def _render_subscriptions_manager() -> None:
    st.subheader("Your Subscriptions")

    subs = get_subscriptions(active_only=False)
    active_subs = [s for s in subs if s["is_active"]]
    monthly_total = sum(monthly_equivalent_paise(s["amount_paise"], s["billing_cycle"]) for s in active_subs)
    yearly_total = sum(yearly_equivalent_paise(s["amount_paise"], s["billing_cycle"]) for s in active_subs)

    st.markdown(
        render_kpi_grid_html(
            [
                {"title": "🔁 Active Subscriptions", "value": str(len(active_subs))},
                {"title": "💸 Monthly Cost", "value": paise_to_inr(monthly_total)},
                {"title": "📅 Yearly Cost", "value": paise_to_inr(yearly_total)},
            ]
        ),
        unsafe_allow_html=True,
    )

    detected = detect_recurring_payments()
    if detected:
        st.write("")
        st.markdown(f"#### Detected Recurring Payments ({len(detected)})")
        st.caption("Found automatically from your imported bank statements:")
        for idx, d in enumerate(detected):
            with st.container(border=True):
                c1, c2 = st.columns([3.2, 1.3])
                with c1:
                    st.markdown(f"**{d['merchant']}** ({d['sub_type']})")
                    st.caption(
                        f"{paise_to_inr(d['amount_paise'])} / {d['billing_cycle']} • "
                        f"Seen {d['occurrences']}× • Next est. due: {format_date_display(d['next_due_date'])}"
                    )
                with c2:
                    if st.button("Confirm & Add", type="primary", key=f"confirm_rec_{idx}_{d['merchant_key']}"):
                        add_subscription(
                            name=d["merchant"],
                            amount_paise=d["amount_paise"],
                            billing_cycle=d["billing_cycle"],
                            next_due_date=d["next_due_date"],
                            sub_type=d["sub_type"],
                            source="detected",
                        )
                        _clear_cache()
                        st.success(f"Added {d['merchant']} to subscriptions.")
                        st.rerun()

    st.write("")
    with st.container(border=True):
        st.markdown("#### Add Subscription Manually")
        with st.form("add_sub_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                name_in = st.text_input("Name *", placeholder="e.g. Netflix, Gym")
                sub_type_in = st.selectbox("Type", SUBSCRIPTION_TYPES)
            with c2:
                amt_in = st.text_input("Amount (₹) *", placeholder="e.g. 649")
                cycle_in = st.selectbox("Billing Cycle", BILLING_CYCLES, index=1)
            with c3:
                due_in = st.date_input("Next Due Date (DD/MM/YYYY)", value=date.today(), format="DD/MM/YYYY")
                notes_in = st.text_input("Notes (optional)")

            if st.form_submit_button("Add Subscription", type="primary"):
                paise = parse_amount_to_paise(amt_in)
                if not name_in.strip():
                    st.error("Please enter a subscription name.")
                elif not paise:
                    st.error("Please enter a valid positive amount in ₹.")
                else:
                    add_subscription(
                        name=name_in,
                        amount_paise=paise,
                        billing_cycle=cycle_in,
                        next_due_date=due_in.isoformat(),
                        sub_type=sub_type_in,
                        source="manual",
                        notes=notes_in.strip() or None,
                    )
                    _clear_cache()
                    st.success(f"Added subscription **{name_in.strip()}**.")
                    st.rerun()

    if subs:
        st.write("")
        st.markdown("#### Saved Subscriptions")
        sub_cols = [
            {"key": "name", "label": "Subscription", "align": "left", "kind": "text"},
            {"key": "type", "label": "Type", "align": "left", "kind": "pill", "tone_key": "type_tone"},
            {"key": "cycle", "label": "Cycle", "align": "left", "kind": "text"},
            {"key": "next_due", "label": "Next Due", "align": "left", "kind": "mono"},
            {"key": "status", "label": "Status", "align": "left", "kind": "pill", "tone_key": "st_tone"},
            {"key": "amount", "label": "Amount", "align": "right", "kind": "amount"},
            {"key": "monthly_eq", "label": "Monthly Eq.", "align": "right", "kind": "amount"},
        ]
        sub_rows = [
            {
                "name": s["name"],
                "type": s["sub_type"],
                "type_tone": "primary",
                "cycle": s["billing_cycle"].title(),
                "next_due": format_date_display(s["next_due_date"]),
                "status": "Active" if s["is_active"] else "Paused",
                "st_tone": "success" if s["is_active"] else "neutral",
                "amount": paise_to_inr(s["amount_paise"]),
                "monthly_eq": paise_to_inr(monthly_equivalent_paise(s["amount_paise"], s["billing_cycle"])),
            }
            for s in subs
        ]
        st.markdown(render_styled_table_html(sub_cols, sub_rows), unsafe_allow_html=True)

        st.write("")
        with st.expander("Pause / Resume or Delete a Subscription"):
            sub_map = {s["id"]: f"{s['name']} ({paise_to_inr(s['amount_paise'])}/{s['billing_cycle']})" for s in subs}
            sel_id = st.selectbox("Select Subscription", options=list(sub_map.keys()), format_func=lambda sid: sub_map[sid])
            sel_sub = next(s for s in subs if s["id"] == sel_id)
            b1, b2 = st.columns(2)
            with b1:
                new_state = not bool(sel_sub["is_active"])
                btn_label = "Resume Subscription" if new_state else "Pause Subscription"
                if st.button(btn_label, type="primary"):
                    toggle_subscription_active(int(sel_id), new_state)
                    _clear_cache()
                    st.rerun()
            with b2:
                if st.button("Delete Subscription"):
                    delete_subscription(int(sel_id))
                    _clear_cache()
                    st.rerun()
