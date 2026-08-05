import pandas as pd

from aquant.reporting.metrics import summarize_returns


def test_summarize_returns_calculates_total_return_and_drawdown():
    equity = pd.Series([100.0, 110.0, 105.0, 120.0])

    metrics = summarize_returns(equity)

    assert metrics["total_return"] == 0.2
    assert round(metrics["max_drawdown"], 4) == -0.0455


def test_summarize_returns_handles_empty_equity():
    metrics = summarize_returns(pd.Series([], dtype=float))

    assert metrics["total_return"] == 0.0
    assert metrics["max_drawdown"] == 0.0
