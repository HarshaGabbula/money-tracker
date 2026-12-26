"""Automated tests for isolated multi-user profiles."""

from __future__ import annotations

from pathlib import Path

import pytest

from db.database import init_db, set_active_profile_context
from db.profiles import (
    create_profile,
    delete_profile,
    get_profile_paths,
    init_profiles_db,
    list_profiles,
    rename_profile,
)
from db.repositories import add_manual_cash_transaction, get_transactions, is_pin_enabled
from services.analytics import get_latest_month_spending_badge


def test_isolated_user_profiles_and_context_switching(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    profiles_db = data_dir / "profiles.db"

    init_profiles_db(profiles_db)
    profiles = list_profiles(profiles_db)
    assert len(profiles) == 1
    assert profiles[0]["id"] == "default"

    # Create two isolated user profiles (one with PIN, one without)
    riya = create_profile("Riya", avatar="🎓", passcode="1234", profiles_db_path=profiles_db, data_dir=data_dir)
    arjun = create_profile("Arjun", avatar="💼", passcode=None, profiles_db_path=profiles_db, data_dir=data_dir)

    with pytest.raises(ValueError, match="already exists"):
        create_profile("riya", profiles_db_path=profiles_db, data_dir=data_dir)

    # Switch context to Riya and add a transaction
    r_db, r_rec = get_profile_paths(riya["id"], data_dir=data_dir)
    set_active_profile_context(riya["id"], r_db, r_rec)
    init_db()
    assert is_pin_enabled() is True
    add_manual_cash_transaction("2026-12-26", "Riya Coffee", "RIYA COFFEE", 25_000, category="Food")
    assert len(get_transactions()) == 1
    assert get_latest_month_spending_badge()["spending_paise"] == 25_000

    # Switch context to Arjun — must see 0 transactions and PIN off!
    a_db, a_rec = get_profile_paths(arjun["id"], data_dir=data_dir)
    set_active_profile_context(arjun["id"], a_db, a_rec)
    init_db()
    assert is_pin_enabled() is False
    assert get_transactions() == []
    assert get_latest_month_spending_badge()["spending_paise"] == 0

    # Rename & delete Arjun; cannot delete default
    rename_profile(arjun["id"], "Arjun Work", "🚀", profiles_db_path=profiles_db)
    assert any(p["display_name"] == "Arjun Work" for p in list_profiles(profiles_db))

    delete_profile(arjun["id"], profiles_db_path=profiles_db, data_dir=data_dir)
    assert all(p["id"] != arjun["id"] for p in list_profiles(profiles_db))
    assert not (data_dir / "profiles" / arjun["id"]).exists()

    with pytest.raises(ValueError, match="Default Profile"):
        delete_profile("default", profiles_db_path=profiles_db, data_dir=data_dir)
