from __future__ import annotations

from dataclasses import dataclass
import math

import pandas as pd

from aquant.models import Signal, SignalType


def _known_boolean(value: object) -> bool | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y"}:
            return True
        if normalized in {"0", "false", "no", "n"}:
            return False
        return None
    return bool(value)


def _optional_finite_float(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


@dataclass(frozen=True)
class AShareTrendMomentumStrategy:
    """A-share close-based trend/momentum strategy with limit-up and suspension filters."""

    target_weight: float = 0.10
    breakout_window: int = 20
    name: str = "A股趋势动量策略"

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        signals: list[Signal] = []
        for symbol, frame in bars.groupby("symbol"):
            ordered = frame.sort_values("trade_date").copy()
            if len(ordered) < 60:
                continue
            for column in ["close", "high", "low", "volume"]:
                ordered[column] = pd.to_numeric(ordered[column], errors="coerce")
            ordered = ordered.dropna(subset=["close", "high", "low", "volume"])
            if len(ordered) < 60:
                continue
            ordered["ma20"] = ordered["close"].rolling(20).mean()
            ordered["ma60"] = ordered["close"].rolling(60).mean()
            ordered["avg_volume20"] = ordered["volume"].rolling(20).mean()
            current = ordered.iloc[-1]
            previous_high = float(ordered["high"].iloc[-self.breakout_window - 1 : -1].max())
            close = float(current["close"])
            ma20 = float(current["ma20"])
            ma60 = float(current["ma60"])
            volume_ratio = float(current["volume"] / current["avg_volume20"]) if current["avg_volume20"] else 0.0
            high20 = float(ordered["high"].tail(20).max())
            drawdown = close / high20 - 1 if high20 else 0.0
            suspension_status = _known_boolean(current.get("is_suspended"))
            limit_up = _optional_finite_float(current.get("limit_up"))
            at_limit_up = limit_up is not None and close >= limit_up * 0.999

            if close < ma20 or ma20 < ma60 or drawdown <= -0.08:
                reason = f"A股趋势转弱：收盘价 {close:.2f}，MA20 {ma20:.2f}，MA60 {ma60:.2f}，回撤 {drawdown:.2%}"
                signals.append(Signal(str(symbol), SignalType.EXIT, 0.0, reason))
            elif suspension_status is False and not at_limit_up and close > previous_high and close > ma20 > ma60 and volume_ratio >= 1.2:
                reason = f"A股趋势动量买入：突破{self.breakout_window}日高点，MA20>MA60，成交量为20日均量{volume_ratio:.2f}倍"
                signals.append(Signal(str(symbol), SignalType.ENTER, self.target_weight, reason))
        return signals
