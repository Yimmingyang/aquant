import pytest

from aquant.broker.paper import PaperBroker
from aquant.broker.qmt import QmtBroker
from aquant.config import AppConfig, TradingMode
from aquant.models import Order, OrderSide, OrderStatus


def test_paper_broker_accepts_and_records_orders():
    broker = PaperBroker(cash=100000)
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    accepted = broker.submit_order(order)

    assert accepted.status == OrderStatus.ACCEPTED
    assert broker.orders[-1].symbol == "000001.SZ"


def test_qmt_broker_blocks_live_submit_without_confirmation():
    broker = QmtBroker(AppConfig(trading_mode=TradingMode.LIVE, live_order_enabled=True))
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    with pytest.raises(PermissionError):
        broker.submit_order(order)
