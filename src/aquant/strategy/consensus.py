from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Callable

import pandas as pd


@dataclass(frozen=True)
class ConsensusVote:
    name: str
    group: str
    direction: str
    score: float
    reason: str


@dataclass(frozen=True)
class ConsensusResult:
    action: str
    score: int
    bull_votes: int
    bear_votes: int
    neutral_votes: int
    total_votes: int
    groups: dict[str, dict[str, int]]
    votes: list[ConsensusVote]

    def as_dict(self) -> dict[str, object]:
        observation_reasons = [vote.reason for vote in self.votes if vote.direction == "neutral"]
        return {
            "action": self.action,
            "score": self.score,
            "reason": "；".join(observation_reasons) if observation_reasons else "多数指标已经形成明确方向",
            "counts": {
                "bull": self.bull_votes,
                "bear": self.bear_votes,
                "neutral": self.neutral_votes,
                "total": self.total_votes,
            },
            "groups": self.groups,
            "votes": [asdict(vote) for vote in self.votes],
        }


MetricFn = Callable[[pd.DataFrame], tuple[float, float, str, str]]


def build_consensus(bars: pd.DataFrame) -> ConsensusResult:
    df = _prepare_bars(bars)
    specs: list[tuple[str, str, MetricFn]] = [
        ("MA5>MA20", "趋势", lambda x: _spread_value(_ma(x, 5), _ma(x, 20), "MA5 强于 MA20", "MA5 弱于 MA20")),
        ("MA10>MA30", "趋势", lambda x: _spread_value(_ma(x, 10), _ma(x, 30), "MA10 强于 MA30", "MA10 弱于 MA30")),
        ("MA20>MA60", "趋势", lambda x: _spread_value(_ma(x, 20), _ma(x, 60), "MA20 强于 MA60", "MA20 弱于 MA60")),
        ("收盘>MA20", "趋势", lambda x: _spread_value(_close(x), _ma(x, 20), "价格站上 MA20", "价格跌破 MA20")),
        ("收盘>MA60", "趋势", lambda x: _spread_value(_close(x), _ma(x, 60), "价格站上 MA60", "价格跌破 MA60")),
        ("MA20斜率", "趋势", lambda x: _slope(_ma_series(x, 20), 10, "MA20 上行", "MA20 下行")),
        ("MA60斜率", "趋势", lambda x: _slope(_ma_series(x, 60), 15, "MA60 上行", "MA60 下行")),
        ("高低点抬升", "趋势", _higher_low_high),
        ("5日动量", "动量", lambda x: _return_signal(x, 5)),
        ("10日动量", "动量", lambda x: _return_signal(x, 10)),
        ("20日动量", "动量", lambda x: _return_signal(x, 20)),
        ("60日动量", "动量", lambda x: _return_signal(x, 60)),
        ("贴近20日高点", "动量", lambda x: _near_high(x, 20)),
        ("突破10日高点", "动量", lambda x: _breakout(x, 10)),
        ("RSI健康", "动量", _rsi_signal),
        ("MACD金叉", "动量", _macd_cross),
        ("MACD柱线", "动量", _macd_hist),
        ("动量加速", "动量", _acceleration),
        ("量能高于均量", "量价", _volume_spread),
        ("量能趋势", "量价", _volume_trend),
        ("价涨量增", "量价", _price_volume_confirm),
        ("资金活跃", "量价", _amount_trend),
        ("放量方向", "量价", _volume_direction),
        ("BOLL位置", "波动", _boll_position),
        ("回撤控制", "波动", _drawdown_signal),
        ("波动质量", "波动", _volatility_quality),
        ("VWAP位置", "量价", _vwap_signal),
        ("3日连续性", "短线", lambda x: _streak_signal(x, 3)),
        ("5日胜率", "短线", lambda x: _win_rate_signal(x, 5)),
        ("最低价守住MA20", "风控", lambda x: _spread_value(float(x["low"].iloc[-1]), _ma(x, 20), "最低价守住 MA20", "最低价跌破 MA20")),
        ("收盘强弱", "短线", lambda x: _spread_value(_close(x), float(x["open"].iloc[-1]), "收盘强于开盘", "收盘弱于开盘")),
        ("综合趋势", "综合", _composite_signal),
    ]
    votes = [_make_vote(name, group, fn(df)) for name, group, fn in specs]
    bull_votes = sum(1 for vote in votes if vote.direction == "bull")
    bear_votes = sum(1 for vote in votes if vote.direction == "bear")
    neutral_votes = len(votes) - bull_votes - bear_votes
    groups: dict[str, dict[str, int]] = {}
    for vote in votes:
        bucket = groups.setdefault(vote.group, {"bull": 0, "bear": 0, "neutral": 0})
        bucket[vote.direction] += 1
    return ConsensusResult(
        action=_action_from_votes(bull_votes, bear_votes),
        score=round(bull_votes / len(votes) * 100) if votes else 0,
        bull_votes=bull_votes,
        bear_votes=bear_votes,
        neutral_votes=neutral_votes,
        total_votes=len(votes),
        groups=groups,
        votes=votes,
    )


