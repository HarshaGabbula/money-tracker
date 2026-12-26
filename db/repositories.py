"""Parameterized SQLite repository functions for Money Tracker."""

from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path
from typing import Any

from config.defaults import BILLING_CYCLES, CATEGORIES, DEFAULT_CATEGORY_RULES, SUBSCRIPTION_TYPES
from db.database import ensure_secure_file, get_connection, init_db, resolve_db_path
from services.formatting import format_date_display, paise_to_inr, sanitize_csv_cell


# --- App Settings & PIN Lock ---

def get_setting(key: str, db_path: Path | None = None) -> str | None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None


def set_setting(key: str, value: str, db_path: Path | None = None) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = datetime('now')
            """,
            (key, value),
        )


def delete_setting(key: str, db_path: Path | None = None) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))


def is_pin_enabled(db_path: Path | None = None) -> bool:
    return get_setting("pin_hash", db_path) is not None and get_setting("pin_salt", db_path) is not None


def save_pin(salt_hex: str, hash_hex: str, db_path: Path | None = None) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at) VALUES ('pin_salt', ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')
            """,
            (salt_hex,),
        )
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at) VALUES ('pin_hash', ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')
            """,
            (hash_hex,),
        )


def clear_pin(db_path: Path | None = None) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM app_settings WHERE key IN ('pin_salt', 'pin_hash')")


# --- Column Mappings ---

def save_column_mapping(
    bank_profile: str,
    date_col: str,
    description_col: str,
    debit_col: str | None,
    credit_col: str | None,
    header_signature: str | None,
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO column_mappings (
                bank_profile, date_col, description_col, debit_col, credit_col, header_signature, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(bank_profile) DO UPDATE SET
                date_col = excluded.date_col,
                description_col = excluded.description_col,
                debit_col = excluded.debit_col,
                credit_col = excluded.credit_col,
                header_signature = excluded.header_signature,
                updated_at = datetime('now')
            """,
            (bank_profile.strip(), date_col, description_col, debit_col, credit_col, header_signature),
        )


def get_all_column_mappings(db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM column_mappings ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def find_matching_mapping(header_signature: str, db_path: Path | None = None) -> dict[str, Any] | None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM column_mappings WHERE header_signature = ? ORDER BY updated_at DESC LIMIT 1",
            (header_signature,),
        ).fetchone()
        return dict(row) if row else None


# --- Transactions & Import Batches ---

def insert_import_batch_and_transactions(
    filename: str,
    bank_profile: str,
    rows: list[dict[str, Any]],
    db_path: Path | None = None,
) -> dict[str, int]:
    """Atomically create an import batch and insert non-duplicate transactions."""
    init_db(db_path)
    imported = 0
    skipped = 0

    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO import_batches (filename, bank_profile, rows_imported, rows_skipped_duplicate)
            VALUES (?, ?, 0, 0)
            """,
            (filename, bank_profile),
        )
        batch_id = cursor.lastrowid

        for row in rows:
            try:
                conn.execute(
                    """
                    INSERT INTO transactions (
                        tx_date, description, normalized_description, amount_paise,
                        direction, category, is_transfer, source_type, bank_profile,
                        import_batch_id, fingerprint, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'statement', ?, ?, ?, ?)
                    """,
                    (
                        row["tx_date"],
                        row["description"],
                        row["normalized_description"],
                        row["amount_paise"],
                        row["direction"],
                        row.get("category", "Other"),
                        row.get("is_transfer", 0),
                        bank_profile,
                        batch_id,
                        row["fingerprint"],
                        row.get("notes"),
                    ),
                )
                imported += 1
            except sqlite3.IntegrityError:
                skipped += 1

        conn.execute(
            """
            UPDATE import_batches
            SET rows_imported = ?, rows_skipped_duplicate = ?
            WHERE id = ?
            """,
            (imported, skipped, batch_id),
        )

    ensure_secure_file(resolve_db_path(db_path))
    return {"batch_id": int(batch_id), "imported": imported, "skipped": skipped}


def add_manual_cash_transaction(
    tx_date: str,
    description: str,
    normalized_description: str,
    amount_paise: int,
    direction: str = "debit",
    category: str = "Other",
    notes: str | None = None,
    db_path: Path | None = None,
) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO transactions (
                tx_date, description, normalized_description, amount_paise,
                direction, category, is_transfer, source_type, bank_profile,
                import_batch_id, fingerprint, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'cash', 'Cash', NULL, NULL, ?)
            """,
            (
                tx_date,
                description,
                normalized_description,
                amount_paise,
                direction,
                category,
                1 if category == "Transfers" else 0,
                notes,
            ),
        )
        return int(cursor.lastrowid)


