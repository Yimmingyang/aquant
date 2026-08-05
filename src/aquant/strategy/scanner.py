from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import SignalType
from aquant.strategy.base import Strategy


@dataclass(frozen=True)
class ScanResult:
    symbol: str
    strategy: str
    signal_type: SignalType
    target_weight: float
    reason: str


class DailyScanner:
    def __init__(self, strategies: list[Strategy]):
        self.strategies = strategies

    def scan(self, bars_by_symbol: dict[str, pd.DataFrame]) -> list[ScanResult]:
        results: list[ScanResult] = []
        for symbol, bars in bars_by_symbol.items():
            for strategy in self.strategies:
                strategy_name = getattr(strategy, "name", strategy.__class__.__name__)
                for signal in strategy.generate(bars):
                    results.append(
                        ScanResult(
                            symbol=symbol,
                            strategy=strategy_name,
                            signal_type=signal.signal_type,
                            target_weight=signal.target_weight,
                            reason=signal.reason,
                        )
                    )
        return results
