"""Auto-categorization engine, UPI merchant extractor, and rule learning."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from config.defaults import CATEGORIES
from db.database import DEFAULT_DB_PATH, get_connection, init_db
from db.repositories import (
    bulk_update_transactions_by_keyword,
    get_category_rules,
    get_transaction_by_id,
    update_transaction_category,
    upsert_category_rule,
)

_NOISE_TOKENS = {
    "UPI",
    "IMPS",
    "NEFT",
    "RTGS",
    "DR",
    "CR",
    "ORDER",
    "TXN",
    "REF",
    "PAY",
    "PAYMENT",
    "INDIA",
    "PVT",
    "LTD",
    "TRIP",
    "RIDE",
    "LUNCH",
    "DINNER",
    "BILL",
}


def extract_merchant_keyword(description: str) -> str:
    """Extract a clean merchant keyword from a bank/UPI description for rule learning."""
    text = str(description or "").upper().strip()
    if not text:
        return ""

    # Replace separators with spaces and drop long numeric reference tokens
    tokens = re.split(r"[/\-_|,\s]+", text)
    kept: list[str] = []
    for tok in tokens:
        clean = re.sub(r"[^A-Z0-9]", "", tok)
        if not clean:
            continue
        if clean.isdigit() or len(clean) <= 1:
            continue
        if clean in _NOISE_TOKENS:
            continue
        # Skip mixed alphanumeric UPI ref IDs like 623412AB99
        if sum(c.isdigit() for c in clean) >= 4:
            continue
        kept.append(clean)
        if len(kept) >= 2:
            break

    if kept:
        return " ".join(kept)

    # Fallback: first non-empty chunk of at least 2 chars
    fallback = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", text)).strip()
    return fallback[:24].strip()


def classify_transaction(
    normalized_description: str,
    direction: str,
    rules: list[dict[str, Any]],
) -> str:
    """Match a normalized description against active rules ordered by priority."""
    desc = (normalized_description or "").upper()
    for rule in rules:
        if not rule.get("is_active", 1):
            continue
        dir_filter = rule.get("direction_filter", "any")
        if dir_filter != "any" and dir_filter != direction:
            continue
        kw = str(rule.get("keyword", "")).upper().strip()
        if kw and kw in desc:
            cat = rule.get("category", "Other")
            return cat if cat in CATEGORIES else "Other"
    return "Other"


def categorize_prepared_rows(
    rows: list[dict[str, Any]],
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Assign category and is_transfer to prepared import rows using active rules."""
    rules = get_category_rules(active_only=True, db_path=db_path)
    for row in rows:
        cat = classify_transaction(
            row.get("normalized_description", ""),
            row.get("direction", "debit"),
            rules,
        )
        row["category"] = cat
        row["is_transfer"] = 1 if cat == "Transfers" else 0
    return rows


def reapply_all_rules(db_path: Path | None = None) -> int:
    """Re-evaluate all transactions in the DB against active category rules."""
    init_db(db_path)
    rules = get_category_rules(active_only=True, db_path=db_path)
    updated = 0
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, normalized_description, direction, category, is_transfer FROM transactions"
        ).fetchall()
        for r in rows:
            new_cat = classify_transaction(r["normalized_description"], r["direction"], rules)
            new_transfer = 1 if new_cat == "Transfers" else 0
            if new_cat != r["category"] or new_transfer != r["is_transfer"]:
                conn.execute(
                    "UPDATE transactions SET category = ?, is_transfer = ? WHERE id = ?",
                    (new_cat, new_transfer, r["id"]),
                )
                updated += 1
    return updated


def learn_from_correction(
    tx_id: int,
    new_category: str,
    custom_keyword: str | None = None,
    apply_to_similar: bool = True,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Update a transaction's category and optionally save/apply a learned rule."""
    tx = get_transaction_by_id(tx_id, db_path=db_path)
    if not tx:
        raise ValueError(f"Transaction #{tx_id} not found.")

    update_transaction_category(tx_id, new_category, db_path=db_path)

    keyword = (custom_keyword or extract_merchant_keyword(tx["description"])).strip().upper()
    rule_saved = False
    similar_updated = 0

    if apply_to_similar and len(keyword) >= 2:
        upsert_category_rule(
            keyword=keyword,
            category=new_category,
            direction_filter=tx["direction"],
            priority=110,
            is_user_defined=True,
            db_path=db_path,
        )
        rule_saved = True
        similar_updated = bulk_update_transactions_by_keyword(
            keyword=keyword,
            category=new_category,
            direction_filter=tx["direction"],
            db_path=db_path,
        )

    return {
        "tx_id": tx_id,
        "new_category": new_category,
        "learned_keyword": keyword if rule_saved else None,
        "similar_updated": similar_updated,
    }
