from __future__ import annotations

import pandas as pd


def summarize_returns(equity: pd.Series, initial_cash: float | None = None) -> dict[str, float]:
    """Summarize an equity curve.

    ``initial_cash`` is optional so existing backtest callers retain their
    historical first-observation baseline.  Account-level reporting should
    pass it explicitly because the first stored snapshot may already include
    trading profit, loss, and costs.
    """
    if equity.empty:
        return {
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "volatility": 0.0,
            "sharpe": 0.0,
        }

    return_baseline = float(initial_cash) if initial_cash is not None else float(equity.iloc[0])
    if return_baseline <= 0:
        raise ValueError("return baseline must be positive")
    total_return = float(equity.iloc[-1] / return_baseline - 1)
    running_max = equity.cummax()
    drawdown = equity / running_max - 1
    returns = equity.pct_change().dropna()
    # pandas uses sample standard deviation (ddof=1), which is NaN for a
    # single daily return.  Never leak NaN into the JSON API: it is not valid
    # JSON and causes the paper-trading page to fail during response.json().
    return_std = returns.std() if len(returns) > 1 else 0.0
    volatility = float(return_std * (252**0.5)) if pd.notna(return_std) else 0.0
    sharpe = (
        float((returns.mean() / returns.std()) * (252**0.5))
        if len(returns) > 1 and pd.notna(return_std) and return_std != 0
        else 0.0
    )
    return {
        "total_return": round(total_return, 6),
        "max_drawdown": round(float(drawdown.min()), 6),
        "volatility": round(volatility, 6),
        "sharpe": round(sharpe, 6),
    }
