from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import pandas as pd

from aquant.live_api import _bars_frame_from_payload, bars_payload
from aquant.data.providers import ThsFinancialApiProvider, TushareProvider, infer_a_share_price_limits
from aquant.paper_trading import PaperTradingService, PaperTradingStore, configured_universe
from aquant.research.jobs import backfill_signal_outcomes
from aquant.research.signal_store import ResearchStore
from aquant.research.training import train_candidate_model
from aquant.universe import (
    DEFAULT_HISTORY_LIMIT,
    DEFAULT_MIN_TURNOVER,
    build_liquid_universe,
    load_static_metadata,
    snapshot_is_fresh,
    snapshot_shanghai_date,
)


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _bars_payload_for_worker(symbol: str, start: str, end: str) -> dict[str, object]:
    """Read bars locally, or through the production API when configured."""
    api_url = os.getenv("AQUANT_BARS_API_URL", "").strip()
    if not api_url:
        provider_name = os.getenv("AQUANT_DATA_PROVIDER", "ths_api").strip().lower() or "ths_api"
        return bars_payload(symbol, start, end, provider_name, market="cn")

    endpoint = api_url.rstrip("/")
    if not endpoint.endswith("/api/bars"):
        endpoint = f"{endpoint}/api/bars"
    query = urlencode({"symbol": symbol, "start": start, "end": end, "market": "cn"})
    timeout = max(1.0, float(os.getenv("AQUANT_BARS_API_TIMEOUT", "20")))
    with urlopen(f"{endpoint}?{query}", timeout=timeout) as response:  # noqa: S310 - URL is operator-configured
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("AQuant bars API returned a non-object payload")
    return payload


def _fetch(symbol: str, start: str, end: str):
    return _bars_frame_from_payload(_bars_payload_for_worker(symbol, start, end))


