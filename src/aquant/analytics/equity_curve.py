from __future__ import annotations

from collections.abc import Mapping


def build_equity_curve(
    holdings: list[Mapping[str, object]],
    price_history: Mapping[str, list[Mapping[str, object]]],
    cash: float = 0.0,
) -> list[dict[str, object]]:
    by_date: dict[str, float] = {}
    for holding in holdings:
        symbol = str(holding["symbol"])
        quantity = int(holding["quantity"])
        for row in price_history.get(symbol, []):
            date = str(row["date"])
            by_date[date] = by_date.get(date, 0.0) + quantity * float(row["close"])
    return [
        {
            "date": date,
            "market_value": round(value, 2),
            "total_asset": round(value + cash, 2),
            "isReal": True,
        }
        for date, value in sorted(by_date.items())
    ]
