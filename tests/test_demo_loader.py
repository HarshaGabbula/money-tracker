"""Automated tests for one-click demo sample data loader."""

from __future__ import annotations

from pathlib import Path

from db.database import init_db
from services.analytics import get_month_summary
from services.demo_loader import load_demo_sample_data
from services.saving_tips import generate_saving_tips


def test_load_demo_sample_data_and_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "demo.db"
    init_db(db_path)

    res1 = load_demo_sample_data(db_path=db_path)
    assert res1["imported"] == 46
    assert res1["skipped"] == 0
    assert res1["subscriptions_added"] == 3

    # Calling again skips all duplicates
    res2 = load_demo_sample_data(db_path=db_path)
    assert res2["imported"] == 0
    assert res2["skipped"] == 46
    assert res2["subscriptions_added"] == 0

    summary = get_month_summary("2026-12", db_path=db_path)
    assert summary["income_paise"] > 0
    assert summary["spending_paise"] > 0

    tips = generate_saving_tips("2026-12", db_path=db_path)
    assert len(tips["tips"]) >= 4
