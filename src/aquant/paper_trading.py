from __future__ import annotations

"""Auditable, close-to-open A-share paper-trading workflow.

This module deliberately has no dependency on the QMT adapter and never calls
it.  Signals are created after a completed daily bar and are executed only on
the next available daily bar's open, so a paper result cannot use a price that
was unknown at signal time.
"""

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import json
import os
import logging
from pathlib import Path
import sqlite3
from typing import Callable, Iterator

import pandas as pd

from aquant.backtest.engine import BacktestEngine
from aquant.config import AppConfig
from aquant.models import Order, OrderSide, Position, SignalType
from aquant.reporting.metrics import summarize_returns
from aquant.risk.rules import RiskEngine
from aquant.strategy.a_share_trend_momentum import AShareTrendMomentumStrategy
from aquant.strategy.advanced import ADVANCED_STRATEGY_SPECS, build_advanced_strategy


BarsFetcher = Callable[[str, str, str], pd.DataFrame]


# The router and any reporting/API surface should read the same registered
# risk policy.  These are strategy-specific defaults; constructor percentages
# are retained only as an explicit compatibility fallback for unknown policies.
from aquant.cn_strategy_contract import RULES, risk_policy
STRATEGY_POLICY = risk_policy()
DEFAULT_ENABLED_STRATEGIES = ["A股趋势动量策略", "突破策略", "放量趋势策略"]


@dataclass(frozen=True)
class PaperAccount:
    id: int
    name: str
    initial_cash: float
    cash: float


