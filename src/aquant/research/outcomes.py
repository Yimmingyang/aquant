from __future__ import annotations

from datetime import date
from typing import Iterable

import pandas as pd


def calculate_forward_outcomes(
    bars: pd.DataFrame,
    signal_date: str | date,
    *,
    horizons: Iterable[int] = (1, 3, 5, 10, 20),
) -> dict[int, dict[str, float | int | str]]:
    frame = bars.copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.date
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    frame["low"] = pd.to_numeric(frame["low"], errors="coerce")
    frame = frame.dropna(subset=["trade_date", "close", "low"]).sort_values("trade_date").drop_duplicates("trade_date")
    target_date = pd.Timestamp(signal_date).date()
    prior = frame[frame["trade_date"] <= target_date]
    future = frame[frame["trade_date"] > target_date].reset_index(drop=True)
    if prior.empty:
        return {}
    base_close = float(prior.iloc[-1]["close"])
    if base_close <= 0:
        return {}
    result: dict[int, dict[str, float | int | str]] = {}
    for horizon in sorted(set(int(value) for value in horizons if int(value) > 0)):
        if len(future) < horizon:
            continue
        window = future.iloc[:horizon]
        end_close = float(window.iloc[-1]["close"])
        result[horizon] = {
            "horizon_days": horizon,
            "future_return": round(end_close / base_close - 1.0, 8),
            "max_adverse_excursion": round(float((window["low"] / base_close - 1.0).min()), 8),
            "outcome_date": str(window.iloc[-1]["trade_date"]),
        }
    return result