def get_transactions(
    limit: int = 500,
    search: str = "",
    direction: str | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    init_db(db_path)
    query = "SELECT * FROM transactions WHERE 1=1"
    params: list[Any] = []

    if search.strip():
        query += " AND (description LIKE ? OR notes LIKE ? OR bank_profile LIKE ?)"
        like = f"%{search.strip()}%"
        params.extend([like, like, like])

    if direction in ("debit", "credit"):
        query += " AND direction = ?"
        params.append(direction)

    query += " ORDER BY tx_date DESC, id DESC LIMIT ?"
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def delete_transaction(tx_id: int, db_path: Path | None = None) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        return cursor.rowcount > 0


def get_import_batches(db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM import_batches ORDER BY id DESC LIMIT 50"
        ).fetchall()
        return [dict(r) for r in rows]


def undo_import_batch(batch_id: int, db_path: Path | None = None) -> int:
    """Delete an import batch and all its associated transactions via ON DELETE CASCADE."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        tx_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM transactions WHERE import_batch_id = ?",
            (batch_id,),
        ).fetchone()["cnt"]
        conn.execute("DELETE FROM import_batches WHERE id = ?", (batch_id,))
        return int(tx_count)


# --- Backup Export & Confirmed Wipe ---

def export_transactions_csv_bytes(db_path: Path | None = None) -> bytes:
    """Export all transactions as a formula-injection-safe CSV."""
    rows = get_transactions(limit=100_000, db_path=db_path)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "ID",
            "Date (DD/MM/YYYY)",
            "Description",
            "Direction",
            "Amount (INR)",
            "Category",
            "Is Transfer",
            "Source",
            "Bank Profile",
            "Notes",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["id"],
                format_date_display(r["tx_date"]),
                sanitize_csv_cell(r["description"]),
                r["direction"],
                paise_to_inr(r["amount_paise"], include_symbol=False),
                sanitize_csv_cell(r["category"]),
                "Yes" if r["is_transfer"] else "No",
                r["source_type"],
                sanitize_csv_cell(r["bank_profile"] or ""),
                sanitize_csv_cell(r["notes"] or ""),
            ]
        )
    return output.getvalue().encode("utf-8-sig")


def delete_all_financial_data(keep_pin: bool = True, db_path: Path | None = None) -> None:
    """Delete all transactions, import batches, saved mappings, subscriptions, and receipts."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM receipts")
        conn.execute("DELETE FROM transactions")
        conn.execute("DELETE FROM import_batches")
        conn.execute("DELETE FROM column_mappings")
        conn.execute("DELETE FROM subscriptions")
        conn.execute("DELETE FROM category_budgets")
        if not keep_pin:
            conn.execute("DELETE FROM app_settings WHERE key IN ('pin_salt', 'pin_hash')")


# --- Category Rules & Transaction Categorization ---

