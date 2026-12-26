"""Personalized, data-driven saving tips with transparent calculation breakdowns."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from db.database import DEFAULT_DB_PATH
from db.repositories import get_subscriptions
from services.alerts import (
    find_category_spikes,
    find_duplicate_charges,
    find_frequent_small_purchases,
    find_overlapping_subscriptions,
)
from services.analytics import get_month_summary
from services.formatting import format_date_display, paise_to_inr
from services.subscriptions import monthly_equivalent_paise


def generate_saving_tips(ym: str, db_path: Path | None = None) -> dict[str, Any]:
    """Generate specific saving tips for a month, each with exact ₹ savings and formula."""
    summary = get_month_summary(ym, db_path=db_path)
    tips: list[dict[str, Any]] = []

    # 1. Duplicate charge recovery
    for dup in find_duplicate_charges(ym=ym, db_path=db_path):
        amt = int(dup["amount_paise"])
        tips.append(
            {
                "title": f"Dispute or verify duplicate {dup['merchant']} charge",
                "tag": "Duplicate Check",
                "monthly_savings_paise": amt,
                "yearly_savings_paise": amt,  # one-time recovery
                "is_recurring": False,
                "how_calculated": (
                    f"Found two identical {paise_to_inr(amt)} debit charges for {dup['merchant']} "
                    f"({format_date_display(dup['first_date'])} and {format_date_display(dup['second_date'])}, "
                    f"IDs #{dup['tx_ids'][0]} & #{dup['tx_ids'][1]}). Recovering 1 duplicate = {paise_to_inr(amt)}."
                ),
            }
        )

    # 2. Overlapping subscriptions of the same type
    active_subs = get_subscriptions(active_only=True, db_path=db_path)
    for overlap in find_overlapping_subscriptions(db_path=db_path):
        matching = [s for s in active_subs if s["sub_type"] == overlap["sub_type"]]
        matching_sorted = sorted(
            matching,
            key=lambda s: monthly_equivalent_paise(int(s["amount_paise"]), s["billing_cycle"]),
            reverse=True,
        )
        if len(matching_sorted) >= 2:
            keep = matching_sorted[0]
            drop = matching_sorted[1:]
            drop_monthly = sum(
                monthly_equivalent_paise(int(s["amount_paise"]), s["billing_cycle"]) for s in drop
            )
            drop_names = ", ".join(s["name"] for s in drop)
            tips.append(
                {
                    "title": f"Consolidate {overlap['sub_type']} subscriptions",
                    "tag": "Subscriptions",
                    "monthly_savings_paise": drop_monthly,
                    "yearly_savings_paise": drop_monthly * 12,
                    "is_recurring": True,
                    "how_calculated": (
                        f"You have {overlap['count']} active {overlap['sub_type']} plans "
                        f"({', '.join(overlap['names'])}). Keeping {keep['name']} and pausing {drop_names} "
                        f"saves {paise_to_inr(drop_monthly)}/month × 12 = {paise_to_inr(drop_monthly * 12)}/year."
                    ),
                }
            )

    # 3. Category spending spikes (>25% above 3-month average)
    spiked_cats: set[str] = set()
    for spike in find_category_spikes(ym=ym, db_path=db_path):
        cat = spike["category"]
        spiked_cats.add(cat)
        excess = int(spike["excess_paise"])
        tips.append(
            {
                "title": f"Bring {cat} spending back to your {spike['months_in_avg']}-month average",
                "tag": cat,
                "monthly_savings_paise": excess,
                "yearly_savings_paise": excess * 12,
                "is_recurring": True,
                "how_calculated": (
                    f"{cat} in {summary['month_label']} is {paise_to_inr(spike['current_paise'])} vs. "
                    f"your {spike['months_in_avg']}-month average of {paise_to_inr(spike['avg_3m_paise'])} "
                    f"(+{spike['pct_over']:.1f}%). Reducing back to average saves "
                    f"{paise_to_inr(spike['current_paise'])} − {paise_to_inr(spike['avg_3m_paise'])} = "
                    f"{paise_to_inr(excess)}/month."
                ),
            }
        )

    # 4. Frequent small purchases (40% cutback target)
    for small in find_frequent_small_purchases(ym=ym, db_path=db_path):
        total = int(small["total_paise"])
        cut_visits = max(1, round(small["count"] * 0.4))
        saved_monthly = round(cut_visits * int(small["avg_paise"]))
        tips.append(
            {
                "title": f"Cut back frequent small {small['merchant']} purchases",
                "tag": small["category"],
                "monthly_savings_paise": saved_monthly,
                "yearly_savings_paise": saved_monthly * 12,
                "is_recurring": True,
                "how_calculated": (
                    f"{small['count']} purchases at {small['merchant']} averaging "
                    f"{paise_to_inr(small['avg_paise'])} totaled {paise_to_inr(total)} this month. "
                    f"Skipping {cut_visits} visit(s)/month saves {cut_visits} × "
                    f"{paise_to_inr(small['avg_paise'])} = {paise_to_inr(saved_monthly)}/month "
                    f"({paise_to_inr(saved_monthly * 12)}/year)."
                ),
            }
        )

    # 5. Discretionary Food / Shopping 20% trim if > 15% of spending and not already spiked
    total_spending = summary["spending_paise"]
    if total_spending > 0:
        for b in summary["category_breakdown"]:
            cat = b["category"]
            if cat in ("Food", "Shopping", "Entertainment") and cat not in spiked_cats:
                amt = int(b["current_paise"])
                if amt >= 100_000 and b["share_pct"] >= 15.0:  # >= ₹1,000 and >= 15% share
                    saved = round(amt * 0.20)
                    tips.append(
                        {
                            "title": f"Trim {cat} spending by 20%",
                            "tag": cat,
                            "monthly_savings_paise": saved,
                            "yearly_savings_paise": saved * 12,
                            "is_recurring": True,
                            "how_calculated": (
                                f"{cat} is {b['share_pct']:.1f}% of your {summary['month_label']} spending "
                                f"({paise_to_inr(amt)}). A 20% reduction = 0.20 × {paise_to_inr(amt)} = "
                                f"{paise_to_inr(saved)}/month ({paise_to_inr(saved * 12)}/year)."
                            ),
                        }
                    )

    tips.sort(key=lambda t: -t["monthly_savings_paise"])
    total_monthly_paise = sum(t["monthly_savings_paise"] for t in tips)
    total_yearly_paise = sum(t["yearly_savings_paise"] for t in tips)

    return {
        "month": ym,
        "month_label": summary["month_label"],
        "tips": tips,
        "total_monthly_savings_paise": total_monthly_paise,
        "total_yearly_savings_paise": total_yearly_paise,
    }
