from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import Signal, SignalType


@dataclass(frozen=True)
class BreakoutStrategy:
    lookback: int = 20
    target_weight: float = 0.12
    name: str = "突破策略"

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        if len(bars) <= self.lookback:
            return []
        df = bars.sort_values("trade_date").reset_index(drop=True)
        last = df.iloc[-1]
        prior_high = df["high"].iloc[-self.lookback - 1 : -1].max()
        if float(last["close"]) > float(prior_high):
            return [
                Signal(
                    symbol=str(last["symbol"]),
                    signal_type=SignalType.ENTER,
                    target_weight=self.target_weight,
                    reason=f"收盘价突破近 {self.lookback} 日高点",
                )
            ]
        return []
