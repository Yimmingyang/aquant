from aquant.config import AppConfig
from aquant.models import Order, OrderSide
from aquant.risk.rules import RiskEngine


def test_risk_blocks_blacklisted_symbol():
    engine = RiskEngine(AppConfig(), blacklist={"000001.SZ"})
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    result = engine.check_order(order, cash=100000, positions={})

    assert result.allowed is False
    assert result.reason_code == "blacklisted_symbol"


def test_risk_blocks_oversized_single_position():
    config = AppConfig(initial_cash=100000, max_position_pct=0.1)
    engine = RiskEngine(config)
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=2000, price=10)

    result = engine.check_order(order, cash=100000, positions={})

    assert result.allowed is False
    assert result.reason_code == "max_position_pct"


def test_risk_allows_small_order_with_cash_reserve():
    config = AppConfig(initial_cash=100000, max_position_pct=0.2, min_cash_reserve=1000)
    engine = RiskEngine(config)
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    result = engine.check_order(order, cash=100000, positions={})

    assert result.allowed is True
