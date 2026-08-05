from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SignalOutcome:
    id: int
    signal_id: int
    horizon_days: int
    future_return: float | None
    max_adverse_excursion: float | None


class ResearchStore:
    def __init__(self, path: str | Path = "data/aquant.db"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _ensure_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                create table if not exists signal_snapshots (
                    id integer primary key autoincrement,
                    account_id integer,
                    symbol text not null,
                    signal_date text not null,
                    action_code text not null,
                    opportunity_score real,
                    short_score real,
                    trend_score real,
                    risk_score real,
                    confidence_score real,
                    features_json text not null,
                    passed_conditions_json text not null,
                    failed_conditions_json text not null,
                    risk_tags_json text not null,
                    quote_json text not null,
                    data_source text not null,
                    data_as_of text not null,
                    strategy_version text not null,
                    parameter_version text not null,
                    created_at text not null default current_timestamp,
                    unique(account_id, symbol, signal_date, strategy_version)
                );
                create table if not exists signal_outcomes (
                    id integer primary key autoincrement,
                    signal_id integer not null,
                    horizon_days integer not null,
                    future_return real,
                    max_adverse_excursion real,
                    updated_at text not null default current_timestamp,
                    unique(signal_id, horizon_days),
                    foreign key(signal_id) references signal_snapshots(id)
                );
                """
            )

    def save_signal_snapshot(self, payload: dict[str, Any]) -> int:
        confidence = payload.get("confidence_score")
        with self._connect() as db:
            db.execute(
                """
                insert or ignore into signal_snapshots (
                    account_id, symbol, signal_date, action_code,
                    opportunity_score, short_score, trend_score, risk_score,
                    confidence_score, features_json, passed_conditions_json,
                    failed_conditions_json, risk_tags_json, quote_json,
                    data_source, data_as_of, strategy_version, parameter_version
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.get("account_id"),
                    str(payload["symbol"]),
                    str(payload["signal_date"]),
                    str(payload["action_code"]),
                    payload.get("opportunity_score"),
                    payload.get("short_score"),
                    payload.get("trend_score"),
                    payload.get("risk_score"),
                    confidence,
                    json.dumps(payload.get("features", {}), ensure_ascii=False, sort_keys=True),
                    json.dumps(payload.get("passed_conditions", []), ensure_ascii=False),
                    json.dumps(payload.get("failed_conditions", []), ensure_ascii=False),
                    json.dumps(payload.get("risk_tags", []), ensure_ascii=False),
                    json.dumps(payload.get("quote", {}), ensure_ascii=False, sort_keys=True),
                    str(payload["data_source"]),
                    str(payload["data_as_of"]),
                    str(payload["strategy_version"]),
                    str(payload["parameter_version"]),
                ),
            )
            row = db.execute(
                "select id from signal_snapshots where account_id is ? and symbol = ? and signal_date = ? and strategy_version = ?",
                (payload.get("account_id"), str(payload["symbol"]), str(payload["signal_date"]), str(payload["strategy_version"])),
            ).fetchone()
        if row is None:
            raise RuntimeError("signal snapshot was not persisted")
        return int(row["id"])

    def upsert_outcome(
        self,
        signal_id: int,
        horizon_days: int,
        future_return: float | None,
        max_adverse_excursion: float | None,
    ) -> SignalOutcome:
        with self._connect() as db:
            db.execute(
                """
                insert into signal_outcomes (signal_id, horizon_days, future_return, max_adverse_excursion)
                values (?, ?, ?, ?)
                on conflict(signal_id, horizon_days) do update set
                    future_return = excluded.future_return,
                    max_adverse_excursion = excluded.max_adverse_excursion,
                    updated_at = current_timestamp
                """,
                (signal_id, horizon_days, future_return, max_adverse_excursion),
            )
            row = db.execute("select * from signal_outcomes where signal_id = ? and horizon_days = ?", (signal_id, horizon_days)).fetchone()
        if row is None:
            raise RuntimeError("signal outcome was not persisted")
        return self._outcome(row)

    def get_outcomes(self, signal_id: int) -> list[SignalOutcome]:
        with self._connect() as db:
            rows = db.execute("select * from signal_outcomes where signal_id = ? order by horizon_days", (signal_id,)).fetchall()
        return [self._outcome(row) for row in rows]

    def list_signal_snapshots(self, limit: int = 50, symbol: str | None = None) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 200))
        with self._connect() as db:
            if symbol:
                rows = db.execute(
                    "select * from signal_snapshots where symbol = ? order by signal_date desc, id desc limit ?",
                    (symbol.upper(), safe_limit),
                ).fetchall()
            else:
                rows = db.execute(
                    "select * from signal_snapshots order by signal_date desc, id desc limit ?",
                    (safe_limit,),
                ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = {
                "id": int(row["id"]),
                "account_id": row["account_id"],
                "symbol": row["symbol"],
                "signal_date": row["signal_date"],
                "action_code": row["action_code"],
                "opportunity_score": row["opportunity_score"],
                "short_score": row["short_score"],
                "trend_score": row["trend_score"],
                "risk_score": row["risk_score"],
                "confidence_score": row["confidence_score"],
                "features": json.loads(row["features_json"]),
                "passed_conditions": json.loads(row["passed_conditions_json"]),
                "failed_conditions": json.loads(row["failed_conditions_json"]),
                "risk_tags": json.loads(row["risk_tags_json"]),
                "quote": json.loads(row["quote_json"]),
                "data_source": row["data_source"],
                "data_as_of": row["data_as_of"],
                "strategy_version": row["strategy_version"],
                "parameter_version": row["parameter_version"],
                "created_at": row["created_at"],
                "outcomes": [
                    {
                        "horizon_days": outcome.horizon_days,
                        "future_return": outcome.future_return,
                        "max_adverse_excursion": outcome.max_adverse_excursion,
                    }
                    for outcome in self.get_outcomes(int(row["id"]))
                ],
            }
            result.append(item)
        return result

    @staticmethod
    def _outcome(row: sqlite3.Row) -> SignalOutcome:
        return SignalOutcome(int(row["id"]), int(row["signal_id"]), int(row["horizon_days"]), row["future_return"], row["max_adverse_excursion"])
