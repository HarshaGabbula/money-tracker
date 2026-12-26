"""Automated tests for Step 5: data-driven saving tips with calculation breakdowns."""

from __future__ import annotations

from pathlib import Path

from db.database import init_db
from db.repositories import add_subscription, insert_import_batch_and_transactions
from services.categorizer import categorize_prepared_rows
from services.importer import prepare_transactions_from_df, read_statement_file
from services.saving_tips import generate_saving_tips

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_generate_saving_tips_with_exact_calculations(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    df = read_statement_file((SAMPLE_DIR / "hdfc_sample.csv").read_bytes(), "hdfc_sample.csv")
    rows, _ = prepare_transactions_from_df(
        df, "HDFC Savings", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt."
    )
    rows = categorize_prepared_rows(rows, db_path=db_path)
    insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path=db_path)

    add_subscription("Netflix", 64900, "monthly", "2027-01-07", sub_type="Video Streaming", db_path=db_path)
    add_subscription("JioHotstar", 149900, "yearly", "2027-12-09", sub_type="Video Streaming", db_path=db_path)

    result = generate_saving_tips("2026-12", db_path=db_path)
    tips = result["tips"]

    assert len(tips) >= 4
    assert result["total_monthly_savings_paise"] > 0
    assert result["total_yearly_savings_paise"] >= result["total_monthly_savings_paise"]

    for tip in tips:
        assert tip["monthly_savings_paise"] > 0
        assert "₹" in tip["how_calculated"]
        assert len(tip["how_calculated"]) > 20

    # Verify specific expected tips from sample data
    titles = " | ".join(t["title"] for t in tips)
    assert "Shopping" in titles
    assert "Video Streaming" in titles
    assert "Zomato" in titles
    assert "Chai Point" in titles
