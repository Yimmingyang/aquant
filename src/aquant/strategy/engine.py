from __future__ import annotations

from datetime import timedelta
from typing import Iterable

import pandas as pd


STRATEGY_VERSION = "a_share_engine_v1.0.0"
PARAMETER_VERSION = "a_share_params_v1.0.0"


def _piecewise(value: float, points: Iterable[tuple[float, float]]) -> float:
    ordered = sorted(points)
    if value <= ordered[0][0]:
        return float(ordered[0][1])
    if value >= ordered[-1][0]:
        return float(ordered[-1][1])
    for (left_x, left_y), (right_x, right_y) in zip(ordered, ordered[1:]):
        if left_x <= value <= right_x:
            ratio = (value - left_x) / (right_x - left_x)
            return float(left_y + ratio * (right_y - left_y))
    return float(ordered[-1][1])


def _prepare(bars: pd.DataFrame) -> pd.DataFrame:
    frame = bars.copy().sort_values("trade_date").drop_duplicates("trade_date").reset_index(drop=True)
    for column in ("open", "high", "low", "close", "volume", "amount"):
        if column not in frame:
            frame[column] = 0.0
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.dropna(subset=["close", "high", "low", "volume"])


def _empty_result(symbol: str, reason: str) -> dict[str, object]:
    return {
        "status": "data_insufficient",
        "action": "数据不足",
        "action_code": "data_insufficient",
        "symbol": symbol,
        "score": None,
        "opportunity_score": None,
        "short_score": None,
        "trend_score": None,
        "risk_score": None,
        "confidence": {"level": "low", "score": 0, "reasons": [reason]},
        "market_regime": "NEUTRAL",
        "position_guidance": {},
        "passed_conditions": [],
        "failed_conditions": [reason],
        "risk_tags": ["data_insufficient"],
        "signal_date": None,
        "executable_from": None,
        "signal_expire_trade_date": None,
        "data_quality": {"status": "insufficient", "required_window_complete": False},
        "data_as_of": None,
        "data_source": "unknown",
        "strategy_version": STRATEGY_VERSION,
        "strategy_parameter_version": PARAMETER_VERSION,
        "market_rule_version": "cn_equity_rules_unresolved",
        "tax_fee_version": "cn_tax_fee_unresolved",
        "data_version": "unversioned",
        "adjustment_version": "pit_adjustment_unresolved",
    }


def _risk_multiplier(risk_score: float) -> float:
    if risk_score >= 80:
        return 0.0
    if risk_score >= 65:
        return 0.25
    if risk_score >= 45:
        return 0.50
    return 1.0


