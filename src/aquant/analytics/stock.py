from __future__ import annotations

from typing import Any

import pandas as pd


def infer_exchange_name(symbol: str) -> str:
    value = symbol.upper()
    if value.endswith(".SH") or value.startswith(("5", "6", "9")):
        return "上交所"
    if value.endswith(".SZ") or value.startswith(("0", "2", "3")):
        return "深交所"
    return "未知交易所"


def stock_quote_summary(bars: pd.DataFrame, symbol: str) -> dict[str, Any]:
    if bars.empty:
        return {
            "symbol": symbol,
            "exchange": infer_exchange_name(symbol),
            "latest_date": None,
            "latest_close": 0.0,
            "change": 0.0,
            "change_pct": 0.0,
            "open": 0.0,
            "high": 0.0,
            "low": 0.0,
            "volume": 0.0,
            "amount": 0.0,
            "period_high": 0.0,
            "period_low": 0.0,
            "ma5": 0.0,
            "ma20": 0.0,
        }
    df = bars.sort_values("trade_date").reset_index(drop=True).copy()
    latest = df.iloc[-1]
    previous_close = float(df.iloc[-2]["close"]) if len(df) >= 2 else float(latest["close"])
    latest_close = float(latest["close"])
    change = latest_close - previous_close
    change_pct = change / previous_close if previous_close else 0.0
    return {
        "symbol": symbol,
        "exchange": infer_exchange_name(symbol),
        "latest_date": latest["trade_date"],
        "latest_close": latest_close,
        "change": change,
        "change_pct": change_pct,
        "open": float(latest["open"]),
        "high": float(latest["high"]),
        "low": float(latest["low"]),
        "volume": float(latest["volume"]),
        "amount": float(latest["amount"]),
        "period_high": float(df["high"].max()),
        "period_low": float(df["low"].min()),
        "ma5": float(df["close"].tail(5).mean()),
        "ma20": float(df["close"].tail(20).mean()),
    }