def _prepare_bars(bars: pd.DataFrame) -> pd.DataFrame:
    if bars.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "amount"])
    df = bars.copy().sort_values("trade_date").reset_index(drop=True)
    for column in ["open", "high", "low", "close", "volume", "amount"]:
        if column not in df.columns:
            df[column] = 0.0
        df[column] = pd.to_numeric(df[column], errors="coerce").ffill().fillna(0.0)
    return df


def _make_vote(name: str, group: str, payload: tuple[float, float, str, str]) -> ConsensusVote:
    value, threshold, bull_reason, bear_reason = payload
    if value > threshold:
        return ConsensusVote(name, group, "bull", round(float(value), 6), bull_reason)
    if value < -threshold:
        return ConsensusVote(name, group, "bear", round(float(value), 6), bear_reason)
    return ConsensusVote(name, group, "neutral", round(float(value), 6), "信号不够明确，暂不参与方向投票")


def _action_from_votes(bull: int, bear: int) -> str:
    if bull >= 28:
        return "强买入"
    if bear >= 28:
        return "强卖出"
    if bull >= 24:
        return "买入"
    if bear >= 24:
        return "卖出"
    if bull >= 20:
        return "加仓"
    if bear >= 20:
        return "减仓"
    return "持有"


def _close(df: pd.DataFrame) -> float:
    return float(df["close"].iloc[-1]) if not df.empty else 0.0


def _ma_series(df: pd.DataFrame, window: int) -> pd.Series:
    return df["close"].rolling(window, min_periods=max(2, min(window, len(df)))).mean()


def _ma(df: pd.DataFrame, window: int) -> float:
    series = _ma_series(df, window).dropna()
    return float(series.iloc[-1]) if not series.empty else _close(df)


def _spread_value(left: float, right: float, bull_reason: str, bear_reason: str) -> tuple[float, float, str, str]:
    if right == 0:
        return 0.0, 0.003, bull_reason, bear_reason
    return left / right - 1, 0.003, bull_reason, bear_reason


def _slope(series: pd.Series, lookback: int, bull_reason: str, bear_reason: str) -> tuple[float, float, str, str]:
    clean = series.dropna()
    if len(clean) <= lookback:
        return 0.0, 0.001, bull_reason, bear_reason
    base = float(clean.iloc[-lookback - 1])
    latest = float(clean.iloc[-1])
    return ((latest / base - 1) if base else 0.0), 0.001, bull_reason, bear_reason


def _return_signal(df: pd.DataFrame, days: int) -> tuple[float, float, str, str]:
    if len(df) <= days:
        return 0.0, 0.002, f"{days}日动量向上", f"{days}日动量向下"
    base = float(df["close"].iloc[-days - 1])
    value = (_close(df) / base - 1) if base else 0.0
    return value, 0.002, f"{days}日动量向上", f"{days}日动量向下"


def _higher_low_high(df: pd.DataFrame) -> tuple[float, float, str, str]:
    if len(df) < 40:
        return 0.0, 0.004, "近期高低点抬升", "近期高低点下移"
    recent_high = float(df["high"].tail(20).max())
    prior_high = float(df["high"].iloc[-40:-20].max())
    recent_low = float(df["low"].tail(20).min())
    prior_low = float(df["low"].iloc[-40:-20].min())
    value = ((recent_high / prior_high - 1) if prior_high else 0) + ((recent_low / prior_low - 1) if prior_low else 0)
    return value, 0.004, "近期高低点抬升", "近期高低点下移"