def build_a_share_engine_result(bars: pd.DataFrame, symbol: str) -> dict[str, object]:
    frame = _prepare(bars)
    if len(frame) < 70:
        return _empty_result(symbol, "至少需要 70 个有效交易日计算 MA60 的 10 日斜率")

    close = frame["close"]
    high = frame["high"]
    volume = frame["volume"]
    latest = float(close.iloc[-1])
    latest_date = pd.Timestamp(frame["trade_date"].iloc[-1]).date()
    latest_date_text = str(latest_date)

    momentum_points = {
        5: [(-0.08, 0), (-0.03, 25), (0.0, 50), (0.03, 75), (0.08, 100)],
        10: [(-0.12, 0), (-0.05, 25), (0.0, 50), (0.05, 75), (0.12, 100)],
        20: [(-0.20, 0), (-0.08, 25), (0.0, 50), (0.08, 75), (0.20, 100)],
    }
    momentum_scores = {
        days: _piecewise(float(close.iloc[-1] / close.iloc[-days - 1] - 1), points)
        for days, points in momentum_points.items()
    }
    prior_high = float(high.iloc[-21:-1].max())
    breakout_distance = latest / prior_high - 1 if prior_high else 0.0
    breakout_score = _piecewise(breakout_distance, [(-0.05, 0), (0.0, 45), (0.02, 75), (0.05, 100)])
    volume_reference = float(volume.iloc[-21:-1].mean())
    volume_ratio = latest_volume / volume_reference if (latest_volume := float(volume.iloc[-1])) and volume_reference else 0.0
    volume_score = _piecewise(volume_ratio, [(0.5, 0), (0.8, 30), (1.0, 50), (1.5, 80), (2.5, 100)])
    confirmation_score = 75.0 if latest >= float(close.iloc[-2]) and volume_ratio >= 1.0 else 35.0
    short_score = (
        sum(momentum_scores.values()) / 3 * 0.35
        + breakout_score * 0.30
        + volume_score * 0.20
        + confirmation_score * 0.15
    )

    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    latest_ma20 = float(ma20.iloc[-1])
    latest_ma60 = float(ma60.iloc[-1])
    ma_group = 80.0 if latest > latest_ma20 and latest_ma20 > latest_ma60 else 25.0
    slope_points = [(-0.10, 0), (-0.02, 30), (0.0, 50), (0.02, 75), (0.10, 100)]
    slope20 = float(ma20.iloc[-1] / ma20.iloc[-11] - 1)
    slope60 = float(ma60.iloc[-1] / ma60.iloc[-11] - 1)
    slope_score = (_piecewise(slope20, slope_points) + _piecewise(slope60, slope_points)) / 2
    trend_quality = float((close.tail(20) > ma20.tail(20)).mean())
    quality_score = _piecewise(trend_quality, [(0.0, 0), (0.4, 25), (0.6, 50), (0.8, 75), (1.0, 100)])
    trend_score = ma_group * 0.40 + slope_score * 0.20 + 50.0 * 0.25 + quality_score * 0.15

    returns = close.pct_change().dropna()
    volatility = float(returns.tail(20).std() * (250**0.5))
    volatility_risk = _piecewise(volatility, [(0.10, 0), (0.20, 35), (0.35, 70), (0.60, 100)])
    rolling_high = high.tail(60).max()
    drawdown_loss = max(0.0, 1 - latest / float(rolling_high)) if rolling_high else 0.0
    drawdown_risk = _piecewise(drawdown_loss, [(0.0, 0), (0.05, 25), (0.15, 60), (0.30, 100)])
    stop_reference = min(latest_ma20 - volatility * latest * 0.5, latest * 0.92)
    stop_distance = max(0.0, (latest - stop_reference) / latest) if latest else 0.0
    stop_risk = _piecewise(stop_distance, [(0.03, 90), (0.08, 45), (0.15, 15), (0.25, 0)])
    avg_amount = float(frame["amount"].tail(20).replace(0, pd.NA).dropna().mean() or 0)
    liquidity_risk = _piecewise(avg_amount, [(0.0, 100), (5e7, 60), (2e8, 25), (1e9, 0)])
    available_risk_weight = 0.25 + 0.20 + 0.15 + 0.15
    risk_score = (volatility_risk * 0.25 + drawdown_risk * 0.20 + stop_risk * 0.15 + liquidity_risk * 0.15) / available_risk_weight
    risk_score = round(min(100.0, max(0.0, risk_score)), 2)
    opportunity_score = round(short_score * 0.45 + trend_score * 0.55, 2)
    multiplier = _risk_multiplier(risk_score)

    passed = ["有效交易日达到 70 个", "短线机会层已计算", "中线趋势层已计算", "市场环境默认 NEUTRAL"]
    failed: list[str] = ["缺少宽基、板块和行业相对强弱数据"]
    tags = ["market_context_partial"]
    if risk_score >= 80:
        action_code, action = "risk_blocked", "风险阻断"
        tags.append("risk_score_high")
    elif opportunity_score >= 72 and short_score >= 70 and trend_score >= 70 and risk_score < 65:
        action_code, action = "buy_candidate", "买入候选"
    elif short_score >= 60 and trend_score >= 60:
        action_code, action = "watch_strong", "偏强观察"
    else:
        action_code, action = "hold", "继续观察"
        failed.append("短线或中线分数未同时达到偏强观察门槛")

    confidence_score = round(max(0.0, min(100.0, 75.0 - (15.0 if failed else 0.0))))
    return {
        "status": "success",
        "action": action,
        "action_code": action_code,
        "symbol": symbol,
        "score": opportunity_score,
        "opportunity_score": opportunity_score,
        "short_score": round(short_score, 2),
        "trend_score": round(trend_score, 2),
        "risk_score": risk_score,
        "confidence": {"level": "medium" if confidence_score >= 60 else "low", "score": confidence_score, "reasons": failed},
        "market_regime": "NEUTRAL",
        "position_guidance": {
            "risk_position_multiplier": multiplier,
            "max_single_position": round(0.08 * multiplier, 4),
            "suggested_position_min": 0.02 if multiplier else 0.0,
            "suggested_position_max": round(min(0.08, 0.02 + opportunity_score / 100 * 0.06) * multiplier, 4),
            "position_reason": tags,
        },
        "passed_conditions": passed,
        "failed_conditions": failed,
        "risk_tags": tags,
        "signal_date": latest_date_text,
        "executable_from": str(latest_date + timedelta(days=1)),
        "signal_expire_trade_date": str(latest_date + timedelta(days=3)),
        "data_quality": {"status": "partial", "required_window_complete": True, "is_fallback_source": False, "is_stale": False},
        "data_as_of": latest_date_text,
        "data_source": "bars_provider",
        "strategy_version": STRATEGY_VERSION,
        "strategy_parameter_version": PARAMETER_VERSION,
        "market_rule_version": "cn_equity_rules_unresolved",
        "tax_fee_version": "cn_tax_fee_unresolved",
        "data_version": "unversioned",
        "adjustment_version": "pit_adjustment_unresolved",
        "features": {
            "momentum_5": round(momentum_scores[5], 4),
            "momentum_10": round(momentum_scores[10], 4),
            "momentum_20": round(momentum_scores[20], 4),
            "breakout_distance": round(float(breakout_distance), 8),
            "breakout_score": round(float(breakout_score), 4),
            "volume_ratio": round(float(volume_ratio), 6),
            "volume_score": round(float(volume_score), 4),
            "ma20_gap": round(float(latest / latest_ma20 - 1.0), 8) if latest_ma20 else 0.0,
            "ma60_gap": round(float(latest / latest_ma60 - 1.0), 8) if latest_ma60 else 0.0,
            "ma20_slope": round(float(slope20), 8),
            "ma60_slope": round(float(slope60), 8),
            "trend_quality": round(float(trend_quality), 6),
            "annualized_volatility": round(float(volatility), 8),
            "drawdown_loss": round(float(drawdown_loss), 8),
            "stop_distance": round(float(stop_distance), 8),
            "liquidity_risk": round(float(liquidity_risk), 4),
        },
    }
