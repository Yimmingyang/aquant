from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import Signal, SignalType


ADVANCED_STRATEGY_SPECS = [
    ("AShareAggressiveMultiFactorV1", "进攻型多因子", "动量、趋势、成交量和低波动的可用因子组合"),
    ("AShareMomentumRotationV1", "中期动量轮动", "20/60/120日动量与均线趋势"),
    ("AShareGrowthQualityV1", "成长质量", "趋势质量、盈利代理和波动控制；缺少财务字段时降级"),
    ("AShareEarningsRevisionV1", "盈利改善", "盈利修正字段缺失时使用可审计的价格/成交量代理"),
    ("AShareValueQualityV1", "低估值质量", "估值字段缺失时不强行买入，保留现金"),
    ("AShareSmallCapMomentumV1", "小盘动量增强", "中小盘动量与流动性过滤"),
    ("AShareDividendLowVolV1", "红利低波", "低波动、回撤和趋势质量；股息字段缺失时降级"),
    ("AShareIndustryRotationV1", "行业轮动", "行业字段缺失时不虚构行业相对强弱"),
    ("AShareETFTrendRotationV1", "ETF趋势轮动", "指数/ETF的20/60/120日趋势轮动"),
    ("AShareMarketRegimeAllocationV1", "市场状态配置", "根据市场趋势状态决定风险资产是否持有"),
]

ADVANCED_STRATEGY_DISPLAY_NAMES = {
    key: display for key, display, _ in ADVANCED_STRATEGY_SPECS
}


def _numeric(frame: pd.DataFrame, column: str, default: float = 0.0) -> pd.Series:
    if column not in frame:
        return pd.Series(default, index=frame.index, dtype=float)
    return pd.to_numeric(frame[column], errors="coerce").fillna(default)


def _score(frame: pd.DataFrame, key: str) -> pd.Series:
    close = _numeric(frame, "close")
    volume = _numeric(frame, "volume")
    ma20 = close.rolling(20, min_periods=20).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    ma120 = close.rolling(120, min_periods=120).mean()
    mom20 = close.pct_change(20)
    mom60 = close.pct_change(60)
    mom120 = close.pct_change(120)
    volume_ratio = volume / volume.rolling(20, min_periods=20).mean().replace(0, pd.NA)
    volatility = close.pct_change().rolling(20, min_periods=20).std()
    drawdown = close / close.rolling(60, min_periods=20).max() - 1
    trend = ((close > ma20).astype(float) + (ma20 > ma60).astype(float) + (ma60 > ma120).astype(float)) / 3
    momentum = mom20.rank(pct=True) * 0.35 + mom60.rank(pct=True) * 0.4 + mom120.rank(pct=True) * 0.25
    low_vol = (1 - volatility.rank(pct=True)).clip(0, 1)
    volume_signal = volume_ratio.clip(0.5, 2.5).sub(0.5).div(2.0).clip(0, 1)
    recovery = (drawdown > -0.12).astype(float)

    if key == "AShareAggressiveMultiFactorV1":
        return momentum * 0.45 + trend * 0.25 + volume_signal * 0.2 + low_vol * 0.1
    if key == "AShareMomentumRotationV1":
        return momentum * 0.65 + trend * 0.25 + volume_signal * 0.1
    if key == "AShareGrowthQualityV1":
        return momentum * 0.35 + trend * 0.35 + low_vol * 0.2 + recovery * 0.1
    if key == "AShareEarningsRevisionV1":
        acceleration = (mom20 - mom60 / 3).rank(pct=True)
        return acceleration * 0.45 + volume_signal * 0.2 + trend * 0.25 + low_vol * 0.1
    if key == "AShareSmallCapMomentumV1":
        return momentum * 0.55 + trend * 0.25 + volume_signal * 0.2
    if key == "AShareDividendLowVolV1":
        return low_vol * 0.5 + recovery * 0.2 + trend * 0.2 + mom60.rank(pct=True) * 0.1
    if key == "AShareETFTrendRotationV1":
        return momentum * 0.4 + trend * 0.45 + volume_signal * 0.15
    if key == "AShareMarketRegimeAllocationV1":
        return trend * 0.6 + recovery * 0.2 + low_vol * 0.2
    return pd.Series(0.0, index=frame.index)


@dataclass(frozen=True)
class AdvancedAShareStrategy:
    key: str
    target_weight: float = 0.05
    name: str = ""

    def position_series(self, bars: pd.DataFrame) -> pd.Series:
        ordered = bars.sort_values("trade_date").copy()
        if len(ordered) < 60:
            return pd.Series(0.0, index=ordered.index, dtype=float)
        score = _score(ordered, self.key).fillna(0.0)
        position = pd.Series(pd.NA, index=ordered.index, dtype="Float64")
        position.loc[score >= 0.62] = 1.0
        position.loc[score <= 0.42] = 0.0
        return position.ffill().fillna(0.0).astype(float)

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        signals: list[Signal] = []
        for symbol, frame in bars.groupby("symbol"):
            position = self.position_series(frame)
            if len(position) < 2 or self.key in {"AShareValueQualityV1", "AShareIndustryRotationV1"}:
                continue
            previous, current = float(position.iloc[-2]), float(position.iloc[-1])
            degraded = self.key in {"AShareGrowthQualityV1", "AShareEarningsRevisionV1", "AShareDividendLowVolV1"}
            suffix = "；财务/股息字段缺失，已按可用因子降级" if degraded else ""
            if previous == 0 and current == 1:
                signals.append(Signal(str(symbol), SignalType.ENTER, self.target_weight, f"{self.key} 达到进场阈值{suffix}"))
            elif previous == 1 and current == 0:
                signals.append(Signal(str(symbol), SignalType.EXIT, 0.0, f"{self.key} 分数跌破退出阈值"))
        return signals


def build_advanced_strategy(name: str, target_weight: float = 0.05) -> AdvancedAShareStrategy:
    name = next((key for key, display, _ in ADVANCED_STRATEGY_SPECS if display == name), name)
    if name not in {key for key, _, _ in ADVANCED_STRATEGY_SPECS}:
        raise ValueError(f"unknown advanced strategy: {name}")
    return AdvancedAShareStrategy(key=name, target_weight=target_weight, name=ADVANCED_STRATEGY_DISPLAY_NAMES[name])
