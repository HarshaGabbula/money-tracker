"""Bank statement CSV/Excel parsing, column mapping, and deduplication."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from services.formatting import parse_amount_to_paise, parse_date_iso
from services.security import validate_statement_upload


class StatementImportError(Exception):
    """Raised when an uploaded statement file is invalid or cannot be parsed."""


def normalize_description(text: str) -> str:
    """Normalize a transaction description for matching and categorization."""
    cleaned = re.sub(r"\s+", " ", str(text or "").strip().upper())
    return cleaned


def compute_header_signature(columns: list[str]) -> str:
    """Create a deterministic signature from a statement's column headers."""
    norm = sorted(re.sub(r"\s+", " ", str(c).strip().lower()) for c in columns if str(c).strip())
    return "|".join(norm)


def _find_header_row_index(raw_df: pd.DataFrame) -> int:
    """Detect the likely header row when banks prepend title/account metadata rows."""
    header_keywords = (
        "date",
        "narration",
        "description",
        "particular",
        "remark",
        "debit",
        "credit",
        "withdrawal",
        "deposit",
        "amount",
        "balance",
    )
    max_scan = min(len(raw_df), 15)
    best_idx = 0
    best_score = -1

    for idx in range(max_scan):
        row_vals = [str(v).strip().lower() for v in raw_df.iloc[idx].tolist() if pd.notna(v) and str(v).strip()]
        if len(row_vals) < 2:
            continue
        keyword_hits = sum(1 for v in row_vals if any(kw in v for kw in header_keywords))
        score = keyword_hits * 10 + len(row_vals)
        if keyword_hits >= 2 and score > best_score:
            best_score = score
            best_idx = idx

    return best_idx


