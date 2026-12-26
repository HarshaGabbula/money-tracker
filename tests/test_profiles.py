"""Automated tests for private password-protected workspaces and isolated demo sessions."""

from __future__ import annotations

from pathlib import Path

import pytest

from db.database import _resolve_writable_data_dir, init_db, set_active_profile_context
from db.repositories import add_manual_cash_transaction, get_transactions
from db.workspaces import (
    authenticate_workspace,
    change_workspace_passcode,
    create_ephemeral_demo_workspace,
    delete_workspace,
    get_workspace_paths,
    has_unclaimed_legacy_local_data,
    init_workspaces_db,
    register_workspace,
)
from services.analytics import get_latest_month_spending_badge


def test_private_workspaces_authentication_and_isolation(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    ws_db = data_dir / "workspaces.db"

    init_workspaces_db(ws_db)

    # Weak/short passcode or bad username rejected
    with pytest.raises(ValueError, match="at least 6"):
        register_workspace("harsha", "Harsha", "123", workspaces_db_path=ws_db, data_dir=data_dir)
    with pytest.raises(ValueError, match="Username"):
        register_workspace("a", "A", "secret123", workspaces_db_path=ws_db, data_dir=data_dir)

    ws_a = register_workspace("harsha", "Harsha", "harshaPass99", workspaces_db_path=ws_db, data_dir=data_dir)
    ws_b = register_workspace("riya", "Riya", "riyaPass88", workspaces_db_path=ws_db, data_dir=data_dir)

    with pytest.raises(ValueError, match="already taken"):
        register_workspace("HARSHA", "Other", "anotherPass1", workspaces_db_path=ws_db, data_dir=data_dir)

    # Authentication checks
    assert authenticate_workspace("harsha", "wrongPass", workspaces_db_path=ws_db) is None
    assert authenticate_workspace("nobody", "harshaPass99", workspaces_db_path=ws_db) is None
    authed_a = authenticate_workspace("HARSHA", "harshaPass99", workspaces_db_path=ws_db)
    assert authed_a is not None
    assert authed_a["id"] == ws_a["id"]

    # Add spending in Harsha's workspace
    a_db, a_rec = get_workspace_paths(ws_a["id"], kind=ws_a["kind"], data_dir=data_dir)
    set_active_profile_context(ws_a["id"], a_db, a_rec)
    init_db()
    add_manual_cash_transaction("2026-12-26", "Harsha Private Dinner", "HARSHA PRIVATE DINNER", 75_000, category="Food")
    assert len(get_transactions()) == 1
    assert get_latest_month_spending_badge()["spending_paise"] == 75_000

    # Riya's workspace sees zero of Harsha's data
    b_db, b_rec = get_workspace_paths(ws_b["id"], kind=ws_b["kind"], data_dir=data_dir)
    set_active_profile_context(ws_b["id"], b_db, b_rec)
    init_db()
    assert get_transactions() == []
    assert get_latest_month_spending_badge()["spending_paise"] == 0

    # Change passcode & delete Riya's workspace
    change_workspace_passcode(ws_b["id"], "riyaPass88", "newRiyaPass99", workspaces_db_path=ws_db)
    assert authenticate_workspace("riya", "riyaPass88", workspaces_db_path=ws_db) is None
    assert authenticate_workspace("riya", "newRiyaPass99", workspaces_db_path=ws_db) is not None

    with pytest.raises(ValueError, match="Incorrect passcode"):
        delete_workspace(ws_b["id"], "wrong", workspaces_db_path=ws_db, data_dir=data_dir)

    delete_workspace(ws_b["id"], "newRiyaPass99", workspaces_db_path=ws_db, data_dir=data_dir)
    assert authenticate_workspace("riya", "newRiyaPass99", workspaces_db_path=ws_db) is None
    assert not (data_dir / "workspaces" / ws_b["id"]).exists()


def test_ephemeral_demo_sessions_are_isolated_from_each_other(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    demo1 = create_ephemeral_demo_workspace(data_dir=data_dir)
    demo2 = create_ephemeral_demo_workspace(data_dir=data_dir)
    assert demo1["id"] != demo2["id"]

    d1_db, d1_rec = get_workspace_paths(demo1["id"], kind="demo", data_dir=data_dir)
    d2_db, d2_rec = get_workspace_paths(demo2["id"], kind="demo", data_dir=data_dir)

    set_active_profile_context(demo1["id"], d1_db, d1_rec)
    add_manual_cash_transaction("2026-12-26", "Demo1 Unique Expense", "DEMO1 UNIQUE", 99_900, category="Shopping")
    assert any(t["description"] == "Demo1 Unique Expense" for t in get_transactions())

    set_active_profile_context(demo2["id"], d2_db, d2_rec)
    assert not any(t["description"] == "Demo1 Unique Expense" for t in get_transactions())


def test_claim_legacy_local_data_and_readonly_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    ws_db = data_dir / "workspaces.db"
    legacy_db = data_dir / "money_tracker.db"
    init_db(legacy_db)
    add_manual_cash_transaction("2026-12-20", "Legacy Item", "LEGACY ITEM", 12_300, db_path=legacy_db)

    assert has_unclaimed_legacy_local_data(ws_db, data_dir) is True
    claimed = register_workspace(
        "owner",
        "Owner",
        "ownerPass123",
        claim_legacy_local=True,
        workspaces_db_path=ws_db,
        data_dir=data_dir,
    )
    assert claimed["kind"] == "legacy"
    assert has_unclaimed_legacy_local_data(ws_db, data_dir) is False

    import db.database as db_mod

    monkeypatch.setattr(db_mod, "PROJECT_ROOT", tmp_path / "ro_root")
    orig_mkdir = Path.mkdir

    def fake_mkdir(self: Path, *args, **kwargs) -> None:
        if "ro_root" in str(self):
            raise PermissionError("Read-only filesystem")
        orig_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fake_mkdir)
    resolved = _resolve_writable_data_dir()
    assert "money_tracker_data" in str(resolved)
    assert resolved.exists()
