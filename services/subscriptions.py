"""Subscription cost calculations and recurring payment detection from statements."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from db.database import DEFAULT_DB_PATH, get_connection, init_db
from db.repositories import get_subscriptions
from services.categorizer import extract_merchant_keyword

_TYPE_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("NETFLIX", "HOTSTAR", "PRIME VIDEO", "SONY", "ZEE5", "YOUTUBE"), "Video Streaming"),
    (("SPOTIFY", "APPLE MUSIC", "GAANA", "JIOSAAVN", "WYNK"), "Music"),
    (("GOOGLE ONE", "ICLOUD", "DROPBOX", "ADOBE", "MICROSOFT", "NOTION", "GITHUB"), "Cloud & Software"),
    (("CULT", "GYM", "FIT", "STRAVA"), "Fitness"),
    (("KINDLE", "NEWS", "TIMES", "HINDU", "MEDIUM", "SUBSTACK"), "News & Reading"),
    (("AIRTEL", "JIO", "VODAFONE", "POSTPAID", "BROADBAND", "FIBER"), "Telecom"),
]


def monthly_equivalent_paise(amount_paise: int, billing_cycle: str) -> int:
    """Normalize a subscription amount to its monthly cost in paise."""
    if billing_cycle == "weekly":
        return round(amount_paise * 52 / 12)
    if billing_cycle == "quarterly":
        return round(amount_paise / 3)
    if billing_cycle == "yearly":
        return round(amount_paise / 12)
    return int(amount_paise)


def yearly_equivalent_paise(amount_paise: int, billing_cycle: str) -> int:
    """Normalize a subscription amount to its annual cost in paise."""
    if billing_cycle == "weekly":
        return int(amount_paise * 52)
    if billing_cycle == "quarterly":
        return int(amount_paise * 4)
    if billing_cycle == "yearly":
        return int(amount_paise)
    return int(amount_paise * 12)


def infer_subscription_type(name: str) -> str:
    upper = (name or "").upper()
    for kws, sub_type in _TYPE_KEYWORDS:
        if any(kw in upper for kw in kws):
            return sub_type
    return "Other"


def estimate_next_due_date(last_date_iso: str, billing_cycle: str) -> str:
    """Estimate the next due date from the most recent payment date."""
    try:
        dt = datetime.strptime(last_date_iso[:10], "%Y-%m-%d").date()
    except ValueError:
        return date.today().isoformat()

    days_map = {
        "weekly": 7,
        "monthly": 30,
        "quarterly": 90,
        "yearly": 365,
    }
    return (dt + timedelta(days=days_map.get(billing_cycle, 30))).isoformat()


def _classify_interval(median_days: float) -> str | None:
    if 5 <= median_days <= 9:
        return "weekly"
    if 25 <= median_days <= 35:
        return "monthly"
    if 80 <= median_days <= 100:
        return "quarterly"
    if 350 <= median_days <= 380:
        return "yearly"
    return None


def detect_recurring_payments(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Detect recurring debit payments from imported statements not yet in subscriptions."""
    init_db(db_path)
    existing_subs = get_subscriptions(active_only=False, db_path=db_path)
    existing_names = {s["name"].upper().strip() for s in existing_subs}

    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT tx_date, description, amount_paise, category
            FROM transactions
            WHERE direction = 'debit' AND is_transfer = 0 AND category != 'Transfers'
            ORDER BY tx_date ASC
            """
        ).fetchall()

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        merchant = extract_merchant_keyword(r["description"])
        if len(merchant) < 2:
            continue
        grouped[merchant].append(dict(r))

    detected: list[dict[str, Any]] = []
    for merchant, txs in grouped.items():
        if len(txs) < 2:
            continue
        # Skip if already tracked as a subscription
        if any(merchant in name or name in merchant for name in existing_names):
            continue

        # Deduplicate same-day identical charges before checking intervals
        unique_dates = sorted({t["tx_date"] for t in txs})
        if len(unique_dates) < 2:
            continue

        dates_dt = [datetime.strptime(d, "%Y-%m-%d").date() for d in unique_dates]
        gaps = [(dates_dt[i] - dates_dt[i - 1]).days for i in range(1, len(dates_dt))]
        med_gap = median(gaps)
        cycle = _classify_interval(med_gap)
        if not cycle:
            continue

        amounts = [int(t["amount_paise"]) for t in txs]
        med_amt = median(amounts)
        if med_amt <= 0:
            continue

        # Amounts must be reasonably consistent (±15% of median)
        if any(abs(a - med_amt) / med_amt > 0.15 for a in amounts):
            continue

        last_date = unique_dates[-1]
        detected.append(
            {
                "merchant": merchant.title(),
                "merchant_key": merchant,
                "amount_paise": int(round(med_amt)),
                "billing_cycle": cycle,
                "sub_type": infer_subscription_type(merchant),
                "occurrences": len(unique_dates),
                "last_paid_date": last_date,
                "next_due_date": estimate_next_due_date(last_date, cycle),
            }
        )

    detected.sort(key=lambda d: (-d["occurrences"], -d["amount_paise"]))
    return detected
