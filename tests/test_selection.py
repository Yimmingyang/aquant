from datetime import date, timedelta

import pandas as pd

from aquant.selection import backtest_top_selection, rank_stock_candidates


def _bars(symbol: str, closes: list[float], volumes: list[float] | None = None) -> pd.DataFrame:
    start = date(2024, 1, 1)
    if volumes is None:
        volumes = [1_000_000 + index * 10_000 for index in range(len(closes))]
    rows = []
    for index, close in enumerate(closes):
        rows.append(
            {
                "symbol": symbol,
                "trade_date": start + timedelta(days=index),
                "open": close * 0.99,
                "high": close * 1.02,
                "low": close * 0.98,
                "close": close,
                "volume": volumes[index],
                "amount": close * volumes[index],
            }
        )
    return pd.DataFrame(rows)


def test_rank_stock_candidates_prefers_trend_breakout_and_volume_confirmation():
    strong = _bars(
        "300001.SZ",
        [10 + index * 0.16 for index in range(80)],
        [900_000 + index * 25_000 for index in range(80)],
    )
    weak = _bars(
        "600001.SH",
        [20 - index * 0.04 for index in range(80)],
        [1_500_000 - index * 4_000 for index in range(80)],
    )

    ranked = rank_stock_candidates({"300001.SZ": strong, "600001.SH": weak}, top_n=2)

    assert list(ranked["symbol"]) == ["300001.SZ", "600001.SH"]
    assert ranked.iloc[0]["score"] > ranked.iloc[1]["score"]
    assert "趋势" in ranked.iloc[0]["reasons"]
    assert "放量" in ranked.iloc[0]["reasons"]


def test_backtest_top_selection_builds_equal_weight_equity_curve_and_metrics():
    first = _bars("300001.SZ", [10, 10.5, 11, 11.5, 12])
    second = _bars("600001.SH", [20, 20.2, 20.1, 20.4, 20.8])

    result = backtest_top_selection({"300001.SZ": first, "600001.SH": second}, ["300001.SZ", "600001.SH"])

    assert result.equity_curve.iloc[0]["equity"] == 100000.0
    assert result.equity_curve.iloc[-1]["equity"] > 100000.0
    assert result.metrics["total_return"] > 0
    assert result.metrics["max_drawdown"] <= 0
