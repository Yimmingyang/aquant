from __future__ import annotations

import pandas as pd


def summarize_returns(equity: pd.Series) -> dict[str, float]:
    if equity.empty:
        return {
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "volatility": 0.0,
            "sharpe": 0.0,
        }

    total_return = float(equity.iloc[-1] / equity.iloc[0] - 1)
    running_max = equity.cummax()
    drawdown = equity / running_max - 1
    returns = equity.pct_change().dropna()
    volatility = float(returns.std() * (252**0.5)) if not returns.empty else 0.0
    sharpe = (
        float((returns.mean() / returns.std()) * (252**0.5))
        if len(returns) > 1 and returns.std() != 0
        else 0.0
    )
    return {
        "total_return": round(total_return, 6),
        "max_drawdown": round(float(drawdown.min()), 6),
        "volatility": round(volatility, 6),
        "sharpe": round(sharpe, 6),
    }
