"""Automated tests for Step 1: statement import, DB, security, backup, and wipe."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from db.database import init_db
from db.repositories import (
    add_manual_cash_transaction,
    clear_pin,
    delete_all_financial_data,
    export_transactions_csv_bytes,
    find_matching_mapping,
    get_import_batches,
    get_setting,
    get_transactions,
    insert_import_batch_and_transactions,
    is_pin_enabled,
    save_column_mapping,
    save_pin,
    undo_import_batch,
)
from services.formatting import (
    format_date_display,
    mask_sensitive_numbers,
    paise_to_inr,
    parse_amount_to_paise,
    parse_date_iso,
    sanitize_csv_cell,
)
from services.importer import (
    StatementImportError,
    compute_header_signature,
    normalize_description,
    prepare_transactions_from_df,
    read_statement_file,
)
from services.security import hash_passcode, verify_passcode

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_formatting_and_safety_helpers() -> None:
    assert paise_to_inr(12345650) == "₹1,23,456.50"
    assert paise_to_inr(500) == "₹5.00"
    assert parse_amount_to_paise("₹1,234.50") == 123450
    assert parse_amount_to_paise("NaN") is None
    assert parse_date_iso("25/12/2026") == "2026-12-25"
    assert format_date_display("2026-12-25") == "25/12/2026"
    assert mask_sensitive_numbers("CARD 1234567890123456") == "CARD ************3456"
    assert sanitize_csv_cell("=CMD()") == "'=CMD()"
    assert sanitize_csv_cell("Swiggy") == "Swiggy"


def test_pin_hashing_and_db_storage(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    assert not is_pin_enabled(db_path)

    salt, h = hash_passcode("4321")
    save_pin(salt, h, db_path)
    assert is_pin_enabled(db_path)

    assert verify_passcode("4321", get_setting("pin_salt", db_path) or "", get_setting("pin_hash", db_path) or "")
    assert not verify_passcode("9999", get_setting("pin_salt", db_path) or "", get_setting("pin_hash", db_path) or "")

    clear_pin(db_path)
    assert not is_pin_enabled(db_path)


def test_bad_file_errors() -> None:
    with pytest.raises(StatementImportError, match="Unsupported file type"):
        read_statement_file(b"abc", "statement.pdf")

    with pytest.raises(StatementImportError, match="empty"):
        read_statement_file(b"", "empty.csv")

    with pytest.raises(StatementImportError, match="Excel"):
        read_statement_file(b"not-a-real-xlsx", "corrupt.xlsx")


def test_import_mapping_dedup_and_undo(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    # 1. Import HDFC CSV
    hdfc_bytes = (SAMPLE_DIR / "hdfc_sample.csv").read_bytes()
    df_hdfc = read_statement_file(hdfc_bytes, "hdfc_sample.csv")
    sig = compute_header_signature(list(df_hdfc.columns))

    save_column_mapping(
        bank_profile="HDFC Savings",
        date_col="Date",
        description_col="Narration",
        debit_col="Withdrawal Amt.",
        credit_col="Deposit Amt.",
        header_signature=sig,
        db_path=db_path,
    )
    matched = find_matching_mapping(sig, db_path)
    assert matched is not None
    assert matched["bank_profile"] == "HDFC Savings"

    rows, _ = prepare_transactions_from_df(
        df=df_hdfc,
        bank_profile="HDFC Savings",
        date_col="Date",
        description_col="Narration",
        debit_col="Withdrawal Amt.",
        credit_col="Deposit Amt.",
    )
    # Note: hdfc_sample.csv has 40 rows, including two identical 12/12/2026 Zomato ₹290 rows
    assert len(rows) == 40

    res1 = insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path)
    assert res1["imported"] == 40
    assert res1["skipped"] == 0

    # 2. Re-uploading same statement skips all 40 duplicates
    res2 = insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path)
    assert res2["imported"] == 0
    assert res2["skipped"] == 40

    # 3. Import SBI CSV (has metadata rows before header)
    sbi_bytes = (SAMPLE_DIR / "sbi_sample.csv").read_bytes()
    df_sbi = read_statement_file(sbi_bytes, "sbi_sample.csv")
    assert "Txn Date" in df_sbi.columns
    sbi_rows, _ = prepare_transactions_from_df(
        df=df_sbi,
        bank_profile="SBI Savings",
        date_col="Txn Date",
        description_col="Description",
        debit_col="Debit",
        credit_col="Credit",
    )
    res_sbi = insert_import_batch_and_transactions("sbi_sample.csv", "SBI Savings", sbi_rows, db_path)
    assert res_sbi["imported"] == 6

    # 4. Undo SBI batch
    removed = undo_import_batch(res_sbi["batch_id"], db_path)
    assert removed == 6
    assert len(get_transactions(limit=100, db_path=db_path)) == 40
    assert len(get_import_batches(db_path)) == 2


def test_excel_import_manual_cash_export_and_wipe(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    xlsx_path = SAMPLE_DIR / "sample_statement.xlsx"
    df_xlsx = read_statement_file(xlsx_path.read_bytes(), xlsx_path.name)
    rows, _ = prepare_transactions_from_df(
        df=df_xlsx,
        bank_profile="ICICI Excel",
        date_col="Transaction Date",
        description_col="Particulars",
        debit_col="Debit",
        credit_col="Credit",
    )
    res = insert_import_batch_and_transactions(xlsx_path.name, "ICICI Excel", rows, db_path)
    assert res["imported"] == len(rows)

    add_manual_cash_transaction(
        tx_date="2026-12-24",
        description="Local Fruit Vendor",
        normalized_description=normalize_description("Local Fruit Vendor"),
        amount_paise=18000,
        db_path=db_path,
    )

    csv_bytes = export_transactions_csv_bytes(db_path)
    assert b"Local Fruit Vendor" in csv_bytes
    assert b"24/12/2026" in csv_bytes

    delete_all_financial_data(keep_pin=True, db_path=db_path)
    assert get_transactions(limit=100, db_path=db_path) == []
    assert get_import_batches(db_path) == []
