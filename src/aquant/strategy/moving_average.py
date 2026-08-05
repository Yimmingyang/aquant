from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import Signal, SignalType


@dataclass(frozen=True)
class MovingAverageStrategy:
    short_window: int = 5
    long_window: int = 20
    target_weight: float = 0.1
    name: str = "双均线趋势策略"

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        signals: list[Signal] = []
        for symbol, frame in bars.groupby("symbol"):
            ordered = frame.sort_values("trade_date").copy()
            ordered["short_ma"] = ordered["close"].rolling(self.short_window).mean()
            ordered["long_ma"] = ordered["close"].rolling(self.long_window).mean()
            if len(ordered) < self.long_window + 1:
                continue
            previous = ordered.iloc[-2]
            current = ordered.iloc[-1]
            if (
                previous["short_ma"] <= previous["long_ma"]
                and current["short_ma"] > current["long_ma"]
            ):
                signals.append(
                    Signal(
                        symbol=symbol,
                        signal_type=SignalType.ENTER,
                        target_weight=self.target_weight,
                        reason="短均线上穿长均线，趋势转强。",
                    )
                )
            elif (
                previous["short_ma"] >= previous["long_ma"]
                and current["short_ma"] < current["long_ma"]
            ):
                signals.append(
                    Signal(
                        symbol=symbol,
                        signal_type=SignalType.EXIT,
                        target_weight=0.0,
                        reason="短均线下穿长均线，趋势转弱。",
                    )
                )
        return signals
