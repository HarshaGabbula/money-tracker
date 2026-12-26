"""Monthly financial analytics, category breakdowns, and month-over-month comparisons."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from db.database import DEFAULT_DB_PATH, get_connection, init_db


def format_month_label(ym: str) -> str:
    """Convert 'YYYY-MM' to 'Dec 2026'."""
    try:
        return datetime.strptime(ym, "%Y-%m").strftime("%b %Y")
    except ValueError:
        return ym


def previous_month(ym: str) -> str:
    """Return the preceding 'YYYY-MM' string."""
    year, month = map(int, ym.split("-"))
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def get_available_months(db_path: Path | None = None) -> list[str]:
    """Return distinct 'YYYY-MM' months present in transactions, newest first."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT substr(tx_date, 1, 7) AS ym FROM transactions ORDER BY ym DESC"
        ).fetchall()
        return [r["ym"] for r in rows if r["ym"]]


def _month_totals(ym: str, db_path: Path) -> dict[str, Any]:
    """Compute income, spending, transfers, and per-category debit totals for a month."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT direction, category, is_transfer, amount_paise
            FROM transactions
            WHERE substr(tx_date, 1, 7) = ?
            """,
            (ym,),
        ).fetchall()

    income_paise = 0
    spending_paise = 0
    transfer_paise = 0
    by_category: dict[str, int] = defaultdict(int)

    for r in rows:
        is_tr = bool(r["is_transfer"]) or r["category"] == "Transfers"
        amt = int(r["amount_paise"])
        if is_tr:
            transfer_paise += amt
            continue
        if r["direction"] == "credit":
            income_paise += amt
        else:
            spending_paise += amt
            by_category[r["category"]] += amt

    return {
        "income_paise": income_paise,
        "spending_paise": spending_paise,
        "savings_paise": income_paise - spending_paise,
        "transfer_paise": transfer_paise,
        "by_category": dict(by_category),
    }


def _pct_change(current: int, previous: int) -> float | None:
    if previous == 0:
        return None
    return round(((current - previous) / abs(previous)) * 100.0, 1)


def get_month_summary(ym: str, db_path: Path | None = None) -> dict[str, Any]:
    """Return full KPIs, MoM deltas, and category comparison for a given 'YYYY-MM'."""
    prev_ym = previous_month(ym)
    cur = _month_totals(ym, db_path)
    prev = _month_totals(prev_ym, db_path)

    income = cur["income_paise"]
    spending = cur["spending_paise"]
    savings = cur["savings_paise"]
    savings_rate = round((savings / income) * 100.0, 1) if income > 0 else 0.0

    all_cats = set(cur["by_category"].keys()) | set(prev["by_category"].keys())
    breakdown: list[dict[str, Any]] = []
    for cat in all_cats:
        c_amt = cur["by_category"].get(cat, 0)
        p_amt = prev["by_category"].get(cat, 0)
        share_pct = round((c_amt / spending) * 100.0, 1) if spending > 0 else 0.0
        breakdown.append(
            {
                "category": cat,
                "current_paise": c_amt,
                "prev_paise": p_amt,
                "delta_paise": c_amt - p_amt,
                "pct_change": _pct_change(c_amt, p_amt),
                "share_pct": share_pct,
            }
        )

    breakdown.sort(key=lambda x: (-x["current_paise"], -x["prev_paise"], x["category"]))

    return {
        "month": ym,
        "month_label": format_month_label(ym),
        "prev_month": prev_ym,
        "prev_month_label": format_month_label(prev_ym),
        "income_paise": income,
        "spending_paise": spending,
        "savings_paise": savings,
        "savings_rate_pct": savings_rate,
        "transfer_paise": cur["transfer_paise"],
        "prev_income_paise": prev["income_paise"],
        "prev_spending_paise": prev["spending_paise"],
        "prev_savings_paise": prev["savings_paise"],
        "income_delta_paise": income - prev["income_paise"],
        "spending_delta_paise": spending - prev["spending_paise"],
        "savings_delta_paise": savings - prev["savings_paise"],
        "income_pct_change": _pct_change(income, prev["income_paise"]),
        "spending_pct_change": _pct_change(spending, prev["spending_paise"]),
        "savings_pct_change": _pct_change(savings, prev["savings_paise"]),
        "category_breakdown": breakdown,
    }


def get_monthly_trend(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return chronological monthly income, spending, and savings (excluding Transfers)."""
    months = sorted(get_available_months(db_path))
    trend: list[dict[str, Any]] = []
    for ym in months:
        totals = _month_totals(ym, db_path)
        trend.append(
            {
                "month": ym,
                "month_label": format_month_label(ym),
                "income_paise": totals["income_paise"],
                "spending_paise": totals["spending_paise"],
                "savings_paise": totals["savings_paise"],
            }
        )
    return trend


def get_month_transactions(
    ym: str,
    category: str | None = None,
    include_transfers: bool = False,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Fetch transactions for a specific month, optionally filtered by category."""
    init_db(db_path)
    query = "SELECT * FROM transactions WHERE substr(tx_date, 1, 7) = ?"
    params: list[Any] = [ym]

    if not include_transfers:
        query += " AND is_transfer = 0 AND category != 'Transfers'"
    if category and category != "All":
        query += " AND category = ?"
        params.append(category)

    query += " ORDER BY tx_date DESC, id DESC"
    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_latest_month_spending_badge(db_path: Path | None = None) -> dict[str, Any]:
    """Return latest month label, total debit spending (excluding transfers), and entry count."""
    months = get_available_months(db_path=db_path)
    if not months:
        return {"month_label": "No data yet", "spending_paise": 0, "entry_count": 0}

    latest_ym = months[0]
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT direction, category, is_transfer, amount_paise
            FROM transactions
            WHERE substr(tx_date, 1, 7) = ?
            """,
            (latest_ym,),
        ).fetchall()

    spending = 0
    count = 0
    for r in rows:
        count += 1
        is_tr = bool(r["is_transfer"]) or r["category"] == "Transfers"
        if not is_tr and r["direction"] == "debit":
            spending += int(r["amount_paise"])

    return {
        "month_label": format_month_label(latest_ym),
        "spending_paise": spending,
        "entry_count": count,
    }
