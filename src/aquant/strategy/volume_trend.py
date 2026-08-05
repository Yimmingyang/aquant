from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import Signal, SignalType


@dataclass(frozen=True)
class VolumeTrendStrategy:
    price_window: int = 5
    volume_window: int = 10
    volume_multiplier: float = 1.6
    target_weight: float = 0.1
    name: str = "放量趋势策略"

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        min_rows = max(self.price_window, self.volume_window) + 1
        if len(bars) < min_rows:
            return []
        df = bars.sort_values("trade_date").reset_index(drop=True)
        last = df.iloc[-1]
        price_ma = df["close"].rolling(self.price_window).mean()
        volume_ma = df["volume"].rolling(self.volume_window).mean()
        price_up = float(last["close"]) > float(price_ma.iloc[-1])
        volume_up = float(last["volume"]) >= float(volume_ma.iloc[-2]) * self.volume_multiplier
        if price_up and volume_up:
            return [
                Signal(
                    str(last["symbol"]),
                    SignalType.ENTER,
                    self.target_weight,
                    "价格站上均线且成交量明显放大",
                )
            ]
        return []
