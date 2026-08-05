from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import Signal, SignalType


@dataclass(frozen=True)
class RSIStrategy:
    window: int = 14
    oversold: float = 30
    overbought: float = 70
    target_weight: float = 0.08
    name: str = "RSI反转策略"

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        if len(bars) <= self.window:
            return []
        df = bars.sort_values("trade_date").reset_index(drop=True)
        delta = df["close"].diff()
        gains = delta.clip(lower=0).rolling(self.window).mean()
        losses = (-delta.clip(upper=0)).rolling(self.window).mean()
        rs = gains / losses.replace(0, pd.NA)
        rsi = (100 - (100 / (1 + rs))).fillna(100)
        last_rsi = float(rsi.iloc[-1])
        symbol = str(df.iloc[-1]["symbol"])
        if last_rsi <= self.oversold:
            return [Signal(symbol, SignalType.ENTER, self.target_weight, f"RSI {last_rsi:.1f} 进入超卖观察区")]
        if last_rsi >= self.overbought:
            return [Signal(symbol, SignalType.EXIT, 0.0, f"RSI {last_rsi:.1f} 进入超买观察区")]
        return []
