"""Receipt image verification, Tesseract OCR extraction, and duplicate transaction matching."""

from __future__ import annotations

import io
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

from db.database import (
    DEFAULT_DATA_DIR,
    ensure_secure_dir,
    ensure_secure_file,
    get_connection,
    init_db,
    resolve_receipts_dir,
)
from db.repositories import add_receipt_transaction, save_receipt_record
from services.categorizer import extract_merchant_keyword
from services.formatting import parse_amount_to_paise, parse_date_iso
from services.importer import normalize_description
from services.security import validate_receipt_upload

Image.MAX_IMAGE_PIXELS = 25_000_000
DEFAULT_RECEIPTS_DIR = DEFAULT_DATA_DIR / "receipts"

_DATE_PATTERNS = [
    re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b"),
    re.compile(r"\b(\d{4}[/-]\d{1,2}[/-]\d{1,2})\b"),
    re.compile(r"\b(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{2,4})\b"),
]
_AMOUNT_PATTERN = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)", re.I)
_TOTAL_LINE_KEYWORDS = ("GRAND TOTAL", "NET TOTAL", "AMOUNT PAYABLE", "TOTAL AMOUNT", "NET AMT", "TOTAL")
_SKIP_MERCHANT_KEYWORDS = ("TAX INVOICE", "RECEIPT", "BILL", "GSTIN", "PH:", "PHONE", "TEL:", "DATE", "TIME", "CASH MEMO")


class ReceiptOCRError(Exception):
    """Raised when a receipt image is invalid or Tesseract OCR cannot run."""


def validate_and_load_image(file_bytes: bytes, filename: str) -> Image.Image:
    """Validate receipt file extension, size, and Pillow image integrity."""
    ok, err = validate_receipt_upload(filename, len(file_bytes))
    if not ok:
        raise ReceiptOCRError(err)

    try:
        with Image.open(io.BytesIO(file_bytes)) as img:
            img.verify()
        loaded = Image.open(io.BytesIO(file_bytes))
        loaded.load()
        return loaded
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ReceiptOCRError(f"Could not read receipt image '{filename}': {exc}") from exc


def save_secure_receipt_image(
    file_bytes: bytes,
    original_filename: str,
    receipts_dir: Path | None = None,
) -> str:
    """Verify and save a receipt image using a random UUID filename and 0600 permissions."""
    validate_and_load_image(file_bytes, original_filename)
    target_dir = resolve_receipts_dir(receipts_dir)
    ensure_secure_dir(target_dir)
    ext = Path(original_filename).suffix.lower()
    safe_name = f"{uuid.uuid4().hex}{ext}"
    dest = target_dir / safe_name
    dest.write_bytes(file_bytes)
    ensure_secure_file(dest)
    return safe_name


def extract_text_from_image(file_bytes: bytes, filename: str) -> str:
    """Preprocess a receipt image and run local Tesseract OCR."""
    img = validate_and_load_image(file_bytes, filename)
    gray = ImageOps.grayscale(img)
    enhanced = ImageOps.autocontrast(gray)

    try:
        text = pytesseract.image_to_string(enhanced)
        return text.strip()
    except pytesseract.TesseractNotFoundError as exc:
        raise ReceiptOCRError(
            "Tesseract OCR is not installed on your computer. "
            "On macOS, install it with: `brew install tesseract`, then restart the app. "
            "You can still enter the receipt details manually below."
        ) from exc
    except Exception as exc:
        raise ReceiptOCRError(f"Tesseract OCR failed: {exc}") from exc