def seed_default_category_rules(force_reset: bool = False, db_path: Path | None = None) -> None:
    """Seed default keyword rules if the table is empty (or when force_reset=True)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        if force_reset:
            conn.execute("DELETE FROM category_rules")
        else:
            count = conn.execute("SELECT COUNT(*) AS cnt FROM category_rules").fetchone()["cnt"]
            if count > 0:
                return

        conn.executemany(
            """
            INSERT OR IGNORE INTO category_rules (
                keyword, category, direction_filter, priority, is_active, is_user_defined
            ) VALUES (?, ?, ?, ?, 1, 0)
            """,
            DEFAULT_CATEGORY_RULES,
        )


def get_category_rules(active_only: bool = False, db_path: Path | None = None) -> list[dict[str, Any]]:
    seed_default_category_rules(db_path=db_path)
    query = "SELECT * FROM category_rules"
    if active_only:
        query += " WHERE is_active = 1"
    query += " ORDER BY priority DESC, is_user_defined DESC, id ASC"
    with get_connection(db_path) as conn:
        rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]


def upsert_category_rule(
    keyword: str,
    category: str,
    direction_filter: str = "any",
    priority: int = 110,
    is_user_defined: bool = True,
    db_path: Path | None = None,
) -> int:
    """Insert or update a keyword rule (raises ValueError on invalid inputs)."""
    kw = keyword.strip().upper()
    if len(kw) < 2:
        raise ValueError("Keyword must be at least 2 characters.")
    if category not in CATEGORIES:
        raise ValueError(f"Invalid category '{category}'.")
    if direction_filter not in ("any", "debit", "credit"):
        raise ValueError("Direction filter must be 'any', 'debit', or 'credit'.")

    seed_default_category_rules(db_path=db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO category_rules (keyword, category, direction_filter, priority, is_active, is_user_defined)
            VALUES (?, ?, ?, ?, 1, ?)
            ON CONFLICT(keyword, direction_filter) DO UPDATE SET
                category = excluded.category,
                priority = MAX(category_rules.priority, excluded.priority),
                is_active = 1,
                is_user_defined = MAX(category_rules.is_user_defined, excluded.is_user_defined)
            """,
            (kw, category, direction_filter, priority, 1 if is_user_defined else 0),
        )
        row = conn.execute(
            "SELECT id FROM category_rules WHERE keyword = ? AND direction_filter = ?",
            (kw, direction_filter),
        ).fetchone()
        return int(row["id"])


def update_category_rule(
    rule_id: int,
    keyword: str,
    category: str,
    direction_filter: str,
    priority: int,
    is_active: bool,
    db_path: Path | None = None,
) -> None:
    kw = keyword.strip().upper()
    if len(kw) < 2:
        raise ValueError("Keyword must be at least 2 characters.")
    if category not in CATEGORIES:
        raise ValueError(f"Invalid category '{category}'.")
    if direction_filter not in ("any", "debit", "credit"):
        raise ValueError("Direction filter must be 'any', 'debit', or 'credit'.")

    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE category_rules
            SET keyword = ?, category = ?, direction_filter = ?, priority = ?, is_active = ?
            WHERE id = ?
            """,
            (kw, category, direction_filter, priority, 1 if is_active else 0, rule_id),
        )


def delete_category_rule(rule_id: int, db_path: Path | None = None) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM category_rules WHERE id = ?", (rule_id,))
        return cursor.rowcount > 0


def update_transaction_category(tx_id: int, category: str, db_path: Path | None = None) -> bool:
    if category not in CATEGORIES:
        raise ValueError(f"Invalid category '{category}'.")
    init_db(db_path)
    is_transfer = 1 if category == "Transfers" else 0
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE transactions SET category = ?, is_transfer = ? WHERE id = ?",
            (category, is_transfer, tx_id),
        )
        return cursor.rowcount > 0


def get_transaction_by_id(tx_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        return dict(row) if row else None


def bulk_update_transactions_by_keyword(
    keyword: str,
    category: str,
    direction_filter: str = "any",
    db_path: Path | None = None,
) -> int:
    """Update all existing transactions whose normalized description contains keyword."""
    kw = keyword.strip().upper()
    if len(kw) < 2 or category not in CATEGORIES:
        return 0
    is_transfer = 1 if category == "Transfers" else 0
    query = "UPDATE transactions SET category = ?, is_transfer = ? WHERE normalized_description LIKE ?"
    params: list[Any] = [category, is_transfer, f"%{kw}%"]
    if direction_filter in ("debit", "credit"):
        query += " AND direction = ?"
        params.append(direction_filter)

    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(query, params)
        return int(cursor.rowcount)


# --- Subscriptions ---

def add_subscription(
    name: str,
    amount_paise: int,
    billing_cycle: str,
    next_due_date: str,
    sub_type: str = "Other",
    source: str = "manual",
    notes: str | None = None,
    db_path: Path | None = None,
) -> int:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Subscription name is required.")
    if amount_paise <= 0:
        raise ValueError("Amount must be greater than ₹0.")
    if billing_cycle not in BILLING_CYCLES:
        raise ValueError(f"Invalid billing cycle '{billing_cycle}'.")
    if sub_type not in SUBSCRIPTION_TYPES:
        sub_type = "Other"

    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO subscriptions (
                name, sub_type, amount_paise, billing_cycle, next_due_date, is_active, source, notes
            ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (clean_name, sub_type, amount_paise, billing_cycle, next_due_date, source, notes),
        )
        return int(cursor.lastrowid)


def get_subscriptions(active_only: bool = False, db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    query = "SELECT * FROM subscriptions"
    if active_only:
        query += " WHERE is_active = 1"
    query += " ORDER BY is_active DESC, next_due_date ASC, name ASC"
    with get_connection(db_path) as conn:
        rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]


def toggle_subscription_active(sub_id: int, is_active: bool, db_path: Path | None = None) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE subscriptions SET is_active = ? WHERE id = ?",
            (1 if is_active else 0, sub_id),
        )
        return cursor.rowcount > 0


def delete_subscription(sub_id: int, db_path: Path | None = None) -> bool:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))
        return cursor.rowcount > 0


# --- Receipts ---

def save_receipt_record(
    merchant: str,
    receipt_date: str,
    total_paise: int,
    category: str,
    image_filename: str,
    ocr_raw_text: str | None,
    matched_transaction_id: int | None,
    linked_existing: bool,
    db_path: Path | None = None,
) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO receipts (
                merchant, receipt_date, total_paise, category,
                image_filename, ocr_raw_text, matched_transaction_id, linked_existing
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                merchant.strip(),
                receipt_date,
                total_paise,
                category if category in CATEGORIES else "Other",
                image_filename,
                ocr_raw_text,
                matched_transaction_id,
                1 if linked_existing else 0,
            ),
        )
        return int(cursor.lastrowid)


def add_receipt_transaction(
    tx_date: str,
    description: str,
    normalized_description: str,
    amount_paise: int,
    category: str,
    notes: str | None = None,
    db_path: Path | None = None,
) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO transactions (
                tx_date, description, normalized_description, amount_paise,
                direction, category, is_transfer, source_type, bank_profile,
                import_batch_id, fingerprint, notes
            ) VALUES (?, ?, ?, ?, 'debit', ?, ?, 'receipt', 'Receipt', NULL, NULL, ?)
            """,
            (
                tx_date,
                description,
                normalized_description,
                amount_paise,
                category if category in CATEGORIES else "Other",
                1 if category == "Transfers" else 0,
                notes,
            ),
        )
        return int(cursor.lastrowid)


