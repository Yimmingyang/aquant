from pathlib import Path
from uuid import uuid4

import pytest

from aquant.portfolio.store import PortfolioStore


def _db_path() -> Path:
    root = Path("data") / "test-dbs" / f"portfolio-{uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    return root / "aquant.db"


def test_admin_creates_user_and_user_records_are_isolated():
    store = PortfolioStore(_db_path())
    admin = store.bootstrap_admin("owner", "secret")

    user_a = store.create_account(admin.id, "alice", "alice-pass", role="user")
    user_b = store.create_account(admin.id, "bob", "bob-pass", role="user")
    holding = store.upsert_holding(
        user_a.id,
        symbol="000001.SZ",
        name="平安银行",
        cost_price=10.0,
        lots=3,
        take_profit_price=12.0,
        stop_loss_price=9.0,
    )

    assert holding.quantity == 300
    assert store.authenticate("alice", "alice-pass").id == user_a.id
    assert store.list_holdings(user_a.id)[0].symbol == "000001.SZ"
    assert store.list_holdings(user_b.id) == []


def test_non_admin_cannot_create_accounts():
    store = PortfolioStore(_db_path())
    admin = store.bootstrap_admin("owner", "secret")
    user = store.create_account(admin.id, "alice", "alice-pass")

    with pytest.raises(PermissionError):
        store.create_account(user.id, "mallory", "bad-pass")


def test_admin_can_reset_password_and_disable_accounts():
    store = PortfolioStore(_db_path())
    admin = store.bootstrap_admin("owner", "secret")
    user = store.create_account(admin.id, "alice", "old-pass")

    store.reset_password(admin.id, user.id, "new-pass")
    assert store.authenticate("alice", "old-pass") is None
    assert store.authenticate("alice", "new-pass").id == user.id

    store.set_account_active(admin.id, user.id, False)
    assert store.authenticate("alice", "new-pass") is None


def test_bootstrap_admin_updates_existing_bootstrap_password():
    store = PortfolioStore(_db_path())
    admin = store.bootstrap_admin("admin", "old-pass")

    same_admin = store.bootstrap_admin("admin", "admin")

    assert same_admin.id == admin.id
    assert store.authenticate("admin", "old-pass") is None
    assert store.authenticate("admin", "admin") is not None


def test_watchlist_journal_and_equity_snapshot_round_trip():
    store = PortfolioStore(_db_path())
    admin = store.bootstrap_admin("owner", "secret")

    store.add_watchlist_item(admin.id, "600519.SH", "贵州茅台", tag="核心观察")
    store.add_journal_entry(admin.id, "600519.SH", "突破观察", "放量但未追高")
    store.save_equity_snapshot(admin.id, "2026-06-22", 1_025_000)

    assert store.list_watchlist(admin.id)[0].tag == "核心观察"
    assert store.list_journal(admin.id)[0].content == "放量但未追高"
    assert store.equity_curve(admin.id).iloc[0]["equity"] == 1_025_000