def _near_high(df: pd.DataFrame, days: int) -> tuple[float, float, str, str]:
    high = float(df["high"].tail(days).max() or 0)
    low = float(df["low"].tail(days).min() or 0)
    if high <= low:
        return 0.0, 0.18, "价格处于区间强势区", "价格处于区间弱势区"
    return ((_close(df) - low) / (high - low) - 0.5), 0.18, "价格处于区间强势区", "价格处于区间弱势区"


def _breakout(df: pd.DataFrame, days: int) -> tuple[float, float, str, str]:
    if len(df) <= days:
        return 0.0, 0.5, "收盘突破近10日高点", "跌破近10日低点"
    prior_high = float(df["high"].iloc[-days - 1 : -1].max())
    prior_low = float(df["low"].iloc[-days - 1 : -1].min())
    close = _close(df)
    if close >= prior_high:
        return 1.0, 0.5, "收盘突破近10日高点", "跌破近10日低点"
    if close <= prior_low:
        return -1.0, 0.5, "收盘突破近10日高点", "跌破近10日低点"
    return 0.0, 0.5, "收盘突破近10日高点", "跌破近10日低点"


def _rsi_signal(df: pd.DataFrame) -> tuple[float, float, str, str]:
    delta = df["close"].diff()
    gains = delta.clip(lower=0).rolling(14, min_periods=5).mean()
    losses = (-delta.clip(upper=0)).rolling(14, min_periods=5).mean()
    rs = gains / losses.replace(0, pd.NA)
    rsi = float((100 - (100 / (1 + rs))).fillna(50).iloc[-1])
    if 45 <= rsi <= 82 and _close(df) >= _ma(df, 20):
        return 1.0, 0.5, f"RSI {rsi:.1f} 处于进攻健康区", f"RSI {rsi:.1f} 偏弱"
    if rsi < 42 or (rsi > 82 and _close(df) < _ma(df, 5)):
        return -1.0, 0.5, f"RSI {rsi:.1f} 处于进攻健康区", f"RSI {rsi:.1f} 偏弱或超买回落"
    return 0.0, 0.5, f"RSI {rsi:.1f} 处于进攻健康区", f"RSI {rsi:.1f} 偏弱"