def parse_receipt_text(raw_text: str) -> dict[str, Any]:
    """Extract merchant, receipt date (ISO), and total (paise) from OCR text."""
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]

    # 1. Merchant: first clean text line that is not a generic header, date, or phone number
    merchant = ""
    for ln in lines[:6]:
        upper = ln.upper()
        if any(k in upper for k in _SKIP_MERCHANT_KEYWORDS):
            continue
        if re.fullmatch(r"[\d\s\-/+:.,]+", ln):
            continue
        if len(re.sub(r"[^A-Za-z]", "", ln)) >= 3:
            merchant = ln[:60]
            break

    # 2. Date
    receipt_date: str | None = None
    for ln in lines:
        for pat in _DATE_PATTERNS:
            m = pat.search(ln)
            if m:
                parsed = parse_date_iso(m.group(1))
                if parsed:
                    receipt_date = parsed
                    break
        if receipt_date:
            break

    # 3. Total amount (prefer explicit TOTAL / GRAND TOTAL lines)
    total_paise: int | None = None
    for kw in _TOTAL_LINE_KEYWORDS:
        for ln in reversed(lines):
            upper = ln.upper()
            if kw in upper and "SUBTOTAL" not in upper and "SUB TOTAL" not in upper:
                amounts = _AMOUNT_PATTERN.findall(ln)
                parsed_amts = [parse_amount_to_paise(a) for a in amounts]
                valid = [p for p in parsed_amts if p is not None and p > 0]
                if valid:
                    total_paise = valid[-1]
                    break
        if total_paise:
            break

    # Fallback: largest plausible amount in the lower half of the receipt
    if not total_paise and lines:
        candidates: list[int] = []
        for ln in lines[len(lines) // 2 :]:
            for a in _AMOUNT_PATTERN.findall(ln):
                p = parse_amount_to_paise(a)
                if p and p >= 100:  # >= ₹1.00
                    candidates.append(p)
        if candidates:
            total_paise = max(candidates)

    return {
        "merchant": merchant,
        "receipt_date": receipt_date,
        "total_paise": total_paise,
    }


def find_matching_transactions(
    receipt_date_iso: str,
    total_paise: int,
    merchant: str = "",
    date_window_days: int = 3,
    amount_tolerance_paise: int = 200,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Find existing debit transactions that likely match this receipt to prevent double-counting."""
    init_db(db_path)
    try:
        dt = datetime.strptime(receipt_date_iso[:10], "%Y-%m-%d").date()
    except ValueError:
        return []

    start_date = (dt - timedelta(days=date_window_days)).isoformat()
    end_date = (dt + timedelta(days=date_window_days)).isoformat()
    min_amt = max(1, total_paise - amount_tolerance_paise)
    max_amt = total_paise + amount_tolerance_paise

    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, tx_date, description, amount_paise, category, source_type, bank_profile
            FROM transactions
            WHERE direction = 'debit'
              AND is_transfer = 0
              AND category != 'Transfers'
              AND tx_date BETWEEN ? AND ?
              AND amount_paise BETWEEN ? AND ?
            ORDER BY tx_date DESC
            """,
            (start_date, end_date, min_amt, max_amt),
        ).fetchall()

    merchant_kw = extract_merchant_keyword(merchant)
    matches: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        tx_dt = datetime.strptime(item["tx_date"], "%Y-%m-%d").date()
        date_diff = abs((tx_dt - dt).days)
        amt_diff = abs(int(item["amount_paise"]) - total_paise)
        tx_kw = extract_merchant_keyword(item["description"])
        name_match = bool(merchant_kw and tx_kw and (merchant_kw in tx_kw or tx_kw in merchant_kw))
        item["date_diff_days"] = date_diff
        item["amt_diff_paise"] = amt_diff
        item["name_match"] = name_match
        matches.append(item)

    matches.sort(key=lambda m: (not m["name_match"], m["amt_diff_paise"], m["date_diff_days"]))
    return matches


def save_receipt_with_dedup(
    merchant: str,
    receipt_date_iso: str,
    total_paise: int,
    category: str,
    file_bytes: bytes,
    original_filename: str,
    ocr_raw_text: str | None = None,
    link_to_tx_id: int | None = None,
    notes: str | None = None,
    db_path: Path | None = None,
    receipts_dir: Path | None = None,
) -> dict[str, Any]:
    """Save a receipt image and either link to an existing transaction or create a new one."""
    stored_filename = save_secure_receipt_image(file_bytes, original_filename, receipts_dir=receipts_dir)

    if link_to_tx_id is not None:
        receipt_id = save_receipt_record(
            merchant=merchant,
            receipt_date=receipt_date_iso,
            total_paise=total_paise,
            category=category,
            image_filename=stored_filename,
            ocr_raw_text=ocr_raw_text,
            matched_transaction_id=link_to_tx_id,
            linked_existing=True,
            db_path=db_path,
        )
        return {
            "receipt_id": receipt_id,
            "transaction_id": link_to_tx_id,
            "linked_existing": True,
        }

    tx_id = add_receipt_transaction(
        tx_date=receipt_date_iso,
        description=f"Receipt - {merchant.strip()}",
        normalized_description=normalize_description(merchant),
        amount_paise=total_paise,
        category=category,
        notes=notes,
        db_path=db_path,
    )
    receipt_id = save_receipt_record(
        merchant=merchant,
        receipt_date=receipt_date_iso,
        total_paise=total_paise,
        category=category,
        image_filename=stored_filename,
        ocr_raw_text=ocr_raw_text,
        matched_transaction_id=tx_id,
        linked_existing=False,
        db_path=db_path,
    )
    return {
        "receipt_id": receipt_id,
        "transaction_id": tx_id,
        "linked_existing": False,
    }
