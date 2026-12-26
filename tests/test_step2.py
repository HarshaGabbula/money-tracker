"""Automated tests for Step 2: auto-categorization, Transfers flag, and rule learning."""

from __future__ import annotations

from pathlib import Path

from db.database import init_db
from db.repositories import (
    get_category_rules,
    get_transactions,
    insert_import_batch_and_transactions,
)
from services.categorizer import (
    categorize_prepared_rows,
    extract_merchant_keyword,
    learn_from_correction,
    reapply_all_rules,
)
from services.importer import prepare_transactions_from_df, read_statement_file

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_extract_merchant_keyword() -> None:
    assert extract_merchant_keyword("UPI/DR/624901/PVR CINEMAS") == "PVR CINEMAS"
    assert extract_merchant_keyword("UPI-SWIGGY-ORDER 4812") == "SWIGGY"
    assert extract_merchant_keyword("NEFT CR-ACME TECH PVT LTD-SALARY OCT") == "ACME TECH"


def test_auto_categorization_and_transfers(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    hdfc_bytes = (SAMPLE_DIR / "hdfc_sample.csv").read_bytes()
    df = read_statement_file(hdfc_bytes, "hdfc_sample.csv")
    rows, _ = prepare_transactions_from_df(
        df=df,
        bank_profile="HDFC Savings",
        date_col="Date",
        description_col="Narration",
        debit_col="Withdrawal Amt.",
        credit_col="Deposit Amt.",
    )
    rows = categorize_prepared_rows(rows, db_path=db_path)
    insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path=db_path)

    txs = get_transactions(limit=100, db_path=db_path)
    by_desc = {t["description"]: t for t in txs}

    assert by_desc["NEFT CR-ACME TECH PVT LTD-SALARY OCT"]["category"] == "Income"
    assert by_desc["NEFT CR-ACME TECH PVT LTD-SALARY OCT"]["is_transfer"] == 0
    assert by_desc["IMPS-SELF TRANSFER OWN ACCOUNT"]["category"] == "Transfers"
    assert by_desc["IMPS-SELF TRANSFER OWN ACCOUNT"]["is_transfer"] == 1
    assert by_desc["UPI-BLINKIT-GROCERIES"]["category"] == "Groceries"
    assert by_desc["UPI-NETFLIX INDIA"]["category"] == "Subscriptions"
    assert by_desc["UPI-RENT-RAMESH LANDLORD"]["category"] == "Rent"
    assert by_desc["UPI-BESCOM ELECTRICITY BILL"]["category"] == "Bills"
    assert by_desc["UPI-APOLLO PHARMACY"]["category"] == "Health"


def test_learn_from_correction_applies_to_existing_and_future(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    # Import rows with an unknown merchant ("LOCAL ROASTERY")
    df_csv = (
        "Date,Narration,Withdrawal Amt.,Deposit Amt.\n"
        "05/12/2026,UPI-LOCAL ROASTERY-1122,220.00,\n"
        "10/12/2026,UPI-LOCAL ROASTERY-3344,240.00,\n"
    ).encode("utf-8")
    df = read_statement_file(df_csv, "test.csv")
    rows, _ = prepare_transactions_from_df(df, "HDFC", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt.")
    rows = categorize_prepared_rows(rows, db_path=db_path)
    assert all(r["category"] == "Other" for r in rows)
    insert_import_batch_and_transactions("test.csv", "HDFC", rows, db_path=db_path)

    txs = get_transactions(limit=10, db_path=db_path)
    res = learn_from_correction(txs[0]["id"], "Food", apply_to_similar=True, db_path=db_path)
    assert res["learned_keyword"] == "LOCAL ROASTERY"
    assert res["similar_updated"] == 2

    # Future import of same merchant automatically gets 'Food'
    df_csv_2 = "Date,Narration,Withdrawal Amt.,Deposit Amt.\n15/12/2026,UPI-LOCAL ROASTERY-5566,260.00,\n".encode("utf-8")
    df2 = read_statement_file(df_csv_2, "test2.csv")
    rows2, _ = prepare_transactions_from_df(df2, "HDFC", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt.")
    rows2 = categorize_prepared_rows(rows2, db_path=db_path)
    assert rows2[0]["category"] == "Food"

    # Re-apply rules also works cleanly
    assert len(get_category_rules(db_path=db_path)) > 0
    reapply_all_rules(db_path=db_path)
