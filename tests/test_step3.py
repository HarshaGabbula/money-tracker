"""Automated tests for Step 3: monthly summary, MoM comparison, and transfer exclusion."""

from __future__ import annotations

from pathlib import Path

from db.database import init_db
from db.repositories import insert_import_batch_and_transactions
from services.analytics import (
    get_available_months,
    get_month_summary,
    get_month_transactions,
    get_monthly_trend,
)
from services.categorizer import categorize_prepared_rows
from services.importer import prepare_transactions_from_df, read_statement_file

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _seed_hdfc(db_path: Path) -> None:
    init_db(db_path)
    df = read_statement_file((SAMPLE_DIR / "hdfc_sample.csv").read_bytes(), "hdfc_sample.csv")
    rows, _ = prepare_transactions_from_df(
        df, "HDFC Savings", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt."
    )
    rows = categorize_prepared_rows(rows, db_path=db_path)
    insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path=db_path)


def test_monthly_summary_and_transfer_exclusion(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    _seed_hdfc(db_path)

    months = get_available_months(db_path=db_path)
    assert months == ["2026-12", "2026-11", "2026-10"]

    dec = get_month_summary("2026-12", db_path=db_path)
    # Dec salary = 65000.00 -> 6500000 paise
    assert dec["income_paise"] == 6_500_000
    # Dec self-transfer = 8000.00 -> 800000 paise (excluded from spending!)
    assert dec["transfer_paise"] == 800_000
    # Dec spending = 16000 + 1890 + 450 + 649 + 119 + 1499 + 1620 + 290 + 290 + 95 + 105 + 110 + 90 + 115 + 6200 = 29522.00
    assert dec["spending_paise"] == 2_952_200
    assert dec["savings_paise"] == 6_500_000 - 2_952_200

    # Nov spending = 16000 + 1520 + 380 + 649 + 119 + 799 + 260 + 2499 + 110 = 22336.00
    assert dec["prev_spending_paise"] == 2_233_600
    assert dec["spending_delta_paise"] == 2_952_200 - 2_233_600

    # Trend is chronological
    trend = get_monthly_trend(db_path=db_path)
    assert [t["month"] for t in trend] == ["2026-10", "2026-11", "2026-12"]

    # Drill-down excludes transfers by default
    dec_txs = get_month_transactions("2026-12", db_path=db_path)
    assert all(t["category"] != "Transfers" for t in dec_txs)
