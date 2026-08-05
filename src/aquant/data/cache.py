from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd


def cached_bars_cover_range(
    cached: pd.DataFrame | None,
    start: str,
    end: str,
    *,
    today: date | None = None,
    max_staleness_days: int = 7,
) -> bool:
    if cached is None or cached.empty or "trade_date" not in cached.columns:
        return False

    cached_dates = pd.to_datetime(cached["trade_date"])
    start_date = pd.Timestamp(start).date()
    end_date = pd.Timestamp(end).date()
    latest_allowed = end_date
    current_date = today or date.today()
    if end_date >= current_date - timedelta(days=max_staleness_days):
        latest_allowed = end_date - timedelta(days=max_staleness_days)

    return cached_dates.min().date() <= start_date and cached_dates.max().date() >= latest_allowed


class BarCache:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, provider: str, symbol: str, frequency: str) -> Path:
        safe_symbol = symbol.replace(".", "_")
        return self.root / provider / frequency / f"{safe_symbol}.csv"

    def save(self, provider: str, symbol: str, frequency: str, bars: pd.DataFrame) -> Path:
        path = self._path(provider, symbol, frequency)
        path.parent.mkdir(parents=True, exist_ok=True)
        bars.to_csv(path, index=False)
        return path

    def load(self, provider: str, symbol: str, frequency: str) -> pd.DataFrame | None:
        path = self._path(provider, symbol, frequency)
        if not path.exists():
            return None
        df = pd.read_csv(path)
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        return df