def _enabled(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes"}


def _static_metadata_path() -> Path:
    configured = os.getenv("AQUANT_STOCK_UNIVERSE_PATH", "data/stock_universe_ths.json")
    path = Path(configured)
    if path.exists():
        return path
    package_root = Path(__file__).resolve().parents[3]
    return package_root / configured


def _latest_target_trade_date(
    provider: ThsFinancialApiProvider,
    current: datetime,
    *,
    run_after: tuple[int, int],
) -> date | None:
    include_today = (current.hour, current.minute) >= run_after
    days = [item for item in provider.trading_days() if item < current.date() or (include_today and item == current.date())]
    if not days:
        return None
    return days[-1]


def _dynamic_universe(
    provider: ThsFinancialApiProvider,
    *,
    target_date,
    current: datetime,
    forced_symbols: set[str],
):
    snapshot = provider.all_market_snapshot(page_size=1000, max_pages=10)
    if not snapshot.get("complete", True):
        raise RuntimeError(f"market_snapshot_incomplete={len(snapshot.get('item', []))}/{snapshot.get('total')}")
    if not snapshot_is_fresh(
        snapshot.get("timestamp"),
        current,
        max_age_hours=float(os.getenv("AQUANT_PAPER_SNAPSHOT_MAX_AGE_HOURS", "36")),
    ):
        raise RuntimeError("market_snapshot_not_fresh")

    metadata_source = "ths_meta_current"
    try:
        metadata = provider.all_tickers(page_size=1000, max_pages=10)
        if not metadata:
            raise RuntimeError("empty metadata")
    except Exception:
        metadata = load_static_metadata(_static_metadata_path())
        metadata_source = "static_fallback"

    # Industry is a portfolio-risk dimension, not an entry signal.  Enrich
    # the point-in-time symbol directory once per run when Tushare exposes the
    # stock_basic endpoint.  Missing labels remain unknown and do not get a
    # fabricated sector assignment.
    tushare_token = os.getenv("TUSHARE_TOKEN", "").strip()
    if tushare_token:
        try:
            industries = TushareProvider(token=tushare_token).industry_map()
            for item in metadata:
                symbol = str(item.get("thscode") or item.get("symbol") or "").strip().upper()
                if symbol and industries.get(symbol):
                    item["industry"] = industries[symbol]
            if industries and metadata_source == "ths_meta_current":
                metadata_source = "ths_meta_current+tushare_industry"
        except Exception:
            pass

    return build_liquid_universe(
        as_of=target_date,
        snapshot_rows=snapshot.get("item", []),
        snapshot_timestamp=snapshot.get("timestamp"),
        metadata_rows=metadata,
        metadata_source=metadata_source,
        forced_symbols=forced_symbols,
        min_turnover=float(os.getenv("AQUANT_PAPER_MIN_TURNOVER", str(DEFAULT_MIN_TURNOVER))),
        history_limit=int(os.getenv("AQUANT_PAPER_HISTORY_LIMIT", str(DEFAULT_HISTORY_LIMIT))),
        max_industry_positions=int(os.getenv("AQUANT_PAPER_MAX_INDUSTRY_POSITIONS", "2")),
    )


def _dynamic_fetcher(universe_rows: list[dict[str, object]]):
    snapshot_by_symbol = {str(item["symbol"]): item for item in universe_rows if item.get("symbol")}

    def fetch(symbol: str, start: str, end: str):
        frame = _fetch(symbol, start, end)
        if frame.empty:
            return frame
        item = snapshot_by_symbol.get(symbol, {})
        frame.attrs["industry"] = str(item.get("industry") or "")
        trade_day = datetime.fromisoformat(end).date()
        # API round-trips commonly deserialize dates as ISO strings.  Calling
        # ``.date()`` only handles Timestamp values and silently prevented
        # constraint enrichment for string-valued frames, leaving every order
        # permanently planned.  Normalize both forms before comparing.
        normalized_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.date
        mask = normalized_dates == trade_day
        if not mask.any():
            return frame
        index = frame.index[mask][-1]
        volume = float(item.get("volume") or 0)
        name = str(item.get("name") or "").upper().replace(" ", "")
        exchange = str(item.get("exchange") or "").upper()
        status_known = bool(name) and exchange in {"SH", "SZ"} and "退" not in name and volume > 0
        history_known = len(frame) >= int(os.getenv("AQUANT_PAPER_MIN_HISTORY_BARS", "120"))
        is_st = ("ST" in name) if status_known else None
        frame.loc[index, "is_suspended"] = not status_known
        frame.loc[index, "suspension_source"] = "snapshot_volume_and_universe_status"
        limits = infer_a_share_price_limits(
            symbol,
            item.get("previous_close"),
            is_st=is_st,
            is_new_listing=False if history_known else None,
            reference_price_source="snapshot_prev_price",
        )
        for key, value in limits.items():
            frame.loc[index, key] = value
        return frame

    return fetch


def _opening_fetcher(universe_rows: list[dict[str, object]], trade_date: date):
    """Add a current-session opening bar from the real market snapshot.

    The daily history endpoint often does not publish today's bar until after
    the close.  Pending paper orders still need an opening execution pass, so
    use the snapshot's reported open only for the current trade date and keep
    the historical frame untouched otherwise.
    """
    base_fetch = _dynamic_fetcher(universe_rows)
    snapshot_by_symbol = {str(item.get("symbol")): item for item in universe_rows if item.get("symbol")}

    def fetch(symbol: str, start: str, end: str):
        frame = base_fetch(symbol, start, end)
        if frame.empty:
            return frame
        normalized_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.date
        if (normalized_dates == trade_date).any():
            return frame
        item = snapshot_by_symbol.get(symbol, {})
        opening = float(item.get("open") or 0)
        if opening <= 0:
            return frame
        last = frame.iloc[-1].to_dict()
        last["trade_date"] = pd.Timestamp(trade_date)
        last["open"] = opening
        last["high"] = max(opening, float(item.get("high") or opening))
        last["low"] = min(opening, float(item.get("low") or opening))
        last["close"] = float(item.get("last_price") or opening)
        last["volume"] = float(item.get("volume") or 0)
        last["amount"] = float(item.get("turnover") or 0)
        name = str(item.get("name") or "").upper().replace(" ", "")
        exchange = str(item.get("exchange") or "").upper()
        status_known = bool(name) and exchange in {"SH", "SZ"} and "退" not in name and float(item.get("volume") or 0) > 0
        last["is_suspended"] = not status_known
        last["suspension_source"] = "opening_snapshot_volume_and_universe_status"
        limits = infer_a_share_price_limits(
            symbol,
            item.get("previous_close"),
            is_st=("ST" in name) if status_known else None,
            is_new_listing=False if len(frame) >= int(os.getenv("AQUANT_PAPER_MIN_HISTORY_BARS", "120")) else None,
            reference_price_source="snapshot_prev_price",
        )
        last.update(limits)
        return pd.concat([frame, pd.DataFrame([last])], ignore_index=True)

    return fetch


from aquant.paper_schedule import serialized_paper_run

@serialized_paper_run
def run_paper_trading_if_due(now: datetime | None = None, *, account_name_override: str | None = None) -> dict[str, object] | None:
    """Run at most once after the Shanghai close and never use a live broker."""
    if os.getenv("AQUANT_PAPER_ENABLED", "false").strip().lower() not in {"1", "true", "yes"}:
        return None
    current = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    hour, minute = (int(value) for value in os.getenv("AQUANT_PAPER_RUN_AFTER", "15:10").split(":", maxsplit=1))
    dynamic_enabled = _enabled("AQUANT_PAPER_DYNAMIC_UNIVERSE", "false")
    if (current.hour, current.minute) < (hour, minute) and not dynamic_enabled:
        return {"status": "waiting_for_market_close", "mode": "paper_only"}
    account_name = account_name_override or os.getenv("AQUANT_PAPER_ACCOUNT", "system-paper-v1").strip() or "system-paper-v1"
    target_enabled = account_name == "system-paper-target-scenario-2026q3" and _enabled("AQUANT_PAPER_TARGET_ENABLED")
    start_date = date.fromisoformat(os.environ["AQUANT_PAPER_TARGET_START_DATE"]) if target_enabled else None
    if start_date and current.date() < start_date:
        return {"status": "waiting_for_activation_date", "mode": "paper_only"}
    paper_store = PaperTradingStore()
    service = PaperTradingService(
        paper_store,
        account_name=account_name,
        stop_loss_pct=float(os.getenv("AQUANT_PAPER_STOP_LOSS_PCT", "0.08")),
        take_profit_pct=float(os.getenv("AQUANT_PAPER_TAKE_PROFIT_PCT", "0.18")),
    )
    account = paper_store.ensure_account(account_name, service.config.initial_cash)
    if dynamic_enabled:
        from aquant.cn_policy import enabled as policy_enabled
        from aquant.cn_lab.shared import CachedTHS
        provider_class = CachedTHS if policy_enabled() else ThsFinancialApiProvider
        provider = provider_class(timeout=max(1, int(float(os.getenv("AQUANT_BARS_API_TIMEOUT", "20")))))
        if policy_enabled() and (current.hour,current.minute)<(hour,minute):
            return {"status":"waiting_for_market_close", "mode":"paper_only", "analysis_phase":"post_close_completed_daily"}
        target_date = _latest_target_trade_date(provider, current, run_after=(hour, minute))
        if target_date is None:
            return {"status": "trading_calendar_unavailable", "mode": "paper_only"}
        if target_enabled:
            if target_date < start_date:
                return {"status": "waiting_for_activation_close", "trade_date": current.date().isoformat(), "start_date": start_date.isoformat(), "mode": "paper_only"}
        opening_result: dict[str, object] | None = None
        opening_after = tuple(int(value) for value in os.getenv("AQUANT_PAPER_OPEN_AFTER", "09:30").split(":", maxsplit=1))
        if current.date() in set(provider.trading_days()) and (current.hour, current.minute) >= opening_after:
            pending = paper_store.planned_orders(account.id)
            if pending:
                forced = set(paper_store.positions(account.id)) | {str(item["symbol"]) for item in pending}
                try:
                    opening_universe = _dynamic_universe(provider, target_date=target_date, current=current, forced_symbols=forced)
                    opening_rows = [item for item in opening_universe.rows if item.get("selected")]
                    opening_symbols = [str(item["symbol"]) for item in opening_rows]
                    opening_result = service.execute_pending_open(
                        current.date(),
                        opening_symbols,
                        _opening_fetcher(opening_rows, current.date()),
                    )
                    if opening_result.get("filled") or opening_result.get("rejected"):
                        paper_store.append_run_message(
                            account.id,
                            target_date,
                            "opening_execution_date="
                            f"{current.date().isoformat()}; opening_filled={opening_result.get('filled', 0)}; "
                            f"opening_rejected={opening_result.get('rejected', 0)}",
                        )
                    logging.info("paper opening execution: %s", opening_result)
                except Exception as exc:
                    opening_result = {"status": "opening_execution_failed", "message": f"{type(exc).__name__}: {str(exc)[:160]}"}
                    logging.exception("paper opening execution failed")
        if paper_store.run_status(account.id, target_date) == "completed":
            if policy_enabled() and str(target_date)==os.getenv("AQUANT_CN_POLICY_ACTIVATED_DATE", "") and target_date == current.date() and (current.hour,current.minute)>=(hour,minute):
                from aquant.cn_research import needs_refresh,refresh_completed_research
                if needs_refresh(paper_store,account.id,target_date):
                    forced = set(paper_store.positions(account.id)) | {str(item["symbol"]) for item in paper_store.planned_orders(account.id)}
                    universe = _dynamic_universe(provider,target_date=target_date,current=current,forced_symbols=forced)
                    if snapshot_shanghai_date(universe.snapshot_timestamp) != target_date:
                        return {"status":"policy_refresh_snapshot_date_mismatch"}
                    return refresh_completed_research(service,account,current,target_date,universe,_dynamic_fetcher([r for r in universe.rows if r.get("selected")]))
            return {"status": "already_completed", "trade_date": target_date.isoformat(), "mode": "paper_only", "opening_execution": opening_result}
        if target_enabled and target_date != current.date():
            return {"status": "waiting_for_current_close", "trade_date": current.date().isoformat(), "mode": "paper_only", "opening_execution": opening_result}
        claim = paper_store.claim_run(account.id, target_date)
        if claim != "claimed":
            return {"status": "already_completed" if claim == "completed" else "in_progress", "trade_date": target_date.isoformat(), "mode": "paper_only"}
        forced = set(paper_store.positions(account.id)) | {str(item["symbol"]) for item in paper_store.planned_orders(account.id)}
        try:
            universe = _dynamic_universe(provider, target_date=target_date, current=current, forced_symbols=forced)
        except Exception as exc:
            message = f"dynamic_universe_failed={type(exc).__name__}: {str(exc)[:160]}"
            paper_store.record_retryable_run(account.id, target_date, "failed", message)
            return {"status": "dynamic_universe_unavailable", "message": message, "trade_date": target_date.isoformat(), "mode": "paper_only"}
        payload = universe.payload()
        selected_rows = [item for item in universe.rows if item.get("selected")]
        symbols = [str(item["symbol"]) for item in selected_rows]
        entry_symbols = {str(item["symbol"]) for item in selected_rows if item.get("eligible")}
        allow_entries = universe.metadata_source != "static_fallback"
        entry_block_reason = "metadata_static_fallback" if not allow_entries else None
        if target_enabled and snapshot_shanghai_date(universe.snapshot_timestamp) != target_date:
            allow_entries = False
            entry_block_reason = "snapshot_date_mismatch"
        return service.run_daily(
            target_date,
            symbols,
            _dynamic_fetcher(selected_rows),
            entry_symbols=entry_symbols,
            allow_new_entries=allow_entries,
            entry_min_bars=int(os.getenv("AQUANT_PAPER_MIN_HISTORY_BARS", "120")),
            preclaimed=True,
            universe_payload=payload,
            new_entry_block_reason=entry_block_reason,
        )
    if paper_store.run_status(account.id, current.date()) == "completed":
        return {"status": "already_completed", "trade_date": current.date().isoformat(), "mode": "paper_only"}
    symbols = configured_universe(os.getenv("AQUANT_PAPER_UNIVERSE", ""))
    return service.run_daily(current.date(), symbols, _fetch)


def run() -> None:
    interval = max(300, int(os.getenv("AQUANT_LEARNING_INTERVAL", "900")))
    store = ResearchStore()
    while True:
        try:
            updated = backfill_signal_outcomes(store, _fetch)
            logging.info("outcome backfill completed: %s signals updated", updated)
            result = train_candidate_model(store, min_samples=int(os.getenv("AQUANT_MIN_TRAIN_SAMPLES", "200")))
            logging.info("candidate training status: %s, samples=%s", result["status"], result.get("sample_count", 0))
            paper_result = run_paper_trading_if_due()
            if paper_result is not None:
                logging.info("paper trading status: %s", paper_result.get("status"))
        except Exception:
            logging.exception("outcome backfill failed; retrying later")
        if _enabled("AQUANT_PAPER_TARGET_ENABLED") and os.getenv("AQUANT_PAPER_ACCOUNT") != "system-paper-target-scenario-2026q3":
            try:
                target_result = run_paper_trading_if_due(account_name_override="system-paper-target-scenario-2026q3")
                logging.info("target paper trading status: %s", (target_result or {}).get("status"))
            except Exception:
                logging.exception("target paper run failed; other account retained")
        time.sleep(interval)


if __name__ == "__main__":
    run()