def _finalize_dataframe(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Promote detected header row and clean empty rows/columns."""
    if raw_df.empty:
        raise StatementImportError("The uploaded file contains no rows.")

    header_idx = _find_header_row_index(raw_df)
    headers = [str(v).strip() if pd.notna(v) and str(v).strip() else f"Column_{i+1}" for i, v in enumerate(raw_df.iloc[header_idx].tolist())]

    # Ensure unique column names
    seen: dict[str, int] = {}
    unique_headers: list[str] = []
    for h in headers:
        if h in seen:
            seen[h] += 1
            unique_headers.append(f"{h}_{seen[h]}")
        else:
            seen[h] = 0
            unique_headers.append(h)

    df = raw_df.iloc[header_idx + 1 :].copy()
    df.columns = unique_headers
    df = df.dropna(how="all")
    df = df.loc[:, ~df.columns.str.startswith("Unnamed:")]
    df = df.reset_index(drop=True)

    if df.empty or len(df.columns) < 2:
        raise StatementImportError(
            "Could not find a valid transaction table with at least 2 columns and 1 data row."
        )
    return df


def read_statement_file(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Parse a CSV or Excel statement into a cleaned DataFrame with friendly errors."""
    ok, error_msg = validate_statement_upload(filename, len(file_bytes))
    if not ok:
        raise StatementImportError(error_msg)

    ext = Path(filename).suffix.lower()

    if ext == ".csv":
        last_err: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = file_bytes.decode(encoding)
                if not text.strip():
                    raise StatementImportError("The CSV file is empty.")
                parsed_rows = [
                    row for row in csv.reader(io.StringIO(text))
                    if any(cell.strip() for cell in row)
                ]
                if not parsed_rows:
                    raise StatementImportError("The CSV file is empty.")
                max_cols = max(len(r) for r in parsed_rows)
                padded = [r + [""] * (max_cols - len(r)) for r in parsed_rows]
                raw_df = pd.DataFrame(padded, dtype=str)
                return _finalize_dataframe(raw_df)
            except StatementImportError:
                raise
            except (UnicodeDecodeError, csv.Error) as exc:
                last_err = exc
                continue
        raise StatementImportError(
            f"Could not read the CSV file. Please check that it is a valid, uncorrupted CSV ({last_err})."
        )

    # Excel (.xlsx / .xls)
    engine = "openpyxl" if ext == ".xlsx" else "xlrd"
    try:
        raw_df = pd.read_excel(
            io.BytesIO(file_bytes),
            header=None,
            dtype=str,
            engine=engine,
        )
    except Exception as exc:
        raise StatementImportError(
            f"Could not open the Excel file '{filename}'. Make sure it is not password-protected or corrupted ({exc})."
        ) from exc

    return _finalize_dataframe(raw_df)


def suggest_columns(columns: list[str]) -> dict[str, str | None]:
    """Guess Date, Description, Debit, and Credit column names from headers."""
    lower_map = {c: c.lower() for c in columns}

    def _pick(patterns: tuple[str, ...]) -> str | None:
        for pat in patterns:
            for col, low in lower_map.items():
                if pat in low:
                    return col
        return None

    date_col = _pick(("txn date", "transaction date", "value date", "date"))
    desc_col = _pick(("narration", "description", "particulars", "remarks", "details", "memo"))
    debit_col = _pick(("debit", "withdrawal", "dr", "paid out", "expense"))
    credit_col = _pick(("credit", "deposit", "cr", "paid in", "income"))

    return {
        "date_col": date_col or columns[0],
        "description_col": desc_col or (columns[1] if len(columns) > 1 else columns[0]),
        "debit_col": debit_col,
        "credit_col": credit_col,
    }


def _make_fingerprint(
    bank_profile: str,
    tx_date: str,
    norm_desc: str,
    amount_paise: int,
    direction: str,
    occurrence_idx: int,
) -> str:
    payload = f"{bank_profile.strip().lower()}|{tx_date}|{norm_desc}|{amount_paise}|{direction}|{occurrence_idx}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def prepare_transactions_from_df(
    df: pd.DataFrame,
    bank_profile: str,
    date_col: str,
    description_col: str,
    debit_col: str | None,
    credit_col: str | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate mapped columns and convert DataFrame rows into transaction dicts."""
    if not bank_profile.strip():
        raise StatementImportError("Please enter a bank or account name (e.g. 'HDFC Savings').")

    required_cols = [date_col, description_col]
    for col in required_cols:
        if not col or col not in df.columns:
            raise StatementImportError(f"Selected column '{col}' was not found in the file.")

    if not debit_col and not credit_col:
        raise StatementImportError("Please map at least one of Debit or Credit columns.")

    for col in (debit_col, credit_col):
        if col and col not in df.columns:
            raise StatementImportError(f"Selected column '{col}' was not found in the file.")

    prepared: list[dict[str, Any]] = []
    warnings: list[str] = []
    occ_counter: Counter[tuple[str, str, int, str]] = Counter()
    same_signed_col = bool(debit_col and credit_col and debit_col == credit_col)

    for idx, row in df.iterrows():
        raw_date = row.get(date_col)
        raw_desc = row.get(description_col)
        desc_text = str(raw_desc).strip() if pd.notna(raw_desc) else ""

        # Skip obvious footer/balance-only rows without a date
        tx_date = parse_date_iso(raw_date)
        if not tx_date:
            if desc_text:
                warnings.append(f"Row {idx + 1}: skipped (unrecognized date '{raw_date}').")
            continue

        if not desc_text or desc_text.lower() in {"nan", "none"}:
            desc_text = "Bank Transaction"

        direction: str | None = None
        amount_paise: int | None = None

        if same_signed_col and debit_col:
            raw_val = str(row.get(debit_col) or "").strip()
            parsed = parse_amount_to_paise(raw_val)
            if parsed is not None:
                is_neg = raw_val.startswith("-") or (raw_val.startswith("(") and raw_val.endswith(")"))
                direction = "debit" if is_neg else "credit"
                amount_paise = parsed
        else:
            debit_paise = parse_amount_to_paise(row.get(debit_col)) if debit_col else None
            credit_paise = parse_amount_to_paise(row.get(credit_col)) if credit_col else None

            if debit_paise and credit_paise:
                warnings.append(
                    f"Row {idx + 1}: both Debit and Credit have values; using Debit."
                )
                direction = "debit"
                amount_paise = debit_paise
            elif debit_paise:
                direction = "debit"
                amount_paise = debit_paise
            elif credit_paise:
                direction = "credit"
                amount_paise = credit_paise

        if not direction or not amount_paise:
            warnings.append(f"Row {idx + 1}: skipped (no valid Debit/Credit amount).")
            continue

        norm_desc = normalize_description(desc_text)
        occ_key = (tx_date, norm_desc, amount_paise, direction)
        occ_idx = occ_counter[occ_key]
        occ_counter[occ_key] += 1

        fingerprint = _make_fingerprint(
            bank_profile=bank_profile,
            tx_date=tx_date,
            norm_desc=norm_desc,
            amount_paise=amount_paise,
            direction=direction,
            occurrence_idx=occ_idx,
        )

        prepared.append(
            {
                "tx_date": tx_date,
                "description": desc_text,
                "normalized_description": norm_desc,
                "amount_paise": amount_paise,
                "direction": direction,
                "fingerprint": fingerprint,
            }
        )

    if not prepared:
        sample_errs = " ".join(warnings[:3])
        raise StatementImportError(
            f"No valid transactions could be parsed from this file. {sample_errs}".strip()
        )

    return prepared, warnings
