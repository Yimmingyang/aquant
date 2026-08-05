from __future__ import annotations

import hashlib
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class Account:
    id: int
    username: str
    role: str
    is_active: bool


@dataclass(frozen=True)
class HoldingRecord:
    id: int
    account_id: int
    symbol: str
    name: str
    cost_price: float
    quantity: int
    take_profit_price: float | None = None
    stop_loss_price: float | None = None
    note: str = ""

    @property
    def lots(self) -> float:
        return self.quantity / 100


@dataclass(frozen=True)
class WatchlistItem:
    id: int
    account_id: int
    symbol: str
    name: str
    tag: str = ""


@dataclass(frozen=True)
class JournalEntry:
    id: int
    account_id: int
    symbol: str
    title: str
    content: str
    created_at: str


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"{salt.hex()}:{digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    salt_hex, digest_hex = stored.split(":", maxsplit=1)
    return _hash_password(password, bytes.fromhex(salt_hex)).split(":", maxsplit=1)[1] == digest_hex


class PortfolioStore:
    def __init__(self, path: str | Path = "data/aquant.db"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _ensure_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                create table if not exists accounts (
                    id integer primary key autoincrement,
                    username text not null unique,
                    password_hash text not null,
                    role text not null default 'user',
                    is_active integer not null default 1,
                    created_at text not null default current_timestamp
                );

                create table if not exists holdings (
                    id integer primary key autoincrement,
                    account_id integer not null,
                    symbol text not null,
                    name text not null,
                    cost_price real not null,
                    quantity integer not null,
                    take_profit_price real,
                    stop_loss_price real,
                    note text not null default '',
                    updated_at text not null default current_timestamp,
                    unique(account_id, symbol),
                    foreign key(account_id) references accounts(id)
                );

                create table if not exists watchlist (
                    id integer primary key autoincrement,
                    account_id integer not null,
                    symbol text not null,
                    name text not null,
                    tag text not null default '',
                    unique(account_id, symbol),
                    foreign key(account_id) references accounts(id)
                );

                create table if not exists journal_entries (
                    id integer primary key autoincrement,
                    account_id integer not null,
                    symbol text not null,
                    title text not null,
                    content text not null,
                    created_at text not null default current_timestamp,
                    foreign key(account_id) references accounts(id)
                );

                create table if not exists equity_snapshots (
                    id integer primary key autoincrement,
                    account_id integer not null,
                    trade_date text not null,
                    equity real not null,
                    unique(account_id, trade_date),
                    foreign key(account_id) references accounts(id)
                );

                create table if not exists alerts (
                    id integer primary key autoincrement,
                    account_id integer not null,
                    symbol text not null,
                    name text not null default '',
                    kind text not null,
                    threshold real not null,
                    enabled integer not null default 1,
                    last_triggered_at text,
                    created_at text not null default current_timestamp,
                    foreign key(account_id) references accounts(id)
                );
                """
            )

    def bootstrap_admin(self, username: str, password: str) -> Account:
        with self._connect() as db:
            row = db.execute("select * from accounts where username = ?", (username,)).fetchone()
            if row:
                db.execute(
                    "update accounts set password_hash = ?, role = 'admin', is_active = 1 where id = ?",
                    (_hash_password(password), row["id"]),
                )
                row = db.execute("select * from accounts where id = ?", (row["id"],)).fetchone()
                return self._account_from_row(row)
            cursor = db.execute(
                "insert into accounts (username, password_hash, role) values (?, ?, 'admin')",
                (username, _hash_password(password)),
            )
            return Account(cursor.lastrowid, username, "admin", True)

    def authenticate(self, username: str, password: str) -> Account | None:
        with self._connect() as db:
            row = db.execute("select * from accounts where username = ?", (username,)).fetchone()
        if not row or not row["is_active"]:
            return None
        if not _verify_password(password, row["password_hash"]):
            return None
        return self._account_from_row(row)

    def create_account(self, creator_account_id: int, username: str, password: str, role: str = "user") -> Account:
        creator = self.get_account(creator_account_id)
        if creator.role != "admin":
            raise PermissionError("Only administrators can create accounts.")
        if role not in {"admin", "user"}:
            raise ValueError("role must be admin or user")
        with self._connect() as db:
            cursor = db.execute(
                "insert into accounts (username, password_hash, role) values (?, ?, ?)",
                (username, _hash_password(password), role),
            )
            return Account(cursor.lastrowid, username, role, True)

    def reset_password(self, admin_account_id: int, target_account_id: int, new_password: str) -> None:
        admin = self.get_account(admin_account_id)
        if admin.role != "admin":
            raise PermissionError("Only administrators can reset passwords.")
        with self._connect() as db:
            db.execute(
                "update accounts set password_hash = ? where id = ?",
                (_hash_password(new_password), target_account_id),
            )

    def set_account_active(self, admin_account_id: int, target_account_id: int, is_active: bool) -> None:
        admin = self.get_account(admin_account_id)
        if admin.role != "admin":
            raise PermissionError("Only administrators can change account status.")
        with self._connect() as db:
            db.execute(
                "update accounts set is_active = ? where id = ?",
                (1 if is_active else 0, target_account_id),
            )

    def get_account(self, account_id: int) -> Account:
        with self._connect() as db:
            row = db.execute("select * from accounts where id = ?", (account_id,)).fetchone()
        if row is None:
            raise LookupError(f"Account {account_id} does not exist.")
        return self._account_from_row(row)

    def list_accounts(self) -> list[Account]:
        with self._connect() as db:
            rows = db.execute("select * from accounts order by id").fetchall()
        return [self._account_from_row(row) for row in rows]

    def upsert_holding(
        self,
        account_id: int,
        symbol: str,
        name: str,
        cost_price: float,
        lots: float | None = None,
        quantity: int | None = None,
        take_profit_price: float | None = None,
        stop_loss_price: float | None = None,
        note: str = "",
    ) -> HoldingRecord:
        final_quantity = quantity if quantity is not None else int((lots or 0) * 100)
        if final_quantity <= 0:
            raise ValueError("quantity must be positive")
        with self._connect() as db:
            db.execute(
                """
                insert into holdings (
                    account_id, symbol, name, cost_price, quantity,
                    take_profit_price, stop_loss_price, note
                ) values (?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(account_id, symbol) do update set
                    name = excluded.name,
                    cost_price = excluded.cost_price,
                    quantity = excluded.quantity,
                    take_profit_price = excluded.take_profit_price,
                    stop_loss_price = excluded.stop_loss_price,
                    note = excluded.note,
                    updated_at = current_timestamp
                """,
                (
                    account_id,
                    symbol,
                    name,
                    cost_price,
                    final_quantity,
                    take_profit_price,
                    stop_loss_price,
                    note,
                ),
            )
            row = db.execute(
                "select * from holdings where account_id = ? and symbol = ?",
                (account_id, symbol),
            ).fetchone()
        return self._holding_from_row(row)

    def list_holdings(self, account_id: int) -> list[HoldingRecord]:
        with self._connect() as db:
            rows = db.execute("select * from holdings where account_id = ? order by symbol", (account_id,)).fetchall()
        return [self._holding_from_row(row) for row in rows]

    def delete_holding(self, account_id: int, symbol: str) -> None:
        with self._connect() as db:
            db.execute("delete from holdings where account_id = ? and symbol = ?", (account_id, symbol))

    def holdings_frame(self, account_id: int) -> pd.DataFrame:
        return pd.DataFrame([holding.__dict__ for holding in self.list_holdings(account_id)])

    def add_watchlist_item(self, account_id: int, symbol: str, name: str, tag: str = "") -> WatchlistItem:
        with self._connect() as db:
            db.execute(
                """
                insert into watchlist (account_id, symbol, name, tag)
                values (?, ?, ?, ?)
                on conflict(account_id, symbol) do update set name = excluded.name, tag = excluded.tag
                """,
                (account_id, symbol, name, tag),
            )
            row = db.execute(
                "select * from watchlist where account_id = ? and symbol = ?",
                (account_id, symbol),
            ).fetchone()
        return self._watchlist_from_row(row)

    def list_watchlist(self, account_id: int) -> list[WatchlistItem]:
        with self._connect() as db:
            rows = db.execute("select * from watchlist where account_id = ? order by symbol", (account_id,)).fetchall()
        return [self._watchlist_from_row(row) for row in rows]

    def delete_watchlist_item(self, account_id: int, symbol: str) -> None:
        with self._connect() as db:
            db.execute("delete from watchlist where account_id = ? and symbol = ?", (account_id, symbol))

    def add_journal_entry(self, account_id: int, symbol: str, title: str, content: str) -> JournalEntry:
        with self._connect() as db:
            cursor = db.execute(
                "insert into journal_entries (account_id, symbol, title, content) values (?, ?, ?, ?)",
                (account_id, symbol, title, content),
            )
            row = db.execute("select * from journal_entries where id = ?", (cursor.lastrowid,)).fetchone()
        return self._journal_from_row(row)

    def list_journal(self, account_id: int) -> list[JournalEntry]:
        with self._connect() as db:
            rows = db.execute(
                "select * from journal_entries where account_id = ? order by created_at desc, id desc",
                (account_id,),
            ).fetchall()
        return [self._journal_from_row(row) for row in rows]

    def save_equity_snapshot(self, account_id: int, trade_date: str, equity: float) -> None:
        with self._connect() as db:
            db.execute(
                """
                insert into equity_snapshots (account_id, trade_date, equity)
                values (?, ?, ?)
                on conflict(account_id, trade_date) do update set equity = excluded.equity
                """,
                (account_id, trade_date, equity),
            )

    def equity_curve(self, account_id: int) -> pd.DataFrame:
        with self._connect() as db:
            rows = db.execute(
                "select trade_date, equity from equity_snapshots where account_id = ? order by trade_date",
                (account_id,),
            ).fetchall()
        return pd.DataFrame([dict(row) for row in rows])

    def create_alert(self, account_id: int, symbol: str, name: str, kind: str, threshold: float) -> dict[str, object]:
        with self._connect() as db:
            cursor = db.execute(
                "insert into alerts (account_id, symbol, name, kind, threshold) values (?, ?, ?, ?, ?)",
                (account_id, symbol, name, kind, threshold),
            )
            row = db.execute("select * from alerts where id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)

    def list_alerts(self, account_id: int) -> list[dict[str, object]]:
        with self._connect() as db:
            rows = db.execute("select * from alerts where account_id = ? order by id desc", (account_id,)).fetchall()
        return [{**dict(row), "enabled": bool(row["enabled"])} for row in rows]

    def set_alert_enabled(self, account_id: int, alert_id: int, enabled: bool) -> None:
        with self._connect() as db:
            db.execute("update alerts set enabled = ? where id = ? and account_id = ?", (int(enabled), alert_id, account_id))

    def mark_alert_triggered(self, account_id: int, alert_id: int) -> None:
        with self._connect() as db:
            db.execute("update alerts set last_triggered_at = current_timestamp where id = ? and account_id = ?", (alert_id, account_id))

    def delete_alert(self, account_id: int, alert_id: int) -> None:
        with self._connect() as db:
            db.execute("delete from alerts where id = ? and account_id = ?", (alert_id, account_id))

    @staticmethod
    def _account_from_row(row: sqlite3.Row) -> Account:
        return Account(row["id"], row["username"], row["role"], bool(row["is_active"]))

    @staticmethod
    def _holding_from_row(row: sqlite3.Row) -> HoldingRecord:
        return HoldingRecord(
            id=row["id"],
            account_id=row["account_id"],
            symbol=row["symbol"],
            name=row["name"],
            cost_price=row["cost_price"],
            quantity=row["quantity"],
            take_profit_price=row["take_profit_price"],
            stop_loss_price=row["stop_loss_price"],
            note=row["note"],
        )

    @staticmethod
    def _watchlist_from_row(row: sqlite3.Row) -> WatchlistItem:
        return WatchlistItem(row["id"], row["account_id"], row["symbol"], row["name"], row["tag"])

    @staticmethod
    def _journal_from_row(row: sqlite3.Row) -> JournalEntry:
        return JournalEntry(row["id"], row["account_id"], row["symbol"], row["title"], row["content"], row["created_at"])
