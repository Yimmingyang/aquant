from datetime import date, timedelta

import pandas as pd

from aquant.analytics.portfolio import (
    build_alerts,
    holding_strategy_advice,
    holding_risk_score,
    portfolio_summary,
)
from aquant.models import SignalType
from aquant.strategy.breakout import BreakoutStrategy
from aquant.strategy.optimizer import optimize_moving_average
from aquant.strategy.rsi import RSIStrategy
from aquant.strategy.scanner import DailyScanner
from aquant.strategy.volume_trend import VolumeTrendStrategy


def _bars(closes, volumes=None):
    start = date(2026, 1, 1)
    if volumes is None:
        volumes = [1000] * len(closes)
    return pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "trade_date": start + timedelta(days=i),
                "open": close - 0.1,
                "high": close + 0.2,
                "low": close - 0.2,
                "close": close,
                "volume": volume,
                "amount": close * volume,
            }
            for i, (close, volume) in enumerate(zip(closes, volumes))
        ]
    )


def test_additional_strategies_emit_research_signals():
    breakout = BreakoutStrategy(lookback=3, target_weight=0.15)
    rsi = RSIStrategy(window=3, oversold=40, overbought=60, target_weight=0.1)
    volume = VolumeTrendStrategy(price_window=3, volume_window=3, target_weight=0.12)

    assert breakout.generate(_bars([10, 10.2, 10.3, 11.0]))[-1].signal_type == SignalType.ENTER
    assert rsi.generate(_bars([10, 9.8, 9.6, 9.4, 9.2]))[-1].signal_type == SignalType.ENTER
    assert volume.generate(_bars([10, 10.2, 10.4, 10.8], [100, 120, 130, 500]))[-1].signal_type == SignalType.ENTER


def test_daily_scanner_runs_multiple_strategies_per_symbol():
    scanner = DailyScanner([BreakoutStrategy(lookback=3), VolumeTrendStrategy(price_window=3, volume_window=3)])

    results = scanner.scan({"000001.SZ": _bars([10, 10.2, 10.3, 11.0], [100, 120, 130, 500])})

    assert {result.strategy for result in results} == {"突破策略", "放量趋势策略"}
    assert all(result.symbol == "000001.SZ" for result in results)


def test_portfolio_summary_risk_and_alerts():
    holdings = pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "name": "平安银行",
                "cost_price": 10.0,
                "quantity": 1000,
                "take_profit_price": 12.0,
                "stop_loss_price": 9.0,
            }
        ]
    )
    prices = {"000001.SZ": 11.9}

    summary = portfolio_summary(holdings, prices)
    alerts = build_alerts(summary)

    assert summary.iloc[0]["market_value"] == 11900
    assert holding_risk_score(summary.iloc[0]) >= 40
    assert alerts[0].level == "止盈观察"


def test_portfolio_risk_score_uses_continuous_position_and_loss_risk():
    holdings = pd.DataFrame(
        [
            {
                "symbol": "002315.SZ",
                "name": "Focus Tech",
                "cost_price": 32.26,
                "quantity": 63000,
                "take_profit_price": None,
                "stop_loss_price": None,
            },
            {
                "symbol": "002402.SZ",
                "name": "H&T",
                "cost_price": 34.0,
                "quantity": 110000,
                "take_profit_price": None,
                "stop_loss_price": None,
            },
        ]
    )
    summary = portfolio_summary(holdings, {"002315.SZ": 23.38, "002402.SZ": 23.5})

    risks = dict(zip(summary["symbol"], summary["risk_score"]))

    assert risks["002402.SZ"] > risks["002315.SZ"]
    assert risks["002402.SZ"] >= 70
    assert risks["002315.SZ"] < 70


def test_holding_strategy_advice_outputs_conservative_and_aggressive_actions():
    holdings = pd.DataFrame(
        [
            {
                "symbol": "002402.SZ",
                "name": "和而泰",
                "cost_price": 34.0,
                "quantity": 1100,
                "take_profit_price": 38.0,
                "stop_loss_price": 24.0,
            },
            {
                "symbol": "002315.SZ",
                "name": "焦点科技",
                "cost_price": 32.26,
                "quantity": 630,
                "take_profit_price": 36.0,
                "stop_loss_price": 22.0,
            },
        ]
    )
    summary = portfolio_summary(holdings, {"002402.SZ": 23.5, "002315.SZ": 31.5})
    summary["ma5"] = [23.2, 31.8]
    summary["ma20"] = [26.8, 30.9]
    summary["rsi"] = [35.0, 54.0]
    summary["volume_ratio"] = [0.9, 1.8]

    advice = holding_strategy_advice(summary)
    rows = {row["股票代码"]: row for _, row in advice.iterrows()}

    assert rows["002402.SZ"]["保守建议"] == "止损预警"
    assert rows["002402.SZ"]["进攻建议"] == "禁止补仓"
    assert "亏损" in rows["002402.SZ"]["保守原因"]
    assert rows["002315.SZ"]["保守建议"] == "控仓持有"
    assert rows["002315.SZ"]["进攻建议"] == "小仓试探"
    assert "量能" in rows["002315.SZ"]["进攻原因"]


def test_moving_average_optimizer_returns_ranked_parameters():
    result = optimize_moving_average(_bars([10, 10.1, 10.3, 10.7, 11.0, 10.9, 11.4]), [(2, 3), (2, 4)])

    assert list(result.columns) == ["short_window", "long_window", "return_pct", "trades"]
    assert result.iloc[0]["return_pct"] >= result.iloc[-1]["return_pct"]
