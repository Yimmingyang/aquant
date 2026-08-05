from aquant.broker.paper import PaperBroker
from aquant.config import AppConfig
from aquant.data.providers import FixtureProvider
from aquant.models import Order, OrderSide, OrderStatus
from aquant.risk.rules import RiskEngine
from aquant.strategy.moving_average import MovingAverageStrategy


def test_docker_image_installs_data_provider_extras():
    dockerfile = open("Dockerfile", encoding="utf-8").read()

    assert ".[data]" in dockerfile


def test_fixture_strategy_risk_paper_broker_flow():
    config = AppConfig(max_position_pct=0.2)
    provider = FixtureProvider()
    bars = provider.daily_bars("000001.SZ", "2024-01-01", "2024-03-01")
    strategy = MovingAverageStrategy(short_window=3, long_window=5, target_weight=0.1)
    signals = strategy.generate(bars)
    broker = PaperBroker(cash=config.initial_cash)
    risk = RiskEngine(config)

    order = Order(
        symbol="000001.SZ",
        side=OrderSide.BUY,
        quantity=1000,
        price=float(bars.iloc[-1]["close"]),
    )
    result = risk.check_order(order, cash=broker.get_cash(), positions=broker.get_positions())

    assert isinstance(signals, list)
    assert result.allowed is True
    assert broker.submit_order(order).status == OrderStatus.ACCEPTED
