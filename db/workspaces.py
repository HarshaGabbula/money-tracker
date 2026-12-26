"""Private password-protected user workspaces and ephemeral per-session demos."""

from __future__ import annotations

import re
import shutil
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from db.database import (
    DEFAULT_DATA_DIR,
    DEFAULT_DB_PATH,
    ensure_secure_dir,
    ensure_secure_file,
    init_db,
)
from services.demo_loader import load_demo_sample_data
from services.security import hash_passcode, verify_passcode

DEFAULT_WORKSPACES_DB_PATH = DEFAULT_DATA_DIR / "workspaces.db"
_SAFE_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
_SAFE_ID_RE = re.compile(r"^[a-z0-9_-]{2,40}$")
# Dummy scrypt pair used for constant-time rejection when a username does not exist
_DUMMY_SALT = "00" * 16
_DUMMY_HASH = "00" * 32


def _ws_conn(workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH) -> sqlite3.Connection:
    ensure_secure_dir(workspaces_db_path.parent)
    conn = sqlite3.connect(str(workspaces_db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


def init_workspaces_db(workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH) -> None:
    """Initialize the private workspaces authentication registry."""
    with _ws_conn(workspaces_db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workspaces (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                passcode_salt TEXT NOT NULL,
                passcode_hash TEXT NOT NULL,
                is_legacy_local INTEGER NOT NULL DEFAULT 0 CHECK (is_legacy_local IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
    ensure_secure_file(workspaces_db_path)


def get_workspace_paths(
    workspace_id: str,
    kind: str = "private",
    data_dir: Path = DEFAULT_DATA_DIR,
) -> tuple[Path, Path]:
    """Return isolated (db_path, receipts_dir) for a private or demo workspace."""
    if not _SAFE_ID_RE.match(workspace_id):
        raise ValueError("Invalid workspace ID.")
    if kind == "legacy":
        return data_dir / "money_tracker.db", data_dir / "receipts"
    folder = "demos" if kind == "demo" else "workspaces"
    base = data_dir / folder / workspace_id
    return base / "money_tracker.db", base / "receipts"


def has_unclaimed_legacy_local_data(
    workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> bool:
    """True when a local pre-existing money_tracker.db exists and has not been claimed yet."""
    legacy_db = data_dir / "money_tracker.db"
    if not legacy_db.exists():
        return False
    init_workspaces_db(workspaces_db_path)
    with _ws_conn(workspaces_db_path) as conn:
        row = conn.execute("SELECT 1 FROM workspaces WHERE is_legacy_local = 1 LIMIT 1").fetchone()
        return row is None


def register_workspace(
    username: str,
    display_name: str,
    passcode: str,
    claim_legacy_local: bool = False,
    workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> dict[str, Any]:
    """Create a new private password-protected workspace with its own isolated DB."""
    clean_user = username.strip().lower()
    if not _SAFE_USERNAME_RE.match(clean_user):
        raise ValueError("Username must be 3–32 characters (letters, numbers, ., _, -).")

    clean_name = (display_name or clean_user).strip()
    if len(clean_name) < 2 or len(clean_name) > 40:
        raise ValueError("Display name must be between 2 and 40 characters.")

    if not passcode or len(passcode) < 6:
        raise ValueError("Passcode must be at least 6 characters for privacy.")

    salt_hex, hash_hex = hash_passcode(passcode)
    init_workspaces_db(workspaces_db_path)

    wid = f"w_{uuid.uuid4().hex[:12]}"
    kind = "legacy" if (claim_legacy_local and has_unclaimed_legacy_local_data(workspaces_db_path, data_dir)) else "private"

    try:
        with _ws_conn(workspaces_db_path) as conn:
            conn.execute(
                """
                INSERT INTO workspaces (id, username, display_name, passcode_salt, passcode_hash, is_legacy_local)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (wid, clean_user, clean_name, salt_hex, hash_hex, 1 if kind == "legacy" else 0),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError("That username is already taken. Please choose another.") from exc

    db_path, receipts_dir = get_workspace_paths(wid, kind=kind, data_dir=data_dir)
    ensure_secure_dir(receipts_dir)
    init_db(db_path)

    return {
        "id": wid,
        "username": clean_user,
        "display_name": clean_name,
        "kind": kind,
    }


def authenticate_workspace(
    username: str,
    passcode: str,
    workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH,
) -> dict[str, Any] | None:
    """Authenticate a private workspace; returns None on any invalid credentials."""
    clean_user = (username or "").strip().lower()
    if not clean_user or not passcode:
        return None

    init_workspaces_db(workspaces_db_path)
    with _ws_conn(workspaces_db_path) as conn:
        row = conn.execute(
            """
            SELECT id, username, display_name, passcode_salt, passcode_hash, is_legacy_local
            FROM workspaces
            WHERE username = ?
            """,
            (clean_user,),
        ).fetchone()

    if not row:
        verify_passcode(passcode, _DUMMY_SALT, _DUMMY_HASH)
        return None

    if not verify_passcode(passcode, row["passcode_salt"], row["passcode_hash"]):
        return None

    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "kind": "legacy" if row["is_legacy_local"] else "private",
    }


def get_workspace_by_id(
    workspace_id: str,
    workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH,
) -> dict[str, Any] | None:
    init_workspaces_db(workspaces_db_path)
    with _ws_conn(workspaces_db_path) as conn:
        row = conn.execute(
            "SELECT id, username, display_name, is_legacy_local FROM workspaces WHERE id = ?",
            (workspace_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "kind": "legacy" if row["is_legacy_local"] else "private",
    }


def change_workspace_passcode(
    workspace_id: str,
    current_passcode: str,
    new_passcode: str,
    workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH,
) -> None:
    if not new_passcode or len(new_passcode) < 6:
        raise ValueError("New passcode must be at least 6 characters.")
    init_workspaces_db(workspaces_db_path)
    with _ws_conn(workspaces_db_path) as conn:
        row = conn.execute(
            "SELECT passcode_salt, passcode_hash FROM workspaces WHERE id = ?",
            (workspace_id,),
        ).fetchone()
        if not row or not verify_passcode(current_passcode, row["passcode_salt"], row["passcode_hash"]):
            raise ValueError("Current passcode is incorrect.")
        new_salt, new_hash = hash_passcode(new_passcode)
        conn.execute(
            "UPDATE workspaces SET passcode_salt = ?, passcode_hash = ? WHERE id = ?",
            (new_salt, new_hash, workspace_id),
        )


def delete_workspace(
    workspace_id: str,
    passcode: str,
    workspaces_db_path: Path = DEFAULT_WORKSPACES_DB_PATH,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> None:
    """Verify passcode and permanently delete a private workspace and its data."""
    init_workspaces_db(workspaces_db_path)
    with _ws_conn(workspaces_db_path) as conn:
        row = conn.execute(
            "SELECT passcode_salt, passcode_hash, is_legacy_local FROM workspaces WHERE id = ?",
            (workspace_id,),
        ).fetchone()
        if not row or not verify_passcode(passcode, row["passcode_salt"], row["passcode_hash"]):
            raise ValueError("Incorrect passcode.")
        conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
        is_legacy = bool(row["is_legacy_local"])

    if is_legacy:
        for p in (data_dir / "money_tracker.db",):
            if p.exists():
                p.unlink(missing_ok=True)
        rec = data_dir / "receipts"
        if rec.exists():
            shutil.rmtree(rec, ignore_errors=True)
    else:
        ws_dir = data_dir / "workspaces" / workspace_id
        if ws_dir.exists():
            shutil.rmtree(ws_dir, ignore_errors=True)


def create_ephemeral_demo_workspace(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, Any]:
    """Create a fresh, isolated temporary demo workspace for a single browser session."""
    cleanup_old_demos(data_dir=data_dir)
    wid = f"demo_{uuid.uuid4().hex[:12]}"
    db_path, receipts_dir = get_workspace_paths(wid, kind="demo", data_dir=data_dir)
    ensure_secure_dir(receipts_dir)
    init_db(db_path)
    load_demo_sample_data(db_path=db_path)
    return {
        "id": wid,
        "username": "demo",
        "display_name": "Private Demo Session",
        "kind": "demo",
    }


def cleanup_old_demos(max_age_hours: int = 24, data_dir: Path = DEFAULT_DATA_DIR) -> None:
    """Remove expired temporary demo session folders."""
    demos_root = data_dir / "demos"
    if not demos_root.exists():
        return
    cutoff = time.time() - (max_age_hours * 3600)
    for child in demos_root.iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            pass
