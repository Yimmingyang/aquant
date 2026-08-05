from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class DataQuality:
    status: str
    score: float
    is_fallback_source: bool
    is_stale: bool
    issues: list[str]


def validate_signal_input(
    bars: pd.DataFrame | list[dict[str, Any]],
    data_source: str | None,
    data_as_of: str | None,
    *,
    minimum_history: int = 60,
) -> DataQuality:
    frame = bars.copy() if isinstance(bars, pd.DataFrame) else pd.DataFrame(bars)
    issues: list[str] = []
    source = (data_source or "").strip()
    if not source:
        issues.append("missing_data_source")
    is_fallback_source = not source or source.lower() in {"fallback", "fallback sample", "fixture", "unknown"}
    if is_fallback_source and "fallback_source" not in issues:
        issues.append("fallback_source")
    if not data_as_of:
        issues.append("missing_data_as_of")

    required = {"trade_date", "open", "high", "low", "close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        issues.append("missing_columns:" + ",".join(missing))
    else:
        numeric = frame[["open", "high", "low", "close", "volume"]].apply(pd.to_numeric, errors="coerce")
        invalid_ohlc = (
            numeric[["open", "high", "low", "close"]].isna().any(axis=1)
            | (numeric["high"] < numeric[["open", "low", "close"]].max(axis=1))
            | (numeric["low"] > numeric[["open", "high", "close"]].min(axis=1))
            | (numeric["volume"] < 0)
        ).any()
        if invalid_ohlc:
            issues.append("invalid_ohlc")
        dates = pd.to_datetime(frame["trade_date"], errors="coerce")
        if dates.isna().any() or dates.duplicated().any():
            issues.append("invalid_trade_dates")
        if len(frame) < minimum_history:
            issues.append("insufficient_history")

    is_stale = False
    if data_as_of:
        try:
            as_of = pd.Timestamp(data_as_of).date()
            is_stale = (date.today() - as_of).days > 7
        except (TypeError, ValueError):
            issues.append("invalid_data_as_of")
    if is_stale:
        issues.append("stale_data")

    hard_issues = {"missing_data_source", "missing_data_as_of", "invalid_ohlc", "invalid_trade_dates", "insufficient_history"}
    status = "insufficient" if any(issue.split(":", 1)[0] in hard_issues for issue in issues) else "warning" if issues else "ok"
    score = max(0.0, 100.0 - len(issues) * 15.0)
    if is_fallback_source:
        score = min(score, 35.0)
    if is_stale:
        score = min(score, 60.0)
    return DataQuality(status, round(score, 2), is_fallback_source, is_stale, issues)
