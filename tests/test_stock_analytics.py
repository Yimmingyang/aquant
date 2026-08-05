from datetime import date, timedelta

import pandas as pd

from aquant.analytics.stock import stock_quote_summary


def test_stock_quote_summary_calculates_latest_change_and_technical_fields():
    start = date(2026, 1, 1)
    bars = pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "trade_date": start + timedelta(days=index),
                "open": 10 + index,
                "high": 11 + index,
                "low": 9 + index,
                "close": 10 + index,
                "volume": 1_000 + index,
                "amount": 10_000 + index,
            }
            for index in range(20)
        ]
    )

    summary = stock_quote_summary(bars, "000001.SZ")

    assert summary["symbol"] == "000001.SZ"
    assert summary["exchange"] == "深交所"
    assert summary["latest_date"] == date(2026, 1, 20)
    assert summary["latest_close"] == 29
    assert summary["change"] == 1
    assert summary["change_pct"] == 1 / 28
    assert summary["period_high"] == 30
    assert summary["period_low"] == 9
    assert summary["ma5"] == 27
    assert summary["ma20"] == 19.5
