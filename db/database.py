"""SQLite database initialization, active-profile path resolution, and file permissions."""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from contextvars import ContextVar
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _resolve_writable_data_dir() -> Path:
    """Use PROJECT_ROOT/data locally, falling back to /tmp if the app mount is read-only."""
    preferred = PROJECT_ROOT / "data"
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=preferred, prefix=".probe_", delete=True):
            pass
        return preferred
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "money_tracker_data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


DEFAULT_DATA_DIR = _resolve_writable_data_dir()
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "money_tracker.db"
DEFAULT_RECEIPTS_DIR = DEFAULT_DATA_DIR / "receipts"
_SAFE_PROFILE_RE = re.compile(r"^[a-z0-9_-]{2,40}$")

_active_profile_id: ContextVar[str] = ContextVar("active_profile_id", default="default")
_active_db_path: ContextVar[Path] = ContextVar("active_db_path", default=DEFAULT_DB_PATH)
_active_receipts_dir: ContextVar[Path] = ContextVar("active_receipts_dir", default=DEFAULT_RECEIPTS_DIR)


def _streamlit_workspace() -> tuple[str, str] | None:
    """Return (workspace_id, workspace_kind) from Streamlit session_state inside scripts/dialogs."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is None:
            return None
        import streamlit as st

        wid = st.session_state.get("active_workspace_id")
        wkind = st.session_state.get("active_workspace_kind", "private")
        if (
            isinstance(wid, str)
            and _SAFE_PROFILE_RE.match(wid)
            and wkind in ("private", "demo", "legacy")
        ):
            return wid, wkind
    except Exception:
        return None
    return None


def set_active_profile_context(profile_id: str, db_path: Path, receipts_dir: Path) -> None:
    """Bind the active user workspace's isolated DB and receipts directory to the current context."""
    _active_profile_id.set(profile_id)
    _active_db_path.set(db_path)
    _active_receipts_dir.set(receipts_dir)


def get_active_profile_id() -> str:
    ws = _streamlit_workspace()
    return ws[0] if ws is not None else _active_profile_id.get()


def get_active_db_path() -> Path:
    ws = _streamlit_workspace()
    if ws is not None:
        wid, wkind = ws
        if wkind == "legacy":
            return DEFAULT_DB_PATH
        folder = "demos" if wkind == "demo" else "workspaces"
        return DEFAULT_DATA_DIR / folder / wid / "money_tracker.db"
    return _active_db_path.get()


def get_active_receipts_dir() -> Path:
    ws = _streamlit_workspace()
    if ws is not None:
        wid, wkind = ws
        if wkind == "legacy":
            return DEFAULT_RECEIPTS_DIR
        folder = "demos" if wkind == "demo" else "workspaces"
        return DEFAULT_DATA_DIR / folder / wid / "receipts"
    return _active_receipts_dir.get()


def resolve_db_path(db_path: Path | None = None) -> Path:
    return db_path if db_path is not None else get_active_db_path()


def resolve_receipts_dir(receipts_dir: Path | None = None) -> Path:
    return receipts_dir if receipts_dir is not None else get_active_receipts_dir()


def ensure_secure_dir(path: Path) -> None:
    """Create directory if missing and restrict permissions to owner (0700)."""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def ensure_secure_file(path: Path) -> None:
    """Restrict file permissions to owner read/write (0600)."""
    if path.exists():
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and WAL mode (if supported) enabled."""
    resolved = resolve_db_path(db_path)
    ensure_secure_dir(resolved.parent)
    conn = sqlite3.connect(str(resolved), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


def init_db(db_path: Path | None = None) -> None:
    """Create core tables and indexes if they do not exist."""
    resolved = resolve_db_path(db_path)
    with get_connection(resolved) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS import_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                bank_profile TEXT NOT NULL,
                rows_imported INTEGER NOT NULL DEFAULT 0 CHECK (rows_imported >= 0),
                rows_skipped_duplicate INTEGER NOT NULL DEFAULT 0 CHECK (rows_skipped_duplicate >= 0),
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS column_mappings (
                bank_profile TEXT PRIMARY KEY,
                date_col TEXT NOT NULL,
                description_col TEXT NOT NULL,
                debit_col TEXT,
                credit_col TEXT,
                header_signature TEXT,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_date TEXT NOT NULL,
                description TEXT NOT NULL,
                normalized_description TEXT NOT NULL,
                amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
                direction TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
                category TEXT NOT NULL DEFAULT 'Other',
                is_transfer INTEGER NOT NULL DEFAULT 0 CHECK (is_transfer IN (0, 1)),
                source_type TEXT NOT NULL CHECK (source_type IN ('statement', 'cash', 'receipt')),
                bank_profile TEXT,
                import_batch_id INTEGER REFERENCES import_batches(id) ON DELETE CASCADE,
                fingerprint TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_fingerprint
                ON transactions(fingerprint)
                WHERE fingerprint IS NOT NULL;

            CREATE INDEX IF NOT EXISTS idx_transactions_date
                ON transactions(tx_date);

            CREATE INDEX IF NOT EXISTS idx_transactions_category
                ON transactions(category);

            CREATE TABLE IF NOT EXISTS category_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT NOT NULL,
                category TEXT NOT NULL,
                direction_filter TEXT NOT NULL DEFAULT 'any'
                    CHECK (direction_filter IN ('any', 'debit', 'credit')),
                priority INTEGER NOT NULL DEFAULT 50,
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                is_user_defined INTEGER NOT NULL DEFAULT 0 CHECK (is_user_defined IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(keyword, direction_filter)
            );

            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                sub_type TEXT NOT NULL DEFAULT 'Other',
                amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
                billing_cycle TEXT NOT NULL CHECK (billing_cycle IN ('weekly', 'monthly', 'quarterly', 'yearly')),
                next_due_date TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'detected')),
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS receipts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                merchant TEXT NOT NULL,
                receipt_date TEXT NOT NULL,
                total_paise INTEGER NOT NULL CHECK (total_paise > 0),
                category TEXT NOT NULL DEFAULT 'Other',
                image_filename TEXT NOT NULL,
                ocr_raw_text TEXT,
                matched_transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
                linked_existing INTEGER NOT NULL DEFAULT 0 CHECK (linked_existing IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS category_budgets (
                category TEXT PRIMARY KEY,
                monthly_limit_paise INTEGER NOT NULL CHECK (monthly_limit_paise >= 0),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
    ensure_secure_file(resolved)
