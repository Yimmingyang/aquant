from __future__ import annotations

import pandas as pd


def optimize_moving_average(bars: pd.DataFrame, windows: list[tuple[int, int]]) -> pd.DataFrame:
    df = bars.sort_values("trade_date").reset_index(drop=True).copy()
    rows = []
    for short_window, long_window in windows:
        if short_window >= long_window or len(df) <= long_window:
            continue
        short_ma = df["close"].rolling(short_window).mean()
        long_ma = df["close"].rolling(long_window).mean()
        signal = (short_ma > long_ma).astype(int)
        position = signal.shift(1).fillna(0)
        returns = df["close"].pct_change().fillna(0)
        strategy_returns = returns * position
        trades = int(signal.diff().abs().fillna(0).sum())
        rows.append(
            {
                "short_window": short_window,
                "long_window": long_window,
                "return_pct": float((1 + strategy_returns).prod() - 1),
                "trades": trades,
            }
        )
    result = pd.DataFrame(rows, columns=["short_window", "long_window", "return_pct", "trades"])
    if result.empty:
        return result
    return result.sort_values(["return_pct", "trades"], ascending=[False, True]).reset_index(drop=True)
