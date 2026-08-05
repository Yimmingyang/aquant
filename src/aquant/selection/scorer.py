from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.reporting.metrics import summarize_returns


@dataclass(frozen=True)
class SelectionBacktestResult:
    equity_curve: pd.DataFrame
    metrics: dict[str, float]


def _ordered_bars(bars: pd.DataFrame) -> pd.DataFrame:
    required = {"symbol", "trade_date", "close", "high", "low", "volume"}
    missing = required.difference(bars.columns)
    if missing:
        raise ValueError(f"bars missing required columns: {sorted(missing)}")
    df = bars.sort_values("trade_date").dropna(subset=["close"]).copy()
    return df.reset_index(drop=True)


def _rsi(close: pd.Series, window: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(window).mean()
    loss = (-delta.clip(upper=0)).rolling(window).mean()
    rs = gain / loss.replace(0, pd.NA)
    value = 100 - (100 / (1 + rs))
    latest = value.dropna()
    if latest.empty:
        return 50.0
    return float(latest.iloc[-1])


def _drawdown(close: pd.Series) -> float:
    running_max = close.cummax()
    return float((close / running_max - 1).min())


def _score_symbol(symbol: str, bars: pd.DataFrame) -> dict[str, object]:
    df = _ordered_bars(bars)
    if len(df) < 40:
        return {
            "symbol": symbol,
            "score": 0.0,
            "latest_close": float(df["close"].iloc[-1]) if not df.empty else 0.0,
            "momentum_20d": 0.0,
            "drawdown": 0.0,
            "rsi": 50.0,
            "reasons": "数据不足",
            "risk_tags": "样本少",
        }

    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce").fillna(0)
    latest_close = float(close.iloc[-1])
    ma5 = float(close.rolling(5).mean().iloc[-1])
    ma20 = float(close.rolling(20).mean().iloc[-1])
    ma60 = float(close.rolling(60).mean().iloc[-1]) if len(df) >= 60 else ma20
    momentum_20d = float(latest_close / close.iloc[-21] - 1) if len(df) >= 21 else 0.0
    momentum_60d = float(latest_close / close.iloc[-61] - 1) if len(df) >= 61 else momentum_20d
    prior_high = float(high.iloc[-61:-1].max()) if len(df) >= 61 else float(high.iloc[:-1].max())
    breakout_gap = latest_close / prior_high - 1 if prior_high else 0.0
    volume_ratio = float(volume.tail(5).mean() / volume.tail(20).mean()) if volume.tail(20).mean() else 1.0
    rsi = _rsi(close)
    drawdown = _drawdown(close.tail(60))

    score = 50.0
    reasons: list[str] = []
    risk_tags: list[str] = []

    if ma5 > ma20 > ma60:
        score += 18
        reasons.append("趋势多头")
    elif ma5 > ma20:
        score += 10
        reasons.append("短线趋势转强")
    else:
        score -= 10
        risk_tags.append("均线偏弱")

    if momentum_20d > 0.08:
        score += 14
        reasons.append("20日动量强")
    elif momentum_20d > 0.03:
        score += 8
        reasons.append("20日动量温和")
    elif momentum_20d < -0.04:
        score -= 10
        risk_tags.append("短线走弱")

    if breakout_gap >= 0:
        score += 12
        reasons.append("接近或突破阶段高点")
    elif breakout_gap > -0.03:
        score += 7
        reasons.append("临近突破位")

    if 1.05 <= volume_ratio <= 2.6:
        score += 12
        reasons.append("温和放量")
    elif volume_ratio > 2.6:
        score += 4
        risk_tags.append("量能过热")
    elif volume_ratio < 0.75:
        score -= 5
        risk_tags.append("量能不足")

    if 45 <= rsi <= 72:
        score += 8
        reasons.append("RSI健康")
    elif rsi > 82:
        score -= 12
        risk_tags.append("RSI过热")
    elif rsi < 35:
        score -= 5
        risk_tags.append("弱势超卖")

    if drawdown > -0.12:
        score += 8
        reasons.append("回撤可控")
    elif drawdown < -0.25:
        score -= 12
        risk_tags.append("回撤较深")

    return {
        "symbol": symbol,
        "score": round(max(0.0, min(100.0, score)), 2),
        "latest_close": round(latest_close, 3),
        "momentum_20d": round(momentum_20d, 6),
        "drawdown": round(drawdown, 6),
        "rsi": round(rsi, 2),
        "reasons": "、".join(reasons) if reasons else "信号一般",
        "risk_tags": "、".join(risk_tags) if risk_tags else "无明显技术风险",
    }


def rank_stock_candidates(bars_by_symbol: dict[str, pd.DataFrame], top_n: int = 10) -> pd.DataFrame:
    rows = [_score_symbol(symbol, bars) for symbol, bars in bars_by_symbol.items() if bars is not None and not bars.empty]
    result = pd.DataFrame(
        rows,
        columns=["symbol", "score", "latest_close", "momentum_20d", "drawdown", "rsi", "reasons", "risk_tags"],
    )
    if result.empty:
        return result
    return result.sort_values(["score", "momentum_20d"], ascending=[False, False]).head(top_n).reset_index(drop=True)


def backtest_top_selection(
    bars_by_symbol: dict[str, pd.DataFrame],
    selected_symbols: list[str],
    initial_capital: float = 100000.0,
) -> SelectionBacktestResult:
    series_by_symbol: list[pd.Series] = []
    for symbol in selected_symbols:
        bars = bars_by_symbol.get(symbol)
        if bars is None or bars.empty:
            continue
        df = _ordered_bars(bars)
        close = pd.to_numeric(df["close"], errors="coerce")
        normalized = close / close.iloc[0]
        normalized.index = pd.to_datetime(df["trade_date"])
        series_by_symbol.append(normalized.rename(symbol))

    if not series_by_symbol:
        curve = pd.DataFrame(columns=["trade_date", "equity"])
        return SelectionBacktestResult(curve, summarize_returns(pd.Series(dtype=float)))

    aligned = pd.concat(series_by_symbol, axis=1).dropna(how="all").ffill().dropna()
    equity = aligned.mean(axis=1) * initial_capital
    curve = pd.DataFrame({"trade_date": equity.index.date, "equity": equity.round(2).to_numpy()})
    return SelectionBacktestResult(curve, summarize_returns(equity))
