from datetime import date

from aquant.models import Bar, Order, OrderSide, Signal, SignalType


def test_bar_uses_a_share_symbol_and_trade_date():
    bar = Bar(
        symbol="000001.SZ",
        trade_date=date(2024, 1, 2),
        open=10.0,
        high=10.5,
        low=9.8,
        close=10.2,
        volume=1000000,
        amount=10200000.0,
    )

    assert bar.symbol == "000001.SZ"
    assert bar.trade_date.isoformat() == "2024-01-02"


def test_order_value_uses_price_times_quantity():
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10.2)

    assert order.notional == 10200.0


def test_signal_keeps_reason_for_audit():
    signal = Signal(
        symbol="000001.SZ",
        signal_type=SignalType.ENTER,
        target_weight=0.1,
        reason="short_ma_crossed_above_long_ma",
    )

    assert signal.reason == "short_ma_crossed_above_long_ma"