def _macd(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema12 = df["close"].ewm(span=12, adjust=False).mean()
    ema26 = df["close"].ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    return dif, dea, dif - dea


def _macd_cross(df: pd.DataFrame) -> tuple[float, float, str, str]:
    dif, dea, _ = _macd(df)
    return float(dif.iloc[-1] - dea.iloc[-1]), max(abs(_close(df)) * 0.0002, 0.001), "MACD 快线强于慢线", "MACD 快线弱于慢线"


def _macd_hist(df: pd.DataFrame) -> tuple[float, float, str, str]:
    _, _, hist = _macd(df)
    return float(hist.iloc[-1]), max(abs(_close(df)) * 0.0001, 0.001), "MACD 柱线为正", "MACD 柱线为负"


def _acceleration(df: pd.DataFrame) -> tuple[float, float, str, str]:
    if len(df) < 20:
        return 0.0, 0.002, "短期动量正在加速", "短期动量正在衰减"
    return _return_signal(df, 5)[0] - _return_signal(df, 20)[0] / 4, 0.002, "短期动量正在加速", "短期动量正在衰减"


def _volume_spread(df: pd.DataFrame) -> tuple[float, float, str, str]:
    avg = float(df["volume"].tail(20).mean() or 0)
    latest = float(df["volume"].iloc[-1] or 0)
    return ((latest / avg - 1) if avg else 0.0), 0.05, "成交量高于20日均量", "成交量低于20日均量"


def _volume_trend(df: pd.DataFrame) -> tuple[float, float, str, str]:
    if len(df) < 20:
        return 0.0, 0.03, "近期成交量趋势抬升", "近期成交量趋势下降"
    recent = float(df["volume"].tail(10).mean() or 0)
    prior = float(df["volume"].iloc[-20:-10].mean() or 0)
    return ((recent / prior - 1) if prior else 0.0), 0.03, "近期成交量趋势抬升", "近期成交量趋势下降"


def _price_volume_confirm(df: pd.DataFrame) -> tuple[float, float, str, str]:
    price_change = float(df["close"].pct_change().fillna(0).tail(5).mean() or 0)
    volume_change = float(df["volume"].pct_change().replace([float("inf"), float("-inf")], 0).fillna(0).tail(5).mean() or 0)
    return price_change + volume_change * 0.2, 0.001, "价涨且量能确认", "价跌且量能偏弱"


def _amount_trend(df: pd.DataFrame) -> tuple[float, float, str, str]:
    amount = df["amount"]
    if float(amount.sum()) <= 0:
        amount = df["close"] * df["volume"]
    recent = float(amount.tail(10).mean() or 0)
    prior = float(amount.iloc[-20:-10].mean() or 0) if len(amount) >= 20 else recent
    return ((recent / prior - 1) if prior else 0.0), 0.03, "成交额趋势抬升", "成交额趋势下降"


def _volume_direction(df: pd.DataFrame) -> tuple[float, float, str, str]:
    ret = float(df["close"].pct_change().iloc[-1] or 0)
    vol_ratio = _volume_spread(df)[0]
    return ret * (1 + max(vol_ratio, 0)), 0.002, "上涨日得到量能配合", "下跌日量能放大"


def _boll_position(df: pd.DataFrame) -> tuple[float, float, str, str]:
    ma20 = _ma(df, 20)
    std = float(df["close"].tail(20).std() or 0)
    if std == 0:
        return 0.0, 0.08, "价格位于布林中轨上方", "价格位于布林中轨下方"
    return (_close(df) - ma20) / (2 * std), 0.08, "价格位于布林中轨上方", "价格位于布林中轨下方"


def _drawdown_signal(df: pd.DataFrame) -> tuple[float, float, str, str]:
    high = float(df["high"].tail(60).max() or 0)
    drawdown = (_close(df) / high - 1) if high else 0.0
    if drawdown > -0.08:
        return 1.0, 0.5, f"距60日高点回撤 {drawdown:.2%}，趋势仍有韧性", "回撤压力较大"
    if drawdown < -0.18:
        return -1.0, 0.5, "回撤控制良好", f"距60日高点回撤 {drawdown:.2%}，压力较大"
    return 0.0, 0.5, "回撤控制良好", "回撤压力较大"


def _volatility_quality(df: pd.DataFrame) -> tuple[float, float, str, str]:
    ret = df["close"].pct_change().dropna()
    if ret.empty:
        return 0.0, 0.08, "上涨波动质量较好", "下跌波动质量偏弱"
    recent = float(ret.tail(20).mean() or 0)
    vol = float(ret.tail(20).std() or 0)
    return (recent / vol if vol else 0.0), 0.08, "上涨波动质量较好", "下跌波动质量偏弱"


def _vwap_signal(df: pd.DataFrame) -> tuple[float, float, str, str]:
    recent = df.tail(20)
    volume = float(recent["volume"].sum() or 0)
    vwap = float((recent["close"] * recent["volume"]).sum() / volume) if volume else _ma(df, 20)
    return _spread_value(_close(df), vwap, "价格站上近20日成交均价", "价格跌破近20日成交均价")


def _streak_signal(df: pd.DataFrame, days: int) -> tuple[float, float, str, str]:
    ret = df["close"].pct_change().tail(days)
    return float((ret > 0).sum() - (ret < 0).sum()), days - 1.5, f"近{days}日上涨连续性较强", f"近{days}日下跌连续性较强"


def _win_rate_signal(df: pd.DataFrame, days: int) -> tuple[float, float, str, str]:
    ret = df["close"].pct_change().tail(days)
    win_rate = float((ret > 0).mean() if len(ret) else 0)
    return win_rate - 0.5, 0.18, f"近{days}日上涨天数占优", f"近{days}日下跌天数占优"


def _composite_signal(df: pd.DataFrame) -> tuple[float, float, str, str]:
    value = 0.0
    value += 1 if _close(df) > _ma(df, 20) else -1
    value += 1 if _ma(df, 20) > _ma(df, 60) else -1
    value += 1 if _return_signal(df, 20)[0] > 0 else -1
    value += 1 if _macd_hist(df)[0] > 0 else -1
    return value, 1.5, "趋势、动量、MACD 多数共振", "趋势、动量、MACD 多数转弱"
