"""One-click demo sample data loader for testing and live previews."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from db.database import init_db
from db.repositories import (
    add_subscription,
    get_subscriptions,
    insert_import_batch_and_transactions,
)
from services.categorizer import categorize_prepared_rows
from services.importer import prepare_transactions_from_df, read_statement_file

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def load_demo_sample_data(db_path: Path | None = None) -> dict[str, Any]:
    """Load HDFC + SBI sample statements and demo subscriptions into the active profile.

    Safe to call multiple times: duplicate statement rows and existing subscriptions are skipped.
    """
    init_db(db_path)
    total_imported = 0
    total_skipped = 0

    samples = [
        ("hdfc_sample.csv", "HDFC Savings", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt."),
        ("sbi_sample.csv", "SBI Savings", "Txn Date", "Description", "Debit", "Credit"),
    ]

    for filename, bank_profile, date_col, desc_col, debit_col, credit_col in samples:
        file_path = SAMPLE_DIR / filename
        if not file_path.exists():
            continue
        df = read_statement_file(file_path.read_bytes(), filename)
        rows, _ = prepare_transactions_from_df(
            df=df,
            bank_profile=bank_profile,
            date_col=date_col,
            description_col=desc_col,
            debit_col=debit_col,
            credit_col=credit_col,
        )
        rows = categorize_prepared_rows(rows, db_path=db_path)
        res = insert_import_batch_and_transactions(filename, bank_profile, rows, db_path=db_path)
        total_imported += res["imported"]
        total_skipped += res["skipped"]

    subs_added = 0
    existing_names = {s["name"].strip().lower() for s in get_subscriptions(active_only=False, db_path=db_path)}
    demo_subs = [
        ("Netflix", 64900, "monthly", "2027-01-07", "Video Streaming"),
        ("JioHotstar", 149900, "yearly", "2027-12-09", "Video Streaming"),
        ("Spotify", 11900, "monthly", "2027-01-08", "Music"),
    ]
    for name, amt_paise, cycle, due_date, sub_type in demo_subs:
        if name.lower() not in existing_names:
            add_subscription(
                name=name,
                amount_paise=amt_paise,
                billing_cycle=cycle,
                next_due_date=due_date,
                sub_type=sub_type,
                source="detected",
                db_path=db_path,
            )
            subs_added += 1

    return {
        "imported": total_imported,
        "skipped": total_skipped,
        "subscriptions_added": subs_added,
    }
