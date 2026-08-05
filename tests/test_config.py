import pytest

from aquant.config import AppConfig, TradingMode


def test_default_trading_mode_is_paper():
    config = AppConfig()

    assert config.trading_mode == TradingMode.PAPER
    assert config.live_order_enabled is False
    assert config.live_runtime_confirmed is False


def test_live_submission_requires_two_explicit_flags():
    config = AppConfig(trading_mode=TradingMode.LIVE, live_order_enabled=True)

    assert config.can_submit_live_orders() is False

    confirmed = AppConfig(
        trading_mode=TradingMode.LIVE,
        live_order_enabled=True,
        live_runtime_confirmed=True,
    )
    assert confirmed.can_submit_live_orders() is True


def test_invalid_risk_limits_are_rejected():
    with pytest.raises(ValueError):
        AppConfig(max_position_pct=1.2)
