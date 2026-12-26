"""Waste alerts engine: duplicates, overlapping subscriptions, spikes, small purchases."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from config.defaults import (
    CATEGORY_SPIKE_THRESHOLD_PCT,
    DUPLICATE_WINDOW_DAYS,
    SMALL_PURCHASE_MAX_PAISE,
    SMALL_PURCHASE_MIN_COUNT,
)
from db.database import DEFAULT_DB_PATH, get_connection, init_db
from db.repositories import get_subscriptions
from services.analytics import get_month_summary, previous_month
from services.categorizer import extract_merchant_keyword
from services.subscriptions import monthly_equivalent_paise, yearly_equivalent_paise


def find_duplicate_charges(
    ym: str | None = None,
    window_days: int = DUPLICATE_WINDOW_DAYS,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Detect possible duplicate debit charges (same amount & merchant within window_days)."""
    init_db(db_path)
    query = """
        SELECT id, tx_date, description, normalized_description, amount_paise, category
        FROM transactions
        WHERE direction = 'debit' AND is_transfer = 0 AND category != 'Transfers'
    """
    params: list[Any] = []
    if ym:
        query += " AND substr(tx_date, 1, 7) = ?"
        params.append(ym)
    query += " ORDER BY tx_date ASC, id ASC"

    with get_connection(db_path) as conn:
        rows = [dict(r) for r in conn.execute(query, params).fetchall()]

    by_amt: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_amt[int(r["amount_paise"])].append(r)

    alerts: list[dict[str, Any]] = []
    seen_pairs: set[tuple[int, int]] = set()

    for amt, group in by_amt.items():
        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                pair_key = (a["id"], b["id"])
                if pair_key in seen_pairs:
                    continue
                d1 = datetime.strptime(a["tx_date"], "%Y-%m-%d").date()
                d2 = datetime.strptime(b["tx_date"], "%Y-%m-%d").date()
                days_apart = abs((d2 - d1).days)
                if days_apart > window_days:
                    continue

                m1 = extract_merchant_keyword(a["description"])
                m2 = extract_merchant_keyword(b["description"])
                if m1 and m1 == m2:
                    seen_pairs.add(pair_key)
                    alerts.append(
                        {
                            "merchant": m1.title(),
                            "amount_paise": amt,
                            "first_date": a["tx_date"],
                            "second_date": b["tx_date"],
                            "days_apart": days_apart,
                            "tx_ids": [a["id"], b["id"]],
                            "description": a["description"],
                        }
                    )
    return alerts


def find_overlapping_subscriptions(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Flag subscription types where the user has 2 or more active subscriptions."""
    subs = get_subscriptions(active_only=True, db_path=db_path)
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in subs:
        by_type[s["sub_type"]].append(s)

    overlaps: list[dict[str, Any]] = []
    for sub_type, items in by_type.items():
        if len(items) >= 2:
            monthly_total = sum(
                monthly_equivalent_paise(int(i["amount_paise"]), i["billing_cycle"]) for i in items
            )
            yearly_total = sum(
                yearly_equivalent_paise(int(i["amount_paise"]), i["billing_cycle"]) for i in items
            )
            overlaps.append(
                {
                    "sub_type": sub_type,
                    "count": len(items),
                    "names": [i["name"] for i in items],
                    "monthly_total_paise": monthly_total,
                    "yearly_total_paise": yearly_total,
                }
            )
    overlaps.sort(key=lambda o: -o["monthly_total_paise"])
    return overlaps


def find_category_spikes(
    ym: str,
    threshold_pct: float = CATEGORY_SPIKE_THRESHOLD_PCT,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Flag categories spending > threshold_pct above their prior 3-month average."""
    cur_summary = get_month_summary(ym, db_path=db_path)
    cur_by_cat = {
        b["category"]: b["current_paise"]
        for b in cur_summary["category_breakdown"]
        if b["current_paise"] > 0
    }

    # Collect up to 3 prior months that have any spending data
    prior_months: list[str] = []
    cursor = ym
    for _ in range(3):
        cursor = previous_month(cursor)
        prior_summary = get_month_summary(cursor, db_path=db_path)
        if prior_summary["spending_paise"] > 0:
            prior_months.append(cursor)

    if not prior_months:
        return []

    prior_totals: dict[str, list[int]] = defaultdict(list)
    for pm in prior_months:
        ps = get_month_summary(pm, db_path=db_path)
        p_map = {b["category"]: b["current_paise"] for b in ps["category_breakdown"]}
        for cat in cur_by_cat:
            prior_totals[cat].append(p_map.get(cat, 0))

    spikes: list[dict[str, Any]] = []
    for cat, cur_amt in cur_by_cat.items():
        hist = prior_totals.get(cat, [])
        # Require at least 1 non-zero prior month for a meaningful baseline
        if not hist or sum(hist) == 0:
            continue
        avg_paise = round(sum(hist) / len(hist))
        if avg_paise <= 0:
            continue
        excess_paise = cur_amt - avg_paise
        pct_over = ((cur_amt - avg_paise) / avg_paise) * 100.0
        if pct_over > threshold_pct and excess_paise >= 10_000:  # >= ₹100 excess
            spikes.append(
                {
                    "category": cat,
                    "current_paise": cur_amt,
                    "avg_3m_paise": avg_paise,
                    "excess_paise": excess_paise,
                    "pct_over": round(pct_over, 1),
                    "months_in_avg": len(hist),
                }
            )

    spikes.sort(key=lambda s: -s["excess_paise"])
    return spikes


def find_frequent_small_purchases(
    ym: str,
    max_paise: int = SMALL_PURCHASE_MAX_PAISE,
    min_count: int = SMALL_PURCHASE_MIN_COUNT,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Find merchants with frequent small purchases (<= max_paise, >= min_count) in a month."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT description, amount_paise, category
            FROM transactions
            WHERE substr(tx_date, 1, 7) = ?
              AND direction = 'debit'
              AND is_transfer = 0
              AND category != 'Transfers'
              AND amount_paise <= ?
            """,
            (ym, max_paise),
        ).fetchall()

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        merchant = extract_merchant_keyword(r["description"]) or r["description"][:20].upper()
        grouped[merchant].append(dict(r))

    findings: list[dict[str, Any]] = []
    for merchant, items in grouped.items():
        if len(items) >= min_count:
            total_paise = sum(int(i["amount_paise"]) for i in items)
            avg_paise = round(total_paise / len(items))
            findings.append(
                {
                    "merchant": merchant.title(),
                    "count": len(items),
                    "total_paise": total_paise,
                    "avg_paise": avg_paise,
                    "category": items[0]["category"],
                }
            )

    findings.sort(key=lambda f: (-f["total_paise"], -f["count"]))
    return findings


def get_all_waste_alerts(ym: str, db_path: Path | None = None) -> dict[str, Any]:
    """Run all 4 waste alert checks for a given month."""
    duplicates = find_duplicate_charges(ym=ym, db_path=db_path)
    overlaps = find_overlapping_subscriptions(db_path=db_path)
    spikes = find_category_spikes(ym=ym, db_path=db_path)
    small_purchases = find_frequent_small_purchases(ym=ym, db_path=db_path)

    total_alerts = len(duplicates) + len(overlaps) + len(spikes) + len(small_purchases)
    return {
        "month": ym,
        "total_alerts": total_alerts,
        "duplicate_charges": duplicates,
        "overlapping_subscriptions": overlaps,
        "category_spikes": spikes,
        "frequent_small_purchases": small_purchases,
    }
