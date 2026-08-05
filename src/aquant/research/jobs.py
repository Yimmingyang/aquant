from __future__ import annotations

from datetime import date, timedelta
from typing import Callable

import pandas as pd

from aquant.research.outcomes import calculate_forward_outcomes
from aquant.research.signal_store import ResearchStore


BarsFetcher = Callable[[str, str, str], pd.DataFrame]


def backfill_signal_outcomes(
    store: ResearchStore,
    fetch_bars: BarsFetcher,
    *,
    today: date | None = None,
) -> int:
    current_day = today or date.today()
    updated = 0
    for signal in store.list_signal_snapshots(limit=200):
        if len(signal.get("outcomes") or []) >= 5:
            continue
        signal_date = date.fromisoformat(str(signal["signal_date"]))
        if signal_date >= current_day:
            continue
        end = current_day.isoformat()
        start = (signal_date - timedelta(days=2)).isoformat()
        bars = fetch_bars(str(signal["symbol"]), start, end)
        outcomes = calculate_forward_outcomes(bars, signal_date)
        for horizon, outcome in outcomes.items():
            store.upsert_outcome(
                int(signal["id"]),
                horizon,
                float(outcome["future_return"]),
                float(outcome["max_adverse_excursion"]),
            )
        if outcomes:
            updated += 1
    return updated
