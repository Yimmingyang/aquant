from __future__ import annotations

"""Point-in-time, bounded A-share paper-trading universe construction."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo


UNIVERSE_RULE_VERSION = "cn_liquid_shsz_v2_industry_cap"
DEFAULT_HISTORY_LIMIT = 50
MAX_HISTORY_LIMIT = 100
DEFAULT_MIN_TURNOVER = 50_000_000.0
DEFAULT_MAX_INDUSTRY_POSITIONS = 2


@dataclass(frozen=True)
class UniverseSnapshot:
    as_of: str
    snapshot_as_of: str | None
    snapshot_ready_at: str | None
    snapshot_timestamp: int | None
    rule_version: str
    metadata_source: str
    base_count: int
    eligible_count: int
    history_limit: int
    request_budget: int
    rows: list[dict[str, object]]

    def payload(self) -> dict[str, object]:
        return asdict(self)


def clamp_history_limit(value: int) -> int:
    return max(1, min(int(value), MAX_HISTORY_LIMIT))


def snapshot_shanghai_date(timestamp_ms: int | float | None) -> date | None:
    ready_at = snapshot_shanghai_datetime(timestamp_ms)
    return None if ready_at is None else ready_at.date()


def snapshot_shanghai_datetime(timestamp_ms: int | float | None) -> datetime | None:
    if timestamp_ms is None:
        return None
    try:
        value = float(timestamp_ms)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return datetime.fromtimestamp(value / 1000, ZoneInfo("Asia/Shanghai"))


def snapshot_is_fresh(
    timestamp_ms: int | float | None,
    now: datetime,
    *,
    max_age_hours: float = 36.0,
    future_tolerance_minutes: float = 5.0,
) -> bool:
    ready_at = snapshot_shanghai_datetime(timestamp_ms)
    if ready_at is None:
        return False
    current = now.astimezone(ZoneInfo("Asia/Shanghai")) if now.tzinfo else now.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return current - timedelta(hours=max_age_hours) <= ready_at <= current + timedelta(minutes=future_tolerance_minutes)


def load_static_metadata(path: str | Path) -> list[dict[str, object]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("stock universe metadata must be a list")
    return [item for item in raw if isinstance(item, dict)]


def build_liquid_universe(
    *,
    as_of: date,
    snapshot_rows: Iterable[dict[str, object]],
    snapshot_timestamp: int | None,
    metadata_rows: Iterable[dict[str, object]],
    metadata_source: str,
    forced_symbols: Iterable[str] = (),
    min_turnover: float = DEFAULT_MIN_TURNOVER,
    history_limit: int = DEFAULT_HISTORY_LIMIT,
    max_industry_positions: int = DEFAULT_MAX_INDUSTRY_POSITIONS,
) -> UniverseSnapshot:
    """Join current metadata to a current market snapshot and bound deep reads.

    `forced_symbols` are retained for position/order risk handling even when
    they fail entry eligibility. They do not consume a new-entry rank.
    """

    safe_limit = clamp_history_limit(history_limit)
    forced = {str(symbol).strip().upper() for symbol in forced_symbols if str(symbol).strip()}
    if len(forced) > MAX_HISTORY_LIMIT:
        raise ValueError(f"forced risk symbols exceed hard request budget {MAX_HISTORY_LIMIT}")
    metadata: dict[str, dict[str, object]] = {}
    for item in metadata_rows:
        symbol = str(item.get("thscode") or item.get("symbol") or "").strip().upper()
        name = str(item.get("name") or "").strip()
        if symbol:
            metadata[symbol] = {
                "name": name,
                "exchange": str(item.get("exchange") or symbol.rpartition(".")[2]).upper(),
                "industry": str(item.get("industry") or "").strip(),
            }

    raw_snapshot: dict[str, dict[str, object]] = {}
    for item in snapshot_rows:
        symbol = str(item.get("thscode") or item.get("symbol") or "").strip().upper()
        if symbol:
            raw_snapshot[symbol] = dict(item)

    eligible: list[dict[str, object]] = []
    rejected: dict[str, dict[str, object]] = {}
    for symbol, item in raw_snapshot.items():
        meta = metadata.get(symbol, {})
        name = str(meta.get("name") or item.get("name") or symbol).strip()
        exchange = str(meta.get("exchange") or symbol.rpartition(".")[2]).upper()
        turnover = _number(item.get("turnover") if item.get("turnover") is not None else item.get("amount"))
        volume = _number(item.get("volume"))
        reasons: list[str] = []
        if symbol not in metadata or not str(meta.get("name") or "").strip():
            reasons.append("excluded_metadata_unknown")
        if exchange not in {"SH", "SZ"} or not symbol.endswith((".SH", ".SZ")):
            reasons.append("excluded_market")
        if not name or _is_st_or_exit_name(name):
            reasons.append("excluded_st_or_exit_risk")
        if volume <= 0 or turnover <= 0:
            reasons.append("excluded_no_trade")
        if turnover < float(min_turnover):
            reasons.append("excluded_low_turnover")
        row = _snapshot_row(symbol, name, exchange, item, turnover, volume)
        row["industry"] = str(meta.get("industry") or item.get("industry") or "").strip()
        if reasons:
            row.update({"selected": False, "reason": ",".join(reasons), "eligible": False})
            rejected[symbol] = row
        else:
            row.update({"reason": "top_turnover", "eligible": True})
            eligible.append(row)

    from .cn_policy import enabled as policy_enabled, diversified_rows, sleeve
    stable_policy = policy_enabled()
    if stable_policy:
        for row in eligible:
            if sleeve(row.get("industry")) is None:
                row.update(eligible=False, reason="outside_technology_defense_policy")
        preferred = diversified_rows([r for r in eligible if r["eligible"]], safe_limit, as_of)
        preferred_ids = {r["symbol"] for r in preferred}
        eligible = preferred + [r for r in eligible if r["symbol"] not in preferred_ids]
    else:
        eligible.sort(key=lambda row: (-float(row["turnover"]), str(row["symbol"])))
    # Forced risk symbols are non-negotiable. Reserve enough of the hard
    # request budget for them before admitting fresh entry candidates.
    entry_limit = min(safe_limit, max(0, MAX_HISTORY_LIMIT - len(forced)))
    max_industry = max(1, int(max_industry_positions))
    industry_counts: dict[str, int] = {}
    for symbol in forced:
        industry = str(metadata.get(symbol, {}).get("industry") or "").strip()
        if industry:
            industry_counts[industry] = industry_counts.get(industry, 0) + 1
    selected: list[dict[str, object]] = []
    for row in eligible:
        if stable_policy and row["symbol"] not in preferred_ids:
            continue
        if len(selected) >= entry_limit:
            break
        symbol = str(row["symbol"])
        if symbol in forced:
            continue
        industry = str(row.get("industry") or "").strip()
        if industry and industry_counts.get(industry, 0) >= max_industry:
            row["selected"] = False
            row["reason"] = "industry_concentration_cap"
            continue
        selected.append(row)
        if industry:
            industry_counts[industry] = industry_counts.get(industry, 0) + 1
    rows: list[dict[str, object]] = []
    selected_symbols = {str(row["symbol"]) for row in selected}
    for rank, row in enumerate(eligible, start=1):
        copy = dict(row)
        copy.update({"rank": rank, "selected": str(row["symbol"]) in selected_symbols})
        rows.append(copy)

    known_symbols = {str(row["symbol"]) for row in rows}
    for symbol in sorted(forced):
        if symbol in known_symbols:
            for row in rows:
                if row["symbol"] == symbol:
                    prior_reason = str(row.get("reason") or "")
                    row["selected"] = True
                    row["reason"] = f"forced_risk_symbol,{prior_reason}" if prior_reason else "forced_risk_symbol"
                    break
            continue
        item = raw_snapshot.get(symbol)
        meta = metadata.get(symbol, {})
        if item is None:
            row = _snapshot_row(symbol, str(meta.get("name") or symbol), str(meta.get("exchange") or symbol.rpartition(".")[2]), {}, 0.0, 0.0)
            row.update({"industry": str(meta.get("industry") or "").strip(), "rank": None, "selected": True, "eligible": False, "reason": "forced_risk_symbol_snapshot_missing"})
        else:
            row = rejected.get(symbol) or _snapshot_row(symbol, str(meta.get("name") or symbol), str(meta.get("exchange") or symbol.rpartition(".")[2]), item, _number(item.get("turnover")), _number(item.get("volume")))
            prior_reason = str(row.get("reason") or "")
            row.update({"rank": None, "selected": True, "eligible": False, "reason": f"forced_risk_symbol,{prior_reason}" if prior_reason else "forced_risk_symbol"})
        rows.append(row)

    selected_count = sum(bool(row.get("selected")) for row in rows)
    snapshot_ready_at = snapshot_shanghai_datetime(snapshot_timestamp)
    return UniverseSnapshot(
        as_of=as_of.isoformat(),
        # The provider timestamp is a dataset ready time, not a quote trading
        # date. Never present it as market-data `as_of`; the target date is
        # proven separately by every selected symbol's latest historical bar.
        snapshot_as_of=None,
        snapshot_ready_at=snapshot_ready_at.isoformat(timespec="seconds") if snapshot_ready_at else None,
        snapshot_timestamp=int(snapshot_timestamp) if snapshot_timestamp is not None else None,
        rule_version="tech_core_v1_snapshot_shortlist" if stable_policy else UNIVERSE_RULE_VERSION,
        metadata_source=metadata_source,
        base_count=len(raw_snapshot),
        eligible_count=len(eligible),
        history_limit=safe_limit,
        request_budget=selected_count,
        rows=rows,
    )


def _snapshot_row(
    symbol: str,
    name: str,
    exchange: str,
    item: dict[str, object],
    turnover: float,
    volume: float,
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "name": name,
        "exchange": exchange,
        "industry": str(item.get("industry") or "").strip(),
        "turnover": turnover,
        "volume": volume,
        "last_price": _number(item.get("last_price")),
        "previous_close": _number(item.get("prev_price") if item.get("prev_price") is not None else item.get("previous_close")),
        "open": _number(item.get("open_price")),
        "high": _number(item.get("high_price")),
        "low": _number(item.get("low_price")),
    }


def _is_st_or_exit_name(name: str) -> bool:
    normalized = name.upper().replace(" ", "")
    return "ST" in normalized or "退" in normalized


def _number(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0
