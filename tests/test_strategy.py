from datetime import date, timedelta

import pandas as pd

from aquant.models import SignalType
from aquant.strategy.moving_average import MovingAverageStrategy


def _bars(closes):
    start = date(2024, 1, 1)
    return pd.DataFrame(
        [
            {"symbol": "000001.SZ", "trade_date": start + timedelta(days=i), "close": close}
            for i, close in enumerate(closes)
        ]
    )


def test_moving_average_strategy_enters_on_bullish_cross():
    strategy = MovingAverageStrategy(short_window=2, long_window=3, target_weight=0.2)

    signals = strategy.generate(_bars([10, 10, 10, 12]))

    assert signals[-1].symbol == "000001.SZ"
    assert signals[-1].signal_type == SignalType.ENTER
    assert signals[-1].target_weight == 0.2


def test_moving_average_strategy_exits_on_bearish_cross():
    strategy = MovingAverageStrategy(short_window=2, long_window=3, target_weight=0.2)

    signals = strategy.generate(_bars([12, 12, 12, 10]))

    assert signals[-1].signal_type == SignalType.EXIT
    assert signals[-1].target_weight == 0.0