def get_receipts(db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM receipts ORDER BY receipt_date DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


# --- Monthly Budgets & Savings Goal ---

_DEFAULT_BUDGETS_PAISE: dict[str, int] = {
    "Food": 400_000,           # ₹4,000
    "Groceries": 600_000,      # ₹6,000
    "Transport": 250_000,      # ₹2,500
    "Rent": 1_800_000,         # ₹18,000
    "Bills": 300_000,          # ₹3,000
    "Shopping": 500_000,       # ₹5,000
    "Entertainment": 200_000,  # ₹2,000
    "Health": 200_000,         # ₹2,000
    "Education": 300_000,      # ₹3,000
    "Subscriptions": 150_000,  # ₹1,500
    "Other": 200_000,          # ₹2,000
}


def get_category_budgets(db_path: Path | None = None) -> dict[str, int]:
    """Return monthly budget limits (in paise) per spending category."""
    init_db(db_path)
    budgets = dict(_DEFAULT_BUDGETS_PAISE)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT category, monthly_limit_paise FROM category_budgets").fetchall()
        for r in rows:
            budgets[r["category"]] = int(r["monthly_limit_paise"])
    return budgets


def set_category_budget(category: str, monthly_limit_paise: int, db_path: Path | None = None) -> None:
    if category not in CATEGORIES:
        raise ValueError(f"Invalid category '{category}'.")
    if monthly_limit_paise < 0:
        raise ValueError("Budget limit cannot be negative.")
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO category_budgets (category, monthly_limit_paise, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(category) DO UPDATE SET
                monthly_limit_paise = excluded.monthly_limit_paise,
                updated_at = datetime('now')
            """,
            (category, monthly_limit_paise),
        )


def get_savings_goal_paise(db_path: Path | None = None) -> int:
    val = get_setting("savings_goal_paise", db_path=db_path)
    if val is None:
        return 2_000_000  # Default ₹20,000/month
    try:
        return max(0, int(val))
    except ValueError:
        return 2_000_000


def set_savings_goal_paise(goal_paise: int, db_path: Path | None = None) -> None:
    if goal_paise < 0:
        raise ValueError("Savings goal cannot be negative.")
    set_setting("savings_goal_paise", str(int(goal_paise)), db_path=db_path)
