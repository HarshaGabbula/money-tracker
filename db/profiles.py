"""Isolated multi-user profile registry and per-profile SQLite/receipts paths."""

from __future__ import annotations

import re
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from db.database import (
    DEFAULT_DATA_DIR,
    ensure_secure_dir,
    ensure_secure_file,
    init_db,
)
from db.repositories import save_pin
from services.security import hash_passcode

DEFAULT_PROFILES_DB_PATH = DEFAULT_DATA_DIR / "profiles.db"
PROFILE_AVATARS = ["✨", "👤", "🎓", "💼", "👨‍👩‍👧‍👦", "🚀", "🌿", "🎧"]
_SAFE_ID_RE = re.compile(r"^[a-z0-9_-]{2,40}$")


def _profiles_conn(profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH) -> sqlite3.Connection:
    ensure_secure_dir(profiles_db_path.parent)
    conn = sqlite3.connect(str(profiles_db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


def init_profiles_db(profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH) -> None:
    """Create the profiles registry table and seed the default profile."""
    with _profiles_conn(profiles_db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                avatar TEXT NOT NULL DEFAULT '✨',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO profiles (id, display_name, avatar)
            VALUES ('default', 'Default Profile', '✨')
            """
        )
    ensure_secure_file(profiles_db_path)


def get_profile_paths(profile_id: str, data_dir: Path = DEFAULT_DATA_DIR) -> tuple[Path, Path]:
    """Return isolated (db_path, receipts_dir) for a validated profile_id."""
    if profile_id == "default":
        return data_dir / "money_tracker.db", data_dir / "receipts"
    if not _SAFE_ID_RE.match(profile_id):
        raise ValueError("Invalid profile ID.")
    base = data_dir / "profiles" / profile_id
    return base / "money_tracker.db", base / "receipts"


def list_profiles(profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH) -> list[dict[str, Any]]:
    init_profiles_db(profiles_db_path)
    with _profiles_conn(profiles_db_path) as conn:
        rows = conn.execute(
            "SELECT id, display_name, avatar, created_at FROM profiles ORDER BY (id != 'default'), created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_profile(profile_id: str, profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH) -> dict[str, Any] | None:
    init_profiles_db(profiles_db_path)
    with _profiles_conn(profiles_db_path) as conn:
        row = conn.execute(
            "SELECT id, display_name, avatar, created_at FROM profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        return dict(row) if row else None


def create_profile(
    display_name: str,
    avatar: str = "👤",
    passcode: str | None = None,
    profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> dict[str, Any]:
    """Create a new isolated user profile with its own SQLite DB and optional PIN."""
    clean_name = display_name.strip()
    if len(clean_name) < 2 or len(clean_name) > 40:
        raise ValueError("Profile name must be between 2 and 40 characters.")

    clean_avatar = avatar if avatar in PROFILE_AVATARS else "👤"
    if passcode:
        salt_hex, hash_hex = hash_passcode(passcode)
    else:
        salt_hex, hash_hex = None, None

    init_profiles_db(profiles_db_path)
    profile_id = f"u_{uuid.uuid4().hex[:10]}"

    try:
        with _profiles_conn(profiles_db_path) as conn:
            conn.execute(
                "INSERT INTO profiles (id, display_name, avatar) VALUES (?, ?, ?)",
                (profile_id, clean_name, clean_avatar),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"A profile named '{clean_name}' already exists.") from exc

    db_path, receipts_dir = get_profile_paths(profile_id, data_dir=data_dir)
    ensure_secure_dir(receipts_dir)
    init_db(db_path)
    if salt_hex and hash_hex:
        save_pin(salt_hex, hash_hex, db_path=db_path)

    return {
        "id": profile_id,
        "display_name": clean_name,
        "avatar": clean_avatar,
    }


def rename_profile(
    profile_id: str,
    new_name: str,
    new_avatar: str,
    profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH,
) -> None:
    clean_name = new_name.strip()
    if len(clean_name) < 2 or len(clean_name) > 40:
        raise ValueError("Profile name must be between 2 and 40 characters.")
    clean_avatar = new_avatar if new_avatar in PROFILE_AVATARS else "👤"
    init_profiles_db(profiles_db_path)
    try:
        with _profiles_conn(profiles_db_path) as conn:
            conn.execute(
                "UPDATE profiles SET display_name = ?, avatar = ? WHERE id = ?",
                (clean_name, clean_avatar, profile_id),
            )
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"A profile named '{clean_name}' already exists.") from exc


def delete_profile(
    profile_id: str,
    profiles_db_path: Path = DEFAULT_PROFILES_DB_PATH,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> None:
    """Delete a non-default profile and its isolated database & receipts directory."""
    if profile_id == "default":
        raise ValueError("The Default Profile cannot be deleted (you can wipe its data in Security & Backup).")
    if not _SAFE_ID_RE.match(profile_id):
        raise ValueError("Invalid profile ID.")

    init_profiles_db(profiles_db_path)
    with _profiles_conn(profiles_db_path) as conn:
        conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))

    profile_dir = data_dir / "profiles" / profile_id
    if profile_dir.exists():
        shutil.rmtree(profile_dir, ignore_errors=True)