class PaperTradingStore:
    """SQLite ledger. Every fill is immutable and every position is derivable."""

    def __init__(self, path: str | Path = "data/aquant.db"):
        self.four_manager_mode = os.getenv("AQUANT_FOUR_MANAGERS_ENABLED", "false").lower() in {"true", "1", "yes"}
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("pragma busy_timeout = 30000")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _ensure_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                pragma journal_mode = WAL;
                create table if not exists paper_accounts (
                    id integer primary key autoincrement,
                    name text not null unique,
                    initial_cash real not null,
                    cash real not null,
                    created_at text not null default current_timestamp
                );
                create table if not exists paper_positions (
                    account_id integer not null,
                    symbol text not null,
                    quantity integer not null,
                    available_quantity integer not null,
                    cost_basis real not null,
                    last_price real not null,
                    opened_trade_date text not null,
                    stop_loss_price real,
                    take_profit_price real,
                    strategy_name text,
                    primary key(account_id, symbol),
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_orders (
                    id integer primary key autoincrement,
                    account_id integer not null,
                    symbol text not null,
                    side text not null,
                    quantity integer not null,
                    signal_date text not null,
                    status text not null default 'planned',
                    requested_price real,
                    fill_price real,
                    stop_loss_price real,
                    take_profit_price real,
                    strategy_name text,
                    reason text not null,
                    rejection_reason text,
                    strategy_version text not null,
                    created_at text not null default current_timestamp,
                    filled_at text,
                    unique(account_id, symbol, side, signal_date, strategy_version),
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_fills (
                    id integer primary key autoincrement,
                    order_id integer not null unique,
                    trade_date text not null,
                    price real not null,
                    quantity integer not null,
                    commission real not null,
                    stamp_duty real not null,
                    notional real not null,
                    foreign key(order_id) references paper_orders(id)
                );
                create table if not exists paper_equity_snapshots (
                    account_id integer not null,
                    trade_date text not null,
                    cash real not null,
                    equity real not null,
                    invested_value real not null,
                    primary key(account_id, trade_date),
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_runs (
                    account_id integer not null,
                    trade_date text not null,
                    status text not null,
                    message text not null default '',
                    started_at text,
                    attempt_count integer not null default 0,
                    completed_at text,
                    primary key(account_id, trade_date),
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_candidates (
                    account_id integer not null,
                    trade_date text not null,
                    symbol text not null,
                    selection_rank integer not null,
                    selection_score real not null,
                    strategy_name text not null,
                    action text not null,
                    selected integer not null default 0,
                    stop_loss_price real,
                    take_profit_price real,
                    reason text not null,
                    strategy_votes_json text not null default '[]',
                    primary key(account_id, trade_date, symbol),
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_strategy_settings (
                    account_id integer primary key,
                    enabled_strategies text not null,
                    updated_at text not null default current_timestamp,
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_universe_runs (
                    account_id integer not null,
                    trade_date text not null,
                    rule_version text not null,
                    metadata_source text not null,
                    snapshot_as_of text,
                    snapshot_ready_at text,
                    snapshot_timestamp integer,
                    base_count integer not null,
                    eligible_count integer not null,
                    history_limit integer not null,
                    request_budget integer not null,
                    created_at text not null default current_timestamp,
                    primary key(account_id, trade_date),
                    foreign key(account_id) references paper_accounts(id)
                );
                create table if not exists paper_universe_rows (
                    account_id integer not null,
                    trade_date text not null,
                    symbol text not null,
                    name text not null,
                    exchange text not null,
                    industry text,
                    universe_rank integer,
                    turnover real not null,
                    volume real not null,
                    last_price real,
                    previous_close real,
                    eligible integer not null,
                    selected integer not null,
                    reason text not null,
                    rule_version text not null,
                    snapshot_as_of text,
                    primary key(account_id, trade_date, symbol),
                    foreign key(account_id) references paper_accounts(id)
                );
                """
            )
            self._add_column(db, "paper_positions", "stop_loss_price", "real")
            self._add_column(db, "paper_positions", "take_profit_price", "real")
            self._add_column(db, "paper_positions", "strategy_name", "text")
            self._add_column(db, "paper_orders", "stop_loss_price", "real")
            self._add_column(db, "paper_orders", "take_profit_price", "real")
            self._add_column(db, "paper_orders", "strategy_name", "text")
            self._add_column(db, "paper_runs", "started_at", "text")
            self._add_column(db, "paper_runs", "attempt_count", "integer not null default 0")
            self._add_column(db, "paper_universe_runs", "snapshot_ready_at", "text")
            self._add_column(db, "paper_candidates", "strategy_votes_json", "text not null default '[]'")
            self._add_column(db, "paper_universe_rows", "industry", "text")

    @staticmethod
    def _add_column(db: sqlite3.Connection, table: str, name: str, definition: str) -> None:
        columns = {str(row["name"]) for row in db.execute(f"pragma table_info({table})")}
        if name not in columns:
            db.execute(f"alter table {table} add column {name} {definition}")

    def ensure_account(self, name: str, initial_cash: float) -> PaperAccount:
        with self._connect() as db:
            db.execute(
                "insert or ignore into paper_accounts(name, initial_cash, cash) values (?, ?, ?)",
                (name, initial_cash, initial_cash),
            )
            row = db.execute("select * from paper_accounts where name = ?", (name,)).fetchone()
        return PaperAccount(int(row["id"]), str(row["name"]), float(row["initial_cash"]), float(row["cash"]))

    def account(self, name: str) -> PaperAccount | None:
        with self._connect() as db:
            row = db.execute("select * from paper_accounts where name = ?", (name,)).fetchone()
        return None if row is None else PaperAccount(int(row["id"]), str(row["name"]), float(row["initial_cash"]), float(row["cash"]))

    def positions(self, account_id: int) -> dict[str, Position]:
        with self._connect() as db:
            rows = db.execute("select * from paper_positions where account_id = ?", (account_id,)).fetchall()
        return {
            str(row["symbol"]): Position(
                str(row["symbol"]), int(row["quantity"]), int(row["available_quantity"]), float(row["cost_basis"]), float(row["last_price"])
            )
            for row in rows
        }

    def position_details(self, account_id: int) -> list[dict[str, object]]:
        with self._connect() as db:
            rows = db.execute(
                """select p.*,
                          coalesce(nullif((
                              select u.name from paper_universe_rows u
                              where u.account_id = p.account_id and u.symbol = p.symbol
                              order by u.trade_date desc limit 1
                          ), ''), p.symbol) as name,
                          coalesce((
                              select u.exchange from paper_universe_rows u
                              where u.account_id = p.account_id and u.symbol = p.symbol
                              order by u.trade_date desc limit 1
                          ), case when p.symbol like '%.SH' then 'SH' when p.symbol like '%.SZ' then 'SZ' else '' end) as exchange
                   from paper_positions p
                   where p.account_id = ?
                   order by p.symbol""",
                (account_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def refresh_prices(self, account_id: int, prices: dict[str, float]) -> None:
        with self._connect() as db:
            for symbol, price in prices.items():
                if price > 0:
                    db.execute("update paper_positions set last_price = ? where account_id = ? and symbol = ?", (price, account_id, symbol))

    def release_t_plus_one(self, account_id: int, trade_date: date) -> None:
        with self._connect() as db:
            allocated = db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone()
            if allocated and db.execute('SELECT 1 FROM fm_allocation WHERE account_id=?',(account_id,)).fetchone():
                # Never release all shares using the aggregate's last-buy date.
                from aquant.cn_manager_ownership import Ledger
                from aquant.cn_manager_adapter import TransactionAdapter
                db.execute('BEGIN IMMEDIATE')
                base = json.loads(db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(account_id,)).fetchone()[0])
                from aquant.cn_manager_ownership import MANAGERS
                for symbol, in db.execute('SELECT symbol FROM paper_positions WHERE account_id=?',(account_id,)).fetchall():
                    legacy = next((p for p in base['positions'] if p['symbol']==symbol),None)
                    available = 0
                    if legacy:
                        if not legacy.get('opened_trade_date'):
                            raise ValueError('missing legacy T+1 evidence')
                        available = Ledger(db).legacy_available(account_id,symbol,trade_date.isoformat())
                    available += sum(Ledger(db).available_quantity(account_id,m,symbol,trade_date.isoformat()) for m in MANAGERS)
                    db.execute('UPDATE paper_positions SET available_quantity=? WHERE account_id=? AND symbol=?',(available,account_id,symbol))
            else:
                db.execute('UPDATE paper_positions SET available_quantity=quantity WHERE account_id=? AND opened_trade_date<?',(account_id,trade_date.isoformat()))

    def claim_run(
        self,
        account_id: int,
        trade_date: date,
        *,
        lease_seconds: int = 900,
        now: datetime | None = None,
    ) -> str:
        """Atomically claim a run, reclaiming only retryable or stale attempts.

        Returns ``claimed``, ``completed`` or ``running``. A completed day is
        immutable; a process crash leaves ``running`` behind, which becomes
        reclaimable after the short lease.
        """
        claimed_at = now or datetime.now()
        claimed_text = claimed_at.isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute("begin immediate")
            row = db.execute(
                "select status, started_at from paper_runs where account_id = ? and trade_date = ?",
                (account_id, trade_date.isoformat()),
            ).fetchone()
            if row is None:
                db.execute(
                    """insert into paper_runs(account_id, trade_date, status, started_at, attempt_count)
                       values (?, ?, 'running', ?, 1)""",
                    (account_id, trade_date.isoformat(), claimed_text),
                )
                return "claimed"
            status = str(row["status"])
            if status == "completed":
                return "completed"
            if status == "running" and row["started_at"]:
                try:
                    started_at = datetime.fromisoformat(str(row["started_at"]))
                    if (claimed_at - started_at).total_seconds() < max(1, lease_seconds):
                        return "running"
                except (TypeError, ValueError):
                    pass
            db.execute(
                """update paper_runs
                   set status = 'running', message = '', started_at = ?, completed_at = null,
                       attempt_count = coalesce(attempt_count, 0) + 1
                   where account_id = ? and trade_date = ? and status != 'completed'""",
                (claimed_text, account_id, trade_date.isoformat()),
            )
            return "claimed"

    def start_run(self, account_id: int, trade_date: date) -> bool:
        """Backward-compatible boolean wrapper around :meth:`claim_run`."""
        return self.claim_run(account_id, trade_date) == "claimed"

    def run_status(self, account_id: int, trade_date: date) -> str | None:
        with self._connect() as db:
            row = db.execute(
                "select status from paper_runs where account_id = ? and trade_date = ?",
                (account_id, trade_date.isoformat()),
            ).fetchone()
        return None if row is None else str(row["status"])

    def record_skipped_run(self, account_id: int, trade_date: date, message: str) -> None:
        with self._connect() as db:
            db.execute(
                """insert into paper_runs(account_id, trade_date, status, message, completed_at)
                   values (?, ?, 'skipped', ?, current_timestamp)
                   on conflict(account_id, trade_date) do update set
                   status = case when paper_runs.status = 'completed' then paper_runs.status else 'skipped' end,
                   message = case when paper_runs.status = 'completed' then paper_runs.message else excluded.message end,
                   completed_at = case when paper_runs.status = 'completed' then paper_runs.completed_at else current_timestamp end""",
                (account_id, trade_date.isoformat(), message),
            )

    def record_retryable_run(self, account_id: int, trade_date: date, status: str, message: str) -> None:
        if status not in {"failed", "partial"}:
            raise ValueError("retryable paper run status must be failed or partial")
        with self._connect() as db:
            db.execute(
                """insert into paper_runs(account_id, trade_date, status, message, completed_at)
                   values (?, ?, ?, ?, current_timestamp)
                   on conflict(account_id, trade_date) do update set
                   status = case when paper_runs.status = 'completed' then paper_runs.status else excluded.status end,
                   message = case when paper_runs.status = 'completed' then paper_runs.message else excluded.message end,
                   completed_at = case when paper_runs.status = 'completed' then paper_runs.completed_at else current_timestamp end""",
                (account_id, trade_date.isoformat(), status, message),
            )

    def finish_run(self, account_id: int, trade_date: date, message: str) -> None:
        with self._connect() as db:
            db.execute(
                """update paper_runs set status = 'completed', message = ?, completed_at = current_timestamp
                   where account_id = ? and trade_date = ? and status = 'running'""",
                (message, account_id, trade_date.isoformat()),
            )

    def append_run_message(self, account_id: int, trade_date: date, message: str) -> None:
        """Append an opening execution audit event to the signal-day run."""
        with self._connect() as db:
            db.execute(
                """update paper_runs
                   set message = case when message = '' then ? else message || '; ' || ? end
                   where account_id = ? and trade_date = ?""",
                (message, message, account_id, trade_date.isoformat()),
            )

    def planned_orders(self, account_id: int) -> list[sqlite3.Row]:
        with self._connect() as db:
            return db.execute(
                "select * from paper_orders where account_id = ? and status = 'planned' order by id", (account_id,)
            ).fetchall()

    def plan_order(
        self,
        account_id: int,
        order: Order,
        signal_date: date,
        strategy_version: str,
        *,
        stop_loss_price: float | None = None,
        take_profit_price: float | None = None,
        strategy_name: str | None = None,
    ) -> bool:
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone()
            if exists and db.execute('SELECT 1 FROM fm_allocation WHERE account_id=?',(account_id,)).fetchone():
                raise ValueError('legacy planner frozen on manager-allocated account')
            cursor = db.execute(
                """insert or ignore into paper_orders
                   (account_id, symbol, side, quantity, signal_date, requested_price, stop_loss_price, take_profit_price, strategy_name, reason, strategy_version)
                   values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (account_id, order.symbol, order.side.value, order.quantity, signal_date.isoformat(), order.price, stop_loss_price, take_profit_price, strategy_name, order.reason, strategy_version),
            )
        return cursor.rowcount == 1

    def save_candidates(self, account_id: int, trade_date: date, candidates: list[dict[str, object]]) -> None:
        with self._connect() as db:
            for item in candidates:
                db.execute(
                    """insert into paper_candidates(account_id, trade_date, symbol, selection_rank, selection_score, strategy_name, action, selected, stop_loss_price, take_profit_price, reason, strategy_votes_json)
                       values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       on conflict(account_id, trade_date, symbol) do update set selection_rank=excluded.selection_rank,
                       selection_score=excluded.selection_score, strategy_name=excluded.strategy_name, action=excluded.action,
                       selected=excluded.selected, stop_loss_price=excluded.stop_loss_price, take_profit_price=excluded.take_profit_price,
                       reason=excluded.reason, strategy_votes_json=excluded.strategy_votes_json""",
                    (
                        account_id, trade_date.isoformat(), item["symbol"], item["rank"], item["score"], item["strategy"],
                        item["action"], int(bool(item["selected"])), item.get("stop_loss_price"), item.get("take_profit_price"),
                        item["reason"], json.dumps(item.get("strategy_votes") or [], ensure_ascii=False, separators=(",", ":")),
                    ),
                )

    def save_universe(self, account_id: int, payload: dict[str, object]) -> None:
        trade_date = str(payload["as_of"])
        rule_version = str(payload["rule_version"])
        snapshot_as_of = payload.get("snapshot_as_of")
        with self._connect() as db:
            db.execute(
                """insert into paper_universe_runs
                   (account_id, trade_date, rule_version, metadata_source, snapshot_as_of, snapshot_ready_at, snapshot_timestamp,
                    base_count, eligible_count, history_limit, request_budget)
                   values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   on conflict(account_id, trade_date) do update set
                   rule_version=excluded.rule_version, metadata_source=excluded.metadata_source,
                   snapshot_as_of=excluded.snapshot_as_of, snapshot_ready_at=excluded.snapshot_ready_at,
                   snapshot_timestamp=excluded.snapshot_timestamp,
                   base_count=excluded.base_count, eligible_count=excluded.eligible_count,
                   history_limit=excluded.history_limit, request_budget=excluded.request_budget""",
                (
                    account_id, trade_date, rule_version, str(payload["metadata_source"]), snapshot_as_of,
                    payload.get("snapshot_ready_at"),
                    payload.get("snapshot_timestamp"), int(payload["base_count"]), int(payload["eligible_count"]),
                    int(payload["history_limit"]), int(payload["request_budget"]),
                ),
            )
            db.execute("delete from paper_universe_rows where account_id = ? and trade_date = ?", (account_id, trade_date))
            for item in payload.get("rows", []):
                if not isinstance(item, dict):
                    continue
                db.execute(
                    """insert into paper_universe_rows
                       (account_id, trade_date, symbol, name, exchange, industry, universe_rank, turnover, volume,
                        last_price, previous_close, eligible, selected, reason, rule_version, snapshot_as_of)
                       values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        account_id, trade_date, str(item["symbol"]), str(item.get("name") or item["symbol"]),
                        str(item.get("exchange") or ""), str(item.get("industry") or "").strip() or None, item.get("rank"), float(item.get("turnover") or 0),
                        float(item.get("volume") or 0), item.get("last_price"), item.get("previous_close"),
                        int(bool(item.get("eligible"))), int(bool(item.get("selected"))), str(item.get("reason") or ""),
                        rule_version, snapshot_as_of,
                    ),
                )

    def reject_order(self, order_id: int, reason: str) -> None:
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_orders'").fetchone()
            if exists:
                from aquant.cn_manager_ownership import Ledger
                ledger = Ledger(db)
                if ledger.reservation(order_id):
                    db.execute('BEGIN IMMEDIATE')
                    if ledger.reservation(order_id)['status'] == 'filled':
                        return
                    ledger.cancel(order_id)
                    db.execute("UPDATE paper_orders SET status='rejected',rejection_reason=? WHERE id=? AND status IN ('planned','pending')",(reason,order_id))
                    return
            db.execute("update paper_orders set status = 'rejected', rejection_reason = ? where id = ?", (reason, order_id))

    def apply_fill(self, account_id: int, order_id: int, fill, trade_date: date) -> bool:
        """Atomically persist a fill and return whether it was really applied."""
        notional = fill.quantity * fill.price
        fees = fill.commission + fill.stamp_duty
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            order = db.execute(
                "select * from paper_orders where id = ? and account_id = ? and status = 'planned'",
                (order_id, account_id),
            ).fetchone()
            if order is None:
                return False
            token = None
            has_fm = db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone()
            allocated = has_fm and db.execute('SELECT 1 FROM fm_allocation WHERE account_id=?',(account_id,)).fetchone()
            if allocated:
                if not self.four_manager_mode:
                    raise ValueError('allocated account frozen until manager integration enabled')
                from aquant.cn_manager_adapter import TransactionAdapter
                hook = TransactionAdapter(db)
                token = hook.preflight(order_id, trade_date.isoformat())
                from aquant.cn_manager_execution import fill_preflight
                try:
                    fill_preflight(db, account_id, order_id, fill, getattr(self, '_manager_context', None))
                except (ValueError, KeyError) as exc:
                    hook.ledger.cancel(order_id)
                    db.execute("UPDATE paper_orders SET status='rejected',rejection_reason=? WHERE id=?",('manager_fill_preflight_'+type(exc).__name__+': '+str(exc)[:160],order_id))
                    if token:
                        hook.ledger.cancel(order_id)
                        db.execute("UPDATE paper_orders SET status='rejected' WHERE id=?",(order_id,))
                    return False
                if (str(fill.side.value).upper(),fill.symbol,fill.quantity)!=(token['identity']['side'],token['identity']['symbol'],token['identity']['quantity']):
                    raise ValueError('fill identity differs from reservation')
            account = db.execute("select cash from paper_accounts where id = ?", (account_id,)).fetchone()
            cash = float(account["cash"])
            if fill.side == OrderSide.BUY:
                from .cn_portfolio_guard import enabled as guard_enabled, final_buy_guard
                if guard_enabled():
                    try:
                        guard = final_buy_guard(db, account_id, dict(order), datetime.now().astimezone(), fill=fill, context=getattr(self, '_manager_context', None))
                    except Exception:
                        guard = {"allowed":False,"reason":"guard_unavailable"}
                    if not guard["allowed"]:
                        db.execute("update paper_orders set rejection_reason=? where id=?", (guard["reason"], order_id))
                        if token:
                            hook.ledger.cancel(order_id)
                            db.execute("UPDATE paper_orders SET status='rejected' WHERE id=?",(order_id,))
                        return False
                from .cn_policy import enabled, entry_rejection
                if enabled():
                    failure = entry_rejection(dict(order), fill.price)
                    if failure:
                        db.execute("update paper_orders set status='rejected', rejection_reason=? where id=?", (failure, order_id))
                        if token:
                            hook.ledger.cancel(order_id)
                            db.execute("UPDATE paper_orders SET status='rejected' WHERE id=?",(order_id,))
                        return False
                if cash + 1e-9 < notional + fees:
                    db.execute("update paper_orders set status = 'rejected', rejection_reason = 'insufficient_cash_at_fill' where id = ?", (order_id,))
                    if token:
                        hook.ledger.cancel(order_id)
                        db.execute("UPDATE paper_orders SET status='rejected' WHERE id=?",(order_id,))
                    return False
                old = db.execute("select * from paper_positions where account_id = ? and symbol = ?", (account_id, fill.symbol)).fetchone()
                old_qty = int(old["quantity"]) if old else 0
                old_cost = float(old["cost_basis"]) if old else 0.0
                quantity = old_qty + fill.quantity
                cost = (old_qty * old_cost + notional + fees) / quantity
                old_contract = {k:old[k] for k in ('opened_trade_date','stop_loss_price','take_profit_price','strategy_name')} if token and old else None
                requested = float(order["requested_price"] or fill.price)
                stop = float(order["stop_loss_price"] or 0)
                take = float(order["take_profit_price"] or 0)
                strategy_name = str(order["strategy_name"] or "未记录策略")
                # New policy freezes absolute structure boundaries from the signal.
                if not enabled():
                    stop = round(fill.price * stop / requested, 4) if stop > 0 and requested > 0 else None
                    take = round(fill.price * take / requested, 4) if take > 0 and requested > 0 else None
                db.execute("update paper_accounts set cash = ? where id = ?", (cash - notional - fees, account_id))
                db.execute(
                    """insert into paper_positions(account_id, symbol, quantity, available_quantity, cost_basis, last_price, opened_trade_date, stop_loss_price, take_profit_price, strategy_name)
                       values (?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
                       on conflict(account_id, symbol) do update set quantity = excluded.quantity, available_quantity = 0,
                       cost_basis = excluded.cost_basis, last_price = excluded.last_price, opened_trade_date = excluded.opened_trade_date,
                       stop_loss_price = excluded.stop_loss_price, take_profit_price = excluded.take_profit_price,
                       strategy_name = excluded.strategy_name""",
                    (account_id, fill.symbol, quantity, cost, fill.price, trade_date.isoformat(), stop, take, strategy_name),
                )
                if token:
                    db.execute('UPDATE paper_positions SET available_quantity=? WHERE account_id=? AND symbol=?',(token['available'],account_id,fill.symbol))
                    if old_contract:
                        db.execute('UPDATE paper_positions SET opened_trade_date=?,stop_loss_price=?,take_profit_price=?,strategy_name=? WHERE account_id=? AND symbol=?',(*old_contract.values(),account_id,fill.symbol))
            else:
                if token:
                    db.execute('UPDATE paper_positions SET available_quantity=? WHERE account_id=? AND symbol=?',(token['available'],account_id,fill.symbol))
                position = db.execute("select * from paper_positions where account_id = ? and symbol = ?", (account_id, fill.symbol)).fetchone()
                if position is None or fill.quantity > int(position["available_quantity"]):
                    db.execute("update paper_orders set status = 'rejected', rejection_reason = 't_plus_one_or_missing_position' where id = ?", (order_id,))
                    if token:
                        hook.ledger.cancel(order_id)
                        db.execute("UPDATE paper_orders SET status='rejected' WHERE id=?",(order_id,))
                    return False
                remaining = int(position["quantity"]) - fill.quantity
                db.execute("update paper_accounts set cash = ? where id = ?", (cash + notional - fees, account_id))
                if remaining:
                    db.execute("update paper_positions set quantity = ?, available_quantity = ?, last_price = ? where account_id = ? and symbol = ?", (remaining, min(remaining, int(position["available_quantity"]) - fill.quantity), fill.price, account_id, fill.symbol))
                else:
                    db.execute("delete from paper_positions where account_id = ? and symbol = ?", (account_id, fill.symbol))
            db.execute(
                "insert into paper_fills(order_id, trade_date, price, quantity, commission, stamp_duty, notional) values (?, ?, ?, ?, ?, ?, ?)",
                (order_id, trade_date.isoformat(), fill.price, fill.quantity, fill.commission, fill.stamp_duty, notional),
            )
            db.execute("update paper_orders set status = 'filled', fill_price = ?, filled_at = current_timestamp where id = ?", (fill.price, order_id))
            if token:
                fid = db.execute('SELECT id FROM paper_fills WHERE order_id=?',(order_id,)).fetchone()[0]
                hook.postflight(token, fid)
            return True


    def snapshot(self, account_id: int, trade_date: date) -> dict[str, float]:
        account = self._account_by_id(account_id)
        positions = self.positions(account_id)
        invested = sum(position.market_value for position in positions.values())
        equity = account.cash + invested
        with self._connect() as db:
            db.execute(
                """insert into paper_equity_snapshots(account_id, trade_date, cash, equity, invested_value) values (?, ?, ?, ?, ?)
                   on conflict(account_id, trade_date) do update set cash = excluded.cash, equity = excluded.equity, invested_value = excluded.invested_value""",
                (account_id, trade_date.isoformat(), account.cash, equity, invested),
            )
        return {"cash": round(account.cash, 2), "equity": round(equity, 2), "invested_value": round(invested, 2)}

    def status(self, name: str) -> dict[str, object]:
        account = self.account(name)
        if account is None:
            return {"status": "not_initialized", "account": name}
        with self._connect() as db:
            snapshots = db.execute("select trade_date, equity, cash, invested_value from paper_equity_snapshots where account_id = ? order by trade_date", (account.id,)).fetchall()
            orders = db.execute(
                """select o.*,
                          coalesce((select u.name from paper_universe_rows u
                                    where u.account_id = o.account_id and u.symbol = o.symbol
                                    order by u.trade_date desc limit 1), o.symbol) as name,
                          f.trade_date as fill_trade_date, f.commission, f.stamp_duty, f.notional
                   from paper_orders o left join paper_fills f on f.order_id = o.id
                   where o.account_id = ? order by o.id desc limit 120""",
                (account.id,),
            ).fetchall()
            candidates = db.execute("select * from paper_candidates where account_id = ? order by trade_date desc, selection_rank asc limit 60", (account.id,)).fetchall()
            fills = db.execute("select count(*) as count, coalesce(sum(commission + stamp_duty), 0) as fees from paper_fills where order_id in (select id from paper_orders where account_id = ?)", (account.id,)).fetchone()
            run = db.execute("select * from paper_runs where account_id = ? order by trade_date desc limit 1", (account.id,)).fetchone()
            runs = db.execute(
                """select trade_date, status, message, started_at, attempt_count, completed_at
                   from paper_runs where account_id = ? order by trade_date desc limit 60""",
                (account.id,),
            ).fetchall()
            universe = db.execute(
                "select * from paper_universe_runs where account_id = ? order by trade_date desc limit 1",
                (account.id,),
            ).fetchone()
            universe_rows = [] if universe is None else db.execute(
                """select symbol, name, exchange, universe_rank as rank, turnover, volume, last_price,
                           previous_close, eligible, selected, reason, rule_version, snapshot_as_of, industry
                   from paper_universe_rows where account_id = ? and trade_date = ?
                   order by selected desc, coalesce(universe_rank, 999999), symbol limit 120""",
                (account.id, str(universe["trade_date"])),
            ).fetchall()
        equity = pd.Series([float(row["equity"]) for row in snapshots])
        metrics = summarize_returns(equity, initial_cash=account.initial_cash)
        equity_items: list[dict[str, object]] = []
        previous_equity = float(account.initial_cash)
        peak_equity = float(account.initial_cash)
        for row in snapshots[-180:]:
            item = dict(row)
            current_equity = float(row["equity"])
            cash = float(row["cash"])
            invested = float(row["invested_value"])
            peak_equity = max(peak_equity, current_equity)
            item.update(
                {
                    "daily_pnl": round(current_equity - previous_equity, 2),
                    "daily_return": round(current_equity / previous_equity - 1.0, 8) if previous_equity else 0.0,
                    "cumulative_return": round(current_equity / account.initial_cash - 1.0, 8),
                    "drawdown": round(current_equity / peak_equity - 1.0, 8) if peak_equity else 0.0,
                    "cash_weight": round(cash / current_equity, 8) if current_equity else 0.0,
                    "invested_weight": round(invested / current_equity, 8) if current_equity else 0.0,
                }
            )
            equity_items.append(item)
            previous_equity = current_equity
        candidate_items: list[dict[str, object]] = []
        for row in candidates:
            item = dict(row)
            raw_votes = item.pop("strategy_votes_json", "[]")
            try:
                votes = json.loads(raw_votes or "[]") if isinstance(raw_votes, str) else raw_votes
            except (TypeError, ValueError, json.JSONDecodeError):
                votes = []
            if not isinstance(votes, list):
                votes = []
            if not votes and item.get("strategy_name"):
                votes = [{"strategy": item["strategy_name"], "score": item.get("selection_score", 0), "reason": item.get("reason", "")}]
            item["strategy_votes"] = votes
            candidate_items.append(item)
        return {
            "status": "ready",
            "mode": "paper_only",
            "account": asdict(account),
            "metrics": metrics,
            "positions": self.position_details(account.id),
            "equity": equity_items,
            "orders": [dict(row) for row in orders],
            "candidates": candidate_items,
            "runs": [dict(row) for row in runs],
            "universe": None if universe is None else {**dict(universe), "rows": [dict(row) for row in universe_rows]},
            "fill_count": int(fills["count"]),
            "total_fees": round(float(fills["fees"]), 2),
            "last_run": dict(run) if run else None,
        }

    def _account_by_id(self, account_id: int) -> PaperAccount:
        with self._connect() as db:
            row = db.execute("select * from paper_accounts where id = ?", (account_id,)).fetchone()
        if row is None:
            raise LookupError("paper account does not exist")
        return PaperAccount(int(row["id"]), str(row["name"]), float(row["initial_cash"]), float(row["cash"]))

    def enabled_strategies(self, account_id: int) -> list[str]:
        available = list(STRATEGY_POLICY)
        with self._connect() as db:
            row = db.execute(
                "select enabled_strategies from paper_strategy_settings where account_id = ?",
                (account_id,),
            ).fetchone()
        if row is None:
            return [name for name in available if name in DEFAULT_ENABLED_STRATEGIES]
        try:
            configured = json.loads(str(row["enabled_strategies"]))
        except (TypeError, ValueError, json.JSONDecodeError):
            return available
        selected = [name for name in available if name in configured]
        return selected or [name for name in available if name in DEFAULT_ENABLED_STRATEGIES]

    def set_enabled_strategies(self, account_id: int, strategies: list[str]) -> list[str]:
        available = list(STRATEGY_POLICY)
        selected = [name for name in available if name in strategies]
        if not selected:
            raise ValueError("至少选择一个纸面交易策略。")
        with self._connect() as db:
            db.execute(
                """insert into paper_strategy_settings(account_id, enabled_strategies, updated_at)
                   values (?, ?, current_timestamp)
                   on conflict(account_id) do update set
                   enabled_strategies = excluded.enabled_strategies,
                   updated_at = current_timestamp""",
                (account_id, json.dumps(selected, ensure_ascii=False)),
            )
        return selected


class PaperTradingService:
    strategy_version = "auto_strategy_router_paper_v3_compact"

    def __init__(
        self,
        store: PaperTradingStore,
        config: AppConfig | None = None,
        account_name: str = "system-paper-v1",
        *,
        stop_loss_pct: float = 0.08,
        take_profit_pct: float = 0.18,
    ):
        self.store = store
        self.config = config or AppConfig()
        self.account_name = account_name
        self.execution = BacktestEngine(self.config)
        self.risk = RiskEngine(self.config)
        self.strategy = AShareTrendMomentumStrategy(target_weight=self.config.max_position_pct)
        # Compatibility fallback only. Every registered router choice uses
        # STRATEGY_POLICY and must not silently inherit these global values.
        self.fallback_stop_loss_pct = stop_loss_pct
        self.fallback_take_profit_pct = take_profit_pct

    def run_daily(
        self,
        as_of: date,
        symbols: list[str],
        fetch_bars: BarsFetcher,
        *,
        entry_symbols: set[str] | None = None,
        allow_new_entries: bool = True,
        entry_min_bars: int = 0,
        preclaimed: bool = False,
        universe_payload: dict[str, object] | None = None,
        new_entry_block_reason: str | None = None,
    ) -> dict[str, object]:
        account = self.store.ensure_account(self.account_name, self.config.initial_cash)
        normalized_symbols = list(dict.fromkeys(symbol.strip().upper() for symbol in symbols if symbol.strip()))
        if not normalized_symbols:
            if preclaimed:
                self.store.record_retryable_run(account.id, as_of, "failed", "dynamic universe is empty")
            return {"status": "not_configured", "message": "AQUANT_PAPER_UNIVERSE is empty", "mode": "paper_only"}
        if not preclaimed:
            claim = self.store.claim_run(account.id, as_of)
            if claim == "completed":
                return {"status": "already_completed", "trade_date": as_of.isoformat(), "mode": "paper_only"}
            if claim == "running":
                return {"status": "in_progress", "trade_date": as_of.isoformat(), "mode": "paper_only"}
        if universe_payload is not None:
            self.store.save_universe(account.id, universe_payload)
        frames, load_failures = self._load_frames(normalized_symbols, as_of, fetch_bars)
        active_frames = {symbol: frame for symbol, frame in frames.items() if not frame.empty and pd.Timestamp(frame["trade_date"].iloc[-1]).date() == as_of}
        stale_symbols = sorted(set(frames) - set(active_frames))
        coverage = {
            "requested": len(normalized_symbols),
            "loaded": len(frames),
            "active": len(active_frames),
            "failed": len(load_failures),
            "stale": len(stale_symbols),
            "failed_symbols": sorted(load_failures),
            "stale_symbols": stale_symbols,
            "failure_reasons": load_failures,
        }
        if not active_frames:
            if load_failures:
                result_status = "data_unavailable"
                message = self._coverage_message(result_status, coverage)
                self.store.record_retryable_run(account.id, as_of, "failed", message)
            elif preclaimed and universe_payload is not None and stale_symbols:
                result_status = "partial"
                message = self._coverage_message("selected_history_stale", coverage)
                self.store.record_retryable_run(account.id, as_of, "partial", message)
            else:
                result_status = "market_closed_or_data_stale"
                message = self._coverage_message(result_status, coverage)
                self.store.record_skipped_run(account.id, as_of, message)
            return {"status": result_status, "message": message, "mode": "paper_only", "coverage": coverage}
        try:
            self.store.release_t_plus_one(account.id, as_of)
            close_prices = {symbol: float(frame.iloc[-1]["close"]) for symbol, frame in active_frames.items()}
            self.store.refresh_prices(account.id, close_prices)
            filled, rejected = self._execute_pending(account, as_of, active_frames)
            # A fill occurs at today's open. Re-mark every surviving/new position
            # to today's close before planning and recording end-of-day equity.
            self.store.refresh_prices(account.id, close_prices)
            coverage_complete = coverage["active"] == coverage["requested"]
            planned = self._plan_signals(
                account,
                as_of,
                active_frames,
                allow_entries=coverage_complete and allow_new_entries,
                entry_symbols=entry_symbols,
                entry_min_bars=entry_min_bars,
            )
            snapshot = self.store.snapshot(account.id, as_of)
            run_status = "completed" if coverage_complete else "partial"
            blocked_reason = (
                "coverage_incomplete" if not coverage_complete
                else (new_entry_block_reason or "operator_policy") if not allow_new_entries
                else "none"
            )
            message = self._coverage_message(
                f"filled={filled}; rejected={rejected}; planned={planned}; strategy_router=regime_router_v2; "
                f"new_entries_blocked_due_to_coverage={str(not coverage_complete).lower()}; "
                f"new_entries_blocked={str(blocked_reason != 'none').lower()}; "
                f"new_entry_block_reason={blocked_reason}",
                coverage,
            )
            if run_status == "completed":
                self.store.finish_run(account.id, as_of, message)
            else:
                self.store.record_retryable_run(account.id, as_of, "partial", message)
            return {
                "status": run_status,
                "trade_date": as_of.isoformat(),
                "mode": "paper_only",
                "filled": filled,
                "rejected": rejected,
                "planned": planned,
                "message": message,
                "coverage": coverage,
                **snapshot,
            }
        except Exception as exc:
            message = self._coverage_message(f"run_failed={type(exc).__name__}: {exc}", coverage)
            self.store.record_retryable_run(account.id, as_of, "failed", message)
            raise

    @staticmethod
    def _coverage_message(prefix: str, coverage: dict[str, object]) -> str:
        failed_symbols = ",".join(str(item) for item in coverage["failed_symbols"]) or "none"
        stale_symbols = ",".join(str(item) for item in coverage["stale_symbols"]) or "none"
        return (
            f"{prefix}; coverage={coverage['active']}/{coverage['requested']}; "
            f"loaded={coverage['loaded']}; fetch_failed={coverage['failed']}[{failed_symbols}]; "
            f"stale={coverage['stale']}[{stale_symbols}]"
        )

    def _load_frames(
        self,
        symbols: list[str],
        as_of: date,
        fetch_bars: BarsFetcher,
    ) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
        history_days = 430 if os.getenv("AQUANT_GITHUB_SKILLS_MODE", "off").strip().lower() != "off" else 220
        start = (as_of - timedelta(days=history_days)).isoformat()
        result: dict[str, pd.DataFrame] = {}
        failures: dict[str, str] = {}
        for symbol in symbols:
            try:
                frame = fetch_bars(symbol, start, as_of.isoformat()).copy()
                if frame.empty:
                    failures[symbol] = "empty_frame"
                    continue
                frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
                if history_days > 220:
                    known = frame[frame["trade_date"].dt.date <= as_of]
                    skill_columns = ["open", "high", "low", "close", "volume"]
                    if any(c not in known for c in skill_columns) or known["trade_date"].duplicated().any() or known[skill_columns].isna().any().any():
                        frame.attrs["skill_input_error"] = "duplicate dates or missing OHLCV; skill entries blocked, native exits retained"
                frame = frame.dropna(subset=["trade_date", "open", "high", "low", "close"]).sort_values("trade_date").drop_duplicates("trade_date")
                frame = frame[frame["trade_date"].dt.date <= as_of]
                if not frame.empty:
                    frame["symbol"] = symbol
                    result[symbol] = frame.reset_index(drop=True)
                else:
                    failures[symbol] = "no_valid_bars"
            except Exception as exc:
                failures[symbol] = f"{type(exc).__name__}: {str(exc)[:160]}"
        return result, failures

    def _execute_pending(self, account: PaperAccount, as_of: date, frames: dict[str, pd.DataFrame]) -> tuple[int, int]:
        with self.store._connect() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone() and db.execute("SELECT 1 FROM fm_allocation WHERE account_id=?",(account.id,)).fetchone(): return (0, 0)
        # Intraday matcher owns all fills; never backfill at a historical open.
        if os.getenv("AQUANT_PAPER_INTRADAY_ENABLED", "false").lower() == "true":
            return 0, 0
        filled = rejected = 0
        for record in self.store.planned_orders(account.id):
            frame = frames.get(str(record["symbol"]))
            if frame is None:
                continue
            signal_date = pd.Timestamp(record["signal_date"])
            today = frame[frame["trade_date"].dt.date == as_of]
            if today.empty or as_of <= signal_date.date():
                continue
            bar = today.iloc[-1]
            bar_trade_date = pd.Timestamp(bar["trade_date"]).date()
            side = OrderSide(str(record["side"]))
            order = Order(str(record["symbol"]), side, int(record["quantity"]), float(bar["open"]), reason=str(record["reason"]))
            positions = self.store.positions(account.id)
            if side == OrderSide.BUY:
                if order.symbol not in positions and len(positions) >= self.config.max_holdings:
                    self.store.reject_order(int(record["id"]), "max_holdings")
                    rejected += 1
                    continue
                decision = self.risk.check_order(order, self.store._account_by_id(account.id).cash, positions)
                if not decision.allowed:
                    self.store.reject_order(int(record["id"]), decision.reason_code)
                    rejected += 1
                    continue
            outcome = self.execution.execute_order(order, bar, self.store._account_by_id(account.id).cash, positions)
            if outcome.fill is None:
                # Missing market constraints are a data-quality delay, not a
                # trading rejection. Keep the order planned so the next daily
                # run can retry once suspension/limit fields are available.
                if outcome.reason_code == "execution_constraints_unavailable":
                    continue
                self.store.reject_order(int(record["id"]), outcome.reason_code)
                rejected += 1
                continue
            if self.store.apply_fill(account.id, int(record["id"]), outcome.fill, bar_trade_date):
                filled += 1
            else:
                rejected += 1
        return filled, rejected

    def execute_pending_open(
        self,
        trade_date: date,
        symbols: list[str],
        fetch_bars: BarsFetcher,
    ) -> dict[str, object]:
        """Fill prior-session orders from the current session's real open bar.

        This is intentionally separate from ``run_daily``: the daily close run
        must remain claimable/completable for signal planning, while an opening
        pass can execute yesterday's planned orders as soon as the market opens.
        It never plans new entries or marks a close run complete.
        """
        account = self.store.ensure_account(self.account_name, self.config.initial_cash)
        pending_before = len(self.store.planned_orders(account.id))
        if pending_before == 0 or not symbols:
            return {"status": "no_pending_orders", "trade_date": trade_date.isoformat(), "filled": 0, "rejected": 0}
        frames, failures = self._load_frames(list(dict.fromkeys(symbols)), trade_date, fetch_bars)
        active_frames = {
            symbol: frame
            for symbol, frame in frames.items()
            if not frame.empty and pd.Timestamp(frame["trade_date"].iloc[-1]).date() == trade_date
        }
        if not active_frames:
            return {
                "status": "opening_data_unavailable",
                "trade_date": trade_date.isoformat(),
                "filled": 0,
                "rejected": 0,
                "failures": failures,
            }
        self.store.release_t_plus_one(account.id, trade_date)
        opening_prices = {symbol: float(frame.iloc[-1]["open"]) for symbol, frame in active_frames.items()}
        self.store.refresh_prices(account.id, opening_prices)
        filled, rejected = self._execute_pending(account, trade_date, active_frames)
        self.store.refresh_prices(account.id, opening_prices)
        return {
            "status": "completed",
            "trade_date": trade_date.isoformat(),
            "filled": filled,
            "rejected": rejected,
            "pending_before": pending_before,
        }

    def _plan_signals(
        self,
        account: PaperAccount,
        as_of: date,
        frames: dict[str, pd.DataFrame],
        *,
        allow_entries: bool = True,
        entry_symbols: set[str] | None = None,
        entry_min_bars: int = 0,
    ) -> int:
        with self.store._connect() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone() and db.execute('SELECT 1 FROM fm_allocation WHERE account_id=?',(account.id,)).fetchone(): return 0
        positions = self.store.positions(account.id)
        position_details = {str(item["symbol"]): item for item in self.store.position_details(account.id)}
        pending_orders = self.store.planned_orders(account.id)
        planned_symbols = {str(item["symbol"]) for item in pending_orders}
        # Automatic paper trading is intentionally autonomous.  The strategy
        # settings table is retained for backwards-compatible audit history,
        # but user/admin selections must not change the daily router.
        self.enabled_strategies = set(STRATEGY_POLICY)
        from .cn_policy import enabled as policy_enabled, sleeve, sleeve_usage, LIMITS, VERSION
        stable_policy = policy_enabled()
        signals = []
        for symbol, frame in frames.items():
            if entry_symbols is not None and symbol not in entry_symbols:
                continue
            if len(frame) < max(0, int(entry_min_bars)):
                continue
            if stable_policy and sleeve(frame.attrs.get("industry")) is None:
                continue
            choice = self._select_strategy(frame)
            if choice is not None:
                signals.append((symbol, frame, choice))
        planned = 0
        skill_exposure_budget = min(self.config.max_total_exposure, .40) if stable_policy else self.config.max_total_exposure
        skill_mode = os.getenv("AQUANT_GITHUB_SKILLS_MODE", "off").strip().lower()
        if stable_policy and skill_mode == "active":
            skill_mode = "shadow"
        if skill_mode != "off":
            try:
                from .github_skills.adapter import assess, apply_to_signals, record_assessment
                skill_frames = {symbol: frame for symbol, frame in frames.items() if entry_symbols is None or symbol in entry_symbols}
                assessment = assess(skill_frames, as_of, self.config.max_position_pct, self.config.max_total_exposure, self.config.max_holdings)
                eligible_signals = [item for item in signals if item[0] not in positions and item[0] not in planned_symbols]
                adapted = apply_to_signals(eligible_signals, skill_frames, assessment, "active")
                if skill_mode == "active":
                    signals = adapted
                    skill_exposure_budget = min(skill_exposure_budget, assessment["exposure_budget"])
                elif skill_mode != "shadow":
                    raise ValueError("Unknown GitHub skill mode")
                assessment["native_entry_allocations"] = [{"symbol": symbol, "score": choice["score"], "target_weight": choice["skill_target_weight"]} for symbol, _, choice in adapted]
                record_assessment(self.store.path, account.id, as_of, skill_mode, assessment)
            except Exception:
                # Shadow research cannot veto the native entry or its independent risk policy.
                if skill_mode == "active":
                    allow_entries = False
                    logging.getLogger(__name__).warning("GitHub active assessment failed; new entries blocked")
                else:
                    logging.getLogger(__name__).warning("GitHub shadow unavailable; native entry and risk policy retained")
        from .cn_portfolio_guard import enabled as governance_enabled
        if governance_enabled():
            try:
                from .cn_skill_experiment import record_experiment
                record_experiment(self.store, account.id, as_of, [item for item in signals if item[0] not in positions and item[0] not in planned_symbols], locals().get("assessment"))
            except Exception:
                logging.getLogger(__name__).warning("Independent skill experiment unavailable; native orders unchanged")
        # Risk exits precede discretionary exits. They are still queued for the
        # next available open, never filled at an unknowable intraday price.
        for symbol, position in positions.items():
            frame = frames.get(symbol)
            detail = position_details.get(symbol, {})
            if frame is None or symbol in planned_symbols:
                continue
            close = float(frame.iloc[-1]["close"])
            stop = float(detail.get("stop_loss_price") or 0)
            take = float(detail.get("take_profit_price") or 0)
            trigger = ""
            if stop and close <= stop:
                trigger = f"stop_loss_triggered: close={close:.4f} <= stop={stop:.4f}"
            elif take and close >= take:
                trigger = f"take_profit_triggered: close={close:.4f} >= take={take:.4f}"
            if trigger:
                quantity = position.available_quantity or position.quantity
                strategy_name = str(detail.get("strategy_name") or "未记录策略")
                planned += int(self.store.plan_order(account.id, Order(symbol, OrderSide.SELL, quantity, close, reason=trigger), as_of, self.strategy_version, strategy_name=strategy_name))
                planned_symbols.add(symbol)
        # The strategy router handles entries. Existing positions retain their
        # entry strategy and use hard risk lines plus the robust trend exit
        # produced by AShareTrendMomentumStrategy.
        for symbol, frame in frames.items():
            if symbol not in positions or symbol in planned_symbols:
                continue
            if "volume" not in frame:
                continue  # Protective price exits were handled above; volume-dependent exit cannot be inferred.
            for exit_signal in self.strategy.generate(frame):
                if exit_signal.signal_type == SignalType.EXIT:
                    quantity = positions[symbol].available_quantity or positions[symbol].quantity
                    strategy_name = str(position_details.get(symbol, {}).get("strategy_name") or "A股趋势动量策略")
                    planned += int(self.store.plan_order(account.id, Order(symbol, OrderSide.SELL, quantity, float(frame.iloc[-1]["close"]), reason=f"strategy_exit: {exit_signal.reason}"), as_of, self.strategy_version, strategy_name=strategy_name))
                    planned_symbols.add(symbol)
                    break
        pending_buys = [item for item in pending_orders if str(item["side"]) == OrderSide.BUY.value]
        pending_buy_symbols = {str(item["symbol"]) for item in pending_buys}
        occupied_symbols = set(positions) | pending_buy_symbols
        available_slots = max(0, self.config.max_holdings - len(occupied_symbols))
        ranked_entries = sorted(
            ((symbol, frame, choice) for symbol, frame, choice in signals if symbol not in positions and symbol not in planned_symbols),
            key=lambda item: float(item[2]["score"]), reverse=True,
        )
        reserved_cash = sum(self._estimated_buy_cost(int(item["quantity"]), float(item["requested_price"] or 0)) for item in pending_buys)
        reserved_exposure = sum(int(item["quantity"]) * float(item["requested_price"] or 0) for item in pending_buys)
        candidate_rows: list[dict[str, object]] = []
        for rank, (symbol, frame, choice) in enumerate(ranked_entries, start=1):
            price = float(frame.iloc[-1]["close"])
            stop_loss_pct, take_profit_pct = self._risk_percentages(choice)
            stop = round(price * (1 - stop_loss_pct), 4)
            take = round(price * (1 + take_profit_pct), 4)
            candidate_rows.append({"symbol": symbol, "rank": rank, "score": round(float(choice["score"]), 6), "strategy": choice["strategy"], "strategy_votes": choice.get("strategy_votes", []), "action": "buy_candidate", "selected": False, "stop_loss_price": stop, "take_profit_price": take, "reason": choice["reason"]})
        if governance_enabled():
            from .cn_portfolio_guard import read_guard
            with self.store._connect() as db:
                guard_state = read_guard(db,account.id)
            if guard_state and (guard_state["latched"] or guard_state["reason"]=="ledger_adjustment_review"):
                allow_entries = False
                for row in candidate_rows:row["reason"] += "; portfolio_guard="+guard_state["reason"]
        if not allow_entries:
            self.store.save_candidates(account.id, as_of, candidate_rows)
            return planned
        account_now = self.store._account_by_id(account.id)
        equity = account_now.cash + sum(position.market_value for position in positions.values())
        exposure = sum(position.market_value for position in positions.values())
        sleeves_used = sleeve_usage(self.store, account.id, frames) if stable_policy else {}
        new_slots = 0
        for index, (symbol, frame, choice) in enumerate(ranked_entries):
            if new_slots >= available_slots:
                break
            cash = account_now.cash - reserved_cash
            price = float(frame.iloc[-1]["close"])
            remaining_exposure = equity * skill_exposure_budget - exposure - reserved_exposure
            target_notional = min(
                cash - self.config.min_cash_reserve,
                equity * self.config.max_position_pct,
                equity * float(choice.get("skill_target_weight", self.config.max_position_pct)),
                remaining_exposure,
            )
            bucket = sleeve(frame.attrs.get("industry")) if stable_policy else None
            if stable_policy:
                target_notional = min(target_notional, equity * LIMITS.get(bucket, 0) - sleeves_used.get(bucket, 0))
                candidate_rows[index]["reason"] += f"; policy={VERSION}; sleeve={bucket}; daily_as_of={as_of}; github_rank=shadow"
            quantity = (int(max(0.0, target_notional) / price) // 100) * 100 if price > 0 else 0
            while quantity >= 100 and self._estimated_buy_cost(quantity, price) > cash - self.config.min_cash_reserve:
                quantity -= 100
            if quantity < 100:
                continue
            stop_loss_pct, take_profit_pct = self._risk_percentages(choice)
            stop = round(price * (1 - stop_loss_pct), 4)
            take = round(price * (1 + take_profit_pct), 4)
            # Fees and slippage are included by the risk engine.  The initial
            # target can therefore sit a few cents above the position cap;
            # reduce by one board lot and retry instead of abandoning a valid
            # signal merely because the first sizing estimate was marginally
            # too large.
            positions_now = self.store.positions(account.id)
            while quantity >= 100:
                order = Order(symbol, OrderSide.BUY, quantity, price, reason=f"strategy_selected={choice['strategy']}; {candidate_rows[index]['reason']}")
                if self.risk.check_order(order, cash, positions_now).allowed:
                    break
                quantity -= 100
            if quantity >= 100:
                if self.store.plan_order(
                    account.id, order, as_of, self.strategy_version,
                    stop_loss_price=stop,
                    take_profit_price=take,
                    strategy_name=str(choice["strategy"]),
                ):
                    planned += 1
                    new_slots += 1
                    if stable_policy:
                        sleeves_used[bucket] = sleeves_used.get(bucket, 0) + order.notional
                    candidate_rows[index]["reason"] += f"; execution_target_weight={order.notional / equity:.6f}"
                    reserved_cash += self._estimated_buy_cost(order.quantity, order.price)
                    reserved_exposure += order.notional
                    candidate_rows[index]["selected"] = True
        self.store.save_candidates(account.id, as_of, candidate_rows)
        return planned

    def _estimated_buy_cost(self, quantity: int, requested_price: float) -> float:
        execution_price = requested_price * (1 + self.config.slippage_bps / 10_000)
        notional = max(0, quantity) * max(0.0, execution_price)
        commission = max(notional * self.config.commission_rate, self.config.min_commission) if notional else 0.0
        return notional + commission

    def _risk_percentages(self, choice: dict[str, object]) -> tuple[float, float]:
        policy = STRATEGY_POLICY.get(str(choice.get("strategy", "")))
        if policy is not None:
            return policy["stop_loss_pct"], policy["take_profit_pct"]
        return (
            float(choice.get("stop_loss_pct", self.fallback_stop_loss_pct)),
            float(choice.get("take_profit_pct", self.fallback_take_profit_pct)),
        )

    def _select_strategy(self, frame: pd.DataFrame) -> dict[str, object] | None:
        """Choose one pre-registered strategy from data known at signal close.

        This is a deterministic regime router, not an in-sample parameter
        optimizer. Keeping the rules fixed makes subsequent paper performance
        attributable and prevents silent strategy shopping.
        """
        if len(frame) < 70 or any(c not in frame for c in ["trade_date", "close", "high", "volume"]):
            return None
        ordered = frame.sort_values("trade_date").copy()
        close = pd.to_numeric(ordered["close"], errors="coerce")
        high = pd.to_numeric(ordered["high"], errors="coerce")
        volume = pd.to_numeric(ordered["volume"], errors="coerce")
        if close.tail(70).isna().any() or high.tail(21).isna().any() or volume.tail(21).isna().any():
            return None
        ma5 = close.rolling(5).mean()
        ma20 = close.rolling(20).mean()
        ma60 = close.rolling(60).mean()
        latest = float(close.iloc[-1])
        prior_high = float(high.iloc[-21:-1].max())
        volume_base = float(volume.iloc[-21:-1].mean())
        volume_ratio = float(volume.iloc[-1]) / volume_base if volume_base > 0 else 0.0
        momentum20 = latest / float(close.iloc[-21]) - 1
        slope20 = float(ma20.iloc[-1]) / float(ma20.iloc[-11]) - 1
        delta = close.diff()
        gains = delta.clip(lower=0).rolling(14).mean()
        losses = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gains / losses.replace(0, pd.NA)
        rsi = float((100 - 100 / (1 + rs)).fillna(50).iloc[-1])
        choices: list[dict[str, object]] = []
        if latest > prior_high and latest > float(ma20.iloc[-1]) > float(ma60.iloc[-1]) and volume_ratio >= RULES['A股趋势动量策略']['parameters']['volume_ratio_min']:
            score = 80 + min(10, momentum20 * 100) + min(10, max(0.0, volume_ratio - 1.2) * 5)
            choices.append({"strategy": "A股趋势动量策略", "score": score, "reason": f"上升趋势中放量突破20日高点；20日动量{momentum20:.2%}，量比{volume_ratio:.2f}"})
        if latest > prior_high and volume_ratio >= RULES['突破策略']['parameters']['volume_ratio_min'] and float(ma20.iloc[-1]) >= float(ma60.iloc[-1]) * RULES['突破策略']['parameters']['ma_tolerance']:
            score = 72 + min(12, max(0.0, latest / prior_high - 1) * 200) + min(8, max(0.0, volume_ratio - 1) * 5)
            choices.append({"strategy": "突破策略", "score": score, "reason": f"收盘突破20日高点且量能确认；量比{volume_ratio:.2f}"})
        if float(ma5.iloc[-2]) <= float(ma20.iloc[-2]) and float(ma5.iloc[-1]) > float(ma20.iloc[-1]) and latest > float(ma60.iloc[-1]):
            score = 70 + min(15, max(0.0, slope20) * 300)
            choices.append({"strategy": "双均线趋势策略", "score": score, "reason": f"MA5上穿MA20且价格位于MA60上方；MA20斜率{slope20:.2%}"})
        if rsi <= 30 and latest >= float(ma60.iloc[-1]) * 0.95 and volume_ratio >= 0.7:
            score = 68 + min(15, (30 - rsi) * 0.8) + min(5, volume_ratio)
            choices.append({"strategy": "RSI反转策略", "score": score, "reason": f"长期结构未破坏且RSI超卖；RSI={rsi:.1f}，量比{volume_ratio:.2f}"})
        if latest > float(ma20.iloc[-1]) and volume_ratio >= RULES['放量趋势策略']['parameters']['volume_ratio_min']:
            score = 65 + min(15, max(0.0, volume_ratio - 1.5) * 8) + min(10, max(0.0, momentum20) * 100)
            choices.append({"strategy": "放量趋势策略", "score": score, "reason": f"价格站上MA20且成交量放大；量比{volume_ratio:.2f}，20日动量{momentum20:.2%}"})
        advanced_frame = ordered.copy()
        if "symbol" not in advanced_frame:
            advanced_frame["symbol"] = "__single__"
        for _advanced_key, advanced_name, _ in ADVANCED_STRATEGY_SPECS:
            try:
                advanced_signals = build_advanced_strategy(advanced_name).generate(advanced_frame)
            except Exception:
                advanced_signals = []
            if any(signal.signal_type == SignalType.ENTER for signal in advanced_signals):
                choices.append({"strategy": advanced_name, "score": 64.0, "reason": f"{advanced_name} 达到进场阈值；使用可用历史因子评分"})
        enabled = getattr(self, "enabled_strategies", set(STRATEGY_POLICY))
        enabled_choices = [item for item in choices if str(item["strategy"]) in enabled]
        if not enabled_choices:
            return None
        # Let every matching strategy vote, while retaining the strongest
        # strategy as the execution/risk attribution for the eventual order.
        # This keeps the ledger explainable and avoids silently switching to a
        # user-selected subset in automatic mode.
        enabled_choices.sort(key=lambda item: float(item["score"]), reverse=True)
        winner = dict(enabled_choices[0])
        combined_score = sum(float(item["score"]) for item in enabled_choices) / len(enabled_choices)
        voters = ", ".join(str(item["strategy"]) for item in enabled_choices)
        winner["score"] = round(combined_score, 6)
        winner["strategy_votes"] = [
            {"strategy": str(item["strategy"]), "score": round(float(item["score"]), 4), "reason": str(item["reason"])}
            for item in enabled_choices
        ]
        winner["reason"] = f"自动组合共识（{len(enabled_choices)} 个策略）：{voters}；" + str(winner["reason"])
        return winner


def configured_universe(raw: str) -> list[str]:
    return [symbol.strip().upper() for symbol in raw.split(",") if symbol.strip()]
