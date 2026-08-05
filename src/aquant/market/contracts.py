from __future__ import annotations

import time
from collections.abc import Iterable, Mapping


BAR_FIELDS = ("date", "open", "high", "low", "close", "volume")


def unavailable_payload(source: str, message: str, *, frequency: str | None = None) -> dict[str, object]:
    return {
        "status": "unavailable",
        "isReal": False,
        "dataSource": source,
        "updatedAt": int(time.time()),
        "frequency": frequency,
        "message": message,
        "bars": [],
    }


def normalize_bar_payload(
    symbol: str,
    frequency: str,
    source: str,
    bars: Iterable[Mapping[str, object]],
) -> dict[str, object]:
    normalized: list[dict[str, object]] = []
    for raw in bars:
        missing = [field for field in BAR_FIELDS if field not in raw or raw[field] is None]
        if missing:
            raise ValueError(f"Invalid real market data: missing {','.join(missing)}")
        normalized.append(
            {
                "date": str(raw["date"]),
                "open": float(raw["open"]),
                "high": float(raw["high"]),
                "low": float(raw["low"]),
                "close": float(raw["close"]),
                "volume": float(raw["volume"]),
                "amount": float(raw.get("amount") or 0),
            }
        )
    if not normalized:
        raise ValueError(f"No real market data for {symbol} ({frequency})")
    return {
        "status": "ok",
        "isReal": True,
        "dataSource": source,
        "updatedAt": int(time.time()),
        "frequency": frequency,
        "symbol": symbol,
        "bars": normalized,
    }
