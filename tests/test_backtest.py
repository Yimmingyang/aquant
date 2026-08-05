from datetime import date

import pandas as pd

from aquant.backtest.engine import BacktestEngine
from aquant.config import AppConfig
from aquant.models import Order, OrderSide, Position


def test_backtest_blocks_buy_at_limit_up():
    bars = pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "trade_date": date(2024, 1, 2),
                "open": 11.0,
                "high": 11.0,
                "low": 11.0,
                "close": 11.0,
                "volume": 1000,
                "amount": 11000,
                "is_suspended": False,
                "limit_up": 11.0,
                "limit_down": 9.0,
            }
        ]
    )
    engine = BacktestEngine(AppConfig())
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=100, price=11.0)

    result = engine.execute_order(order, bars.iloc[0], cash=100000, positions={})

    assert result.fill is None
    assert result.reason_code == "limit_up_buy_blocked"


def test_backtest_applies_sell_stamp_duty_and_commission():
    bar = pd.Series(
        {
            "symbol": "000001.SZ",
            "trade_date": date(2024, 1, 3),
            "close": 10.0,
            "is_suspended": False,
            "limit_up": 11.0,
            "limit_down": 9.0,
        }
    )
    config = AppConfig(commission_rate=0.001, min_commission=5.0, stamp_duty_rate=0.001)
    engine = BacktestEngine(config)
    order = Order(symbol="000001.SZ", side=OrderSide.SELL, quantity=1000, price=10.0)

    result = engine.execute_order(order, bar, cash=0, positions={})

    assert result.fill is not None
    assert result.fill.commission == 10.0
    assert result.fill.stamp_duty == 10.0


def test_backtest_blocks_same_day_sell_when_available_quantity_is_zero():
    bar = pd.Series(
        {
            "symbol": "000001.SZ",
            "trade_date": date(2024, 1, 2),
            "close": 10.0,
            "is_suspended": False,
            "limit_up": 11.0,
            "limit_down": 9.0,
        }
    )
    engine = BacktestEngine(AppConfig())
    order = Order(symbol="000001.SZ", side=OrderSide.SELL, quantity=100, price=10.0)
    positions = {
        "000001.SZ": Position(
            symbol="000001.SZ",
            quantity=100,
            available_quantity=0,
            cost_basis=10.0,
            last_price=10.0,
        )
    }

    result = engine.execute_order(order, bar, cash=10000, positions=positions)

    assert result.fill is None
    assert result.reason_code == "t_plus_one_blocked"
