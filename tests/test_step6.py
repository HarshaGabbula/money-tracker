"""Automated tests for Step 6: receipt OCR parsing, image validation, and double-count prevention."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytesseract
from PIL import Image

from db.database import init_db
from db.repositories import (
    delete_all_financial_data,
    get_receipts,
    get_transactions,
    insert_import_batch_and_transactions,
)
from services.analytics import get_month_summary
from services.categorizer import categorize_prepared_rows
from services.importer import prepare_transactions_from_df, read_statement_file
from services.receipt_ocr import (
    ReceiptOCRError,
    extract_text_from_image,
    find_matching_transactions,
    parse_receipt_text,
    save_receipt_with_dedup,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def test_parse_receipt_text() -> None:
    sample_text = (
        "TAX INVOICE\n"
        "BLINKIT GROCERIES\n"
        "Date: 04/12/2026\n"
        "Apples 1kg        240.00\n"
        "Cooking Oil     1,650.00\n"
        "GRAND TOTAL     Rs. 1,890.00\n"
    )
    parsed = parse_receipt_text(sample_text)
    assert parsed["merchant"] == "BLINKIT GROCERIES"
    assert parsed["receipt_date"] == "2026-12-04"
    assert parsed["total_paise"] == 189_000


def test_bad_receipt_image_and_missing_tesseract(tmp_path: Path) -> None:
    try:
        extract_text_from_image(b"not-an-image", "fake.png")
        assert False, "Expected ReceiptOCRError"
    except ReceiptOCRError:
        pass

    sample_png = SAMPLE_DIR / "sample_receipt.png"
    assert sample_png.exists()

    with patch("services.receipt_ocr.pytesseract.image_to_string", side_effect=pytesseract.TesseractNotFoundError()):
        try:
            extract_text_from_image(sample_png.read_bytes(), "sample_receipt.png")
            assert False, "Expected ReceiptOCRError when tesseract is missing"
        except ReceiptOCRError as exc:
            assert "Tesseract OCR is not installed" in str(exc)


def test_receipt_matching_prevents_double_counting(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    receipts_dir = tmp_path / "receipts"
    init_db(db_path)

    # Seed HDFC statement (contains 04/12/2026 UPI-BLINKIT-GROCERIES ₹1,890.00)
    df = read_statement_file((SAMPLE_DIR / "hdfc_sample.csv").read_bytes(), "hdfc_sample.csv")
    rows, _ = prepare_transactions_from_df(
        df, "HDFC Savings", "Date", "Narration", "Withdrawal Amt.", "Deposit Amt."
    )
    rows = categorize_prepared_rows(rows, db_path=db_path)
    insert_import_batch_and_transactions("hdfc_sample.csv", "HDFC Savings", rows, db_path=db_path)

    before_summary = get_month_summary("2026-12", db_path=db_path)
    before_tx_count = len(get_transactions(limit=200, db_path=db_path))

    # Receipt matches the ₹1,890 Blinkit transaction on 04/12/2026
    matches = find_matching_transactions("2026-12-04", 189_000, "Blinkit Groceries", db_path=db_path)
    assert len(matches) >= 1
    assert matches[0]["name_match"] is True

    sample_bytes = (SAMPLE_DIR / "sample_receipt.png").read_bytes()
    res_linked = save_receipt_with_dedup(
        merchant="Blinkit Groceries",
        receipt_date_iso="2026-12-04",
        total_paise=189_000,
        category="Groceries",
        file_bytes=sample_bytes,
        original_filename="sample_receipt.png",
        link_to_tx_id=matches[0]["id"],
        db_path=db_path,
        receipts_dir=receipts_dir,
    )
    assert res_linked["linked_existing"] is True

    # Spending and transaction count must remain identical (no double-counting!)
    after_summary = get_month_summary("2026-12", db_path=db_path)
    assert after_summary["spending_paise"] == before_summary["spending_paise"]
    assert len(get_transactions(limit=200, db_path=db_path)) == before_tx_count

    # Standalone cash receipt when no bank match exists DOES add a new transaction
    res_new = save_receipt_with_dedup(
        merchant="Local Bakery",
        receipt_date_iso="2026-12-25",
        total_paise=45_000,
        category="Food",
        file_bytes=sample_bytes,
        original_filename="bakery.png",
        link_to_tx_id=None,
        db_path=db_path,
        receipts_dir=receipts_dir,
    )
    assert res_new["linked_existing"] is False
    assert len(get_transactions(limit=200, db_path=db_path)) == before_tx_count + 1
    assert len(get_receipts(db_path=db_path)) == 2

    delete_all_financial_data(keep_pin=True, db_path=db_path)
    assert get_receipts(db_path=db_path) == []
