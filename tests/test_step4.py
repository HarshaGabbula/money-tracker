"""Automated tests for Step 4: subscriptions, recurring detection, and 4 waste alerts."""

from __future__ import annotations

from pathlib import Path

from db.database import init_db
from db.repositories import (
    add_subscription,
    delete_subscription,
    get_subscriptions,
    insert_import_batch_and_transactions,
    toggle_subscription_active,
)
from services.alerts import (
    find_category_spikes,
    find_duplicate_charges,
    find_frequent_small_purchases,
    find_overlapping_subscriptions,
    get_all_waste_alerts,
)
from services.categorizer import categorize_prepared_rows
from services.importer import prepare_transactions_from_df, read_statement_file
from services.subscriptions import (
    detect_recurring_payments,
    monthly_equivalent_paise,
    yearly_equivalent_paise,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _seed_hdfc(db_path: Path) -> None:
    init_db(db_path)
    df = read_statement_file((SAMPLE_DIR / "hdfc_sample.csv").read_bytes(), "hdfc_sample.csv")
    rows, _ = prepare_transactions_from_df(
        df, "HDFC Savings", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt."
    )
    rows = categorize_prepared_rows(rows, db_path=db_path)
    insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path=db_path)


def test_subscription_crud_and_cost_math(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    sid = add_subscription(
        name="Hotstar",
        amount_paise=149900,
        billing_cycle="yearly",
        next_due_date="2027-12-09",
        sub_type="Video Streaming",
        db_path=db_path,
    )
    assert yearly_equivalent_paise(149900, "yearly") == 149900
    assert monthly_equivalent_paise(149900, "yearly") == round(149900 / 12)

    subs = get_subscriptions(active_only=True, db_path=db_path)
    assert len(subs) == 1

    toggle_subscription_active(sid, False, db_path=db_path)
    assert get_subscriptions(active_only=True, db_path=db_path) == []

    delete_subscription(sid, db_path=db_path)
    assert get_subscriptions(active_only=False, db_path=db_path) == []


def test_recurring_detection_and_all_four_waste_alerts(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    _seed_hdfc(db_path)

    # Recurring detection finds Netflix, Spotify, Rent, etc.
    detected = detect_recurring_payments(db_path=db_path)
    merchants = {d["merchant_key"] for d in detected}
    assert "NETFLIX" in merchants
    assert "SPOTIFY" in merchants

    # Add two Video Streaming subscriptions to trigger overlap alert
    add_subscription("Netflix", 64900, "monthly", "2027-01-07", sub_type="Video Streaming", db_path=db_path)
    add_subscription("JioHotstar", 149900, "yearly", "2027-12-09", sub_type="Video Streaming", db_path=db_path)

    # 1. Duplicate charges: Zomato ₹290 twice on 12/12/2026
    dups = find_duplicate_charges(ym="2026-12", db_path=db_path)
    assert any(d["merchant"] == "Zomato" and d["amount_paise"] == 29000 for d in dups)

    # 2. Overlapping subscriptions: 2 Video Streaming
    overlaps = find_overlapping_subscriptions(db_path=db_path)
    assert any(o["sub_type"] == "Video Streaming" and o["count"] == 2 for o in overlaps)

    # 3. Category spike: Shopping ₹6,200 in Dec vs ₹2,499 avg
    spikes = find_category_spikes(ym="2026-12", db_path=db_path)
    assert any(s["category"] == "Shopping" and s["pct_over"] > 25.0 for s in spikes)

    # 4. Frequent small purchases: Chai Point 5 times in Dec
    small = find_frequent_small_purchases(ym="2026-12", db_path=db_path)
    assert any(f["merchant"] == "Chai Point" and f["count"] == 5 for f in small)

    all_alerts = get_all_waste_alerts("2026-12", db_path=db_path)
    assert all_alerts["total_alerts"] >= 4
