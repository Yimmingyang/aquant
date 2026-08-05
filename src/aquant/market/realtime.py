from __future__ import annotations

from aquant.market.contracts import unavailable_payload


SUPPORTED_INTRADAY_FREQUENCIES = {"1m", "5m", "15m", "30m", "60m"}


def intraday_unavailable(symbol: str, frequency: str, market: str) -> dict[str, object]:
    if frequency not in SUPPORTED_INTRADAY_FREQUENCIES:
        return unavailable_payload("THS Financial API" if market == "cn" else "Sina/Yahoo Finance", f"Unsupported frequency: {frequency}", frequency=frequency)
    source = "THS Financial API" if market == "cn" else "Sina/Yahoo Finance"
    return unavailable_payload(source, "The configured public data source does not provide minute or tick bars", frequency=frequency) | {"symbol": symbol}
