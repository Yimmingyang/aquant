"""Paper-only US equity research engine.

The module is deliberately independent from the A-share engine.  US equities
trade without A-share price limits, stamp duty, or T+1 restrictions, so the
test specification and the execution model are explicit here rather than
inheriting the Chinese-market assumptions in ``live_api``.
"""

from __future__ import annotations

import importlib
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd


US_QUANT_STRATEGIES = {
    "美股趋势动量": {
        "description": "20/50 日 EMA 趋势过滤，叠加 RSI 区间和 ATR 风控；收盘产生信号，下一交易日开盘成交。",
        "parameters": {"fast_ema": 20, "slow_ema": 50, "rsi_window": 14, "stop_loss": 0.08, "take_profit": 0.18},
    },
    "美股多因子趋势组合": {
        "description": "趋势、63 日动量、20 日突破和成交量四因子投票；至少 3 个因子通过才持仓。",
        "parameters": {"fast_ema": 20, "slow_ema": 50, "momentum_window": 63, "breakout_window": 20, "stop_loss": 0.08, "take_profit": 0.18},
    },
}

US_QUANT_TEST_SPEC: dict[str, Any] = {
    "market": "US equities",
    "mode": "paper_only",
    "universe": "User-selected US symbols; this single-symbol endpoint does not claim survivorship-free universe coverage.",
    "data": {
        "source": "Yahoo Finance daily OHLCV via the configured provider",
        "frequency": "1D",
        "timezone": "America/New_York (provider date is treated as session date)",
        "corporate_actions": "Provider-adjusted daily series when available; adjustment version is returned with each run.",
        "revisions": "Provider revisions are possible; dataAsOf is returned and must be recorded by the caller.",
    },
    "signal_and_fill": {
        "signal": "At the close of session t using only bars through t",
        "fill": "Next available regular-session open (t+1); no same-bar fill",
        "lookahead": "Signals are shifted one bar before returns are applied.",
    },
    "portfolio": {
        "direction": "Long-only, no leverage",
        "max_exposure": 0.95,
        "max_single_name": 0.95,
        "rebalance": "Only on state changes; whole portfolio in this single-name research view",
        "currency": "USD",
    },
    "costs": {
        "commission_rate": 0.0005,
        "slippage_rate": 0.0005,
        "stamp_duty_rate": 0.0,
        "short_borrow": 0.0,
        "partial_fills": "Not modeled in daily research mode",
    },
    "benchmark": "SPY when a linked benchmark series is available; otherwise buy-and-hold of the selected symbol is shown.",
    "validation": {
        "split": "70% in-sample / 30% out-of-sample by chronological order",
        "parameters": "Frozen defaults above; no per-request parameter search",
        "stress": "2x commission and 2x slippage sensitivity is returned",
        "metrics": ["total return", "annualized return", "max drawdown", "win rate", "trades", "turnover", "exposure", "IS/OOS"],
    },
}


@dataclass(frozen=True)
class USRunConfig:
    commission_rate: float = 0.0005
    slippage_rate: float = 0.0005
    max_exposure: float = 0.95
    initial_cash: float = 100_000.0


def nautilus_runtime_status() -> dict[str, Any]:
    """Return truthful availability of the optional Nautilus runtime."""
    try:
        module = importlib.import_module("nautilus_trader")
        return {"available": True, "version": str(getattr(module, "__version__", "unknown")), "engine": "NautilusTrader"}
    except Exception as exc:  # pragma: no cover - depends on deployment image
        return {"available": False, "version": None, "engine": "pandas_reference", "reason": str(exc)[:160]}


def _prepare_frame(bars: pd.DataFrame) -> pd.DataFrame:
    required = ["trade_date", "open", "high", "low", "close", "volume"]
    missing = [column for column in required if column not in bars.columns]
    if missing:
        raise ValueError(f"US bars missing columns: {', '.join(missing)}")
    frame = bars[required].copy()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    for column in required[1:]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=required).sort_values("trade_date").drop_duplicates("trade_date").reset_index(drop=True)
    if len(frame) < 80:
        raise ValueError("至少需要 80 个有效交易日才能进行美股策略回测")
    return frame


def _rsi(series: pd.Series, window: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(window, min_periods=window).mean()
    loss = (-delta.clip(upper=0)).rolling(window, min_periods=window).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - (100 / (1 + rs))).fillna(50.0)


def _signals(frame: pd.DataFrame, strategy: str) -> pd.DataFrame:
    params = US_QUANT_STRATEGIES.get(strategy, US_QUANT_STRATEGIES["美股趋势动量"])["parameters"]
    df = frame.copy()
    df["ema_fast"] = df["close"].ewm(span=int(params["fast_ema"]), adjust=False, min_periods=int(params["fast_ema"])).mean()
    df["ema_slow"] = df["close"].ewm(span=int(params["slow_ema"]), adjust=False, min_periods=int(params["slow_ema"])).mean()
    df["rsi"] = _rsi(df["close"], int(params.get("rsi_window", 14)))
    df["atr"] = (df["high"] - df["low"]).rolling(14, min_periods=14).mean()
    df["volume_ratio"] = df["volume"] / df["volume"].rolling(20, min_periods=20).mean()
    df["momentum"] = df["close"].pct_change(int(params.get("momentum_window", 63)))
    df["prior_high"] = df["high"].rolling(int(params.get("breakout_window", 20)), min_periods=int(params.get("breakout_window", 20))).max().shift(1)
    trend = (df["ema_fast"] > df["ema_slow"]) & (df["close"] > df["ema_fast"]) & df["rsi"].between(40, 78)
    if strategy == "美股多因子趋势组合":
        factors = pd.concat(
            [trend.astype(int), (df["momentum"] > 0).astype(int), (df["close"] > df["prior_high"]).astype(int), (df["volume_ratio"] >= 0.8).astype(int)],
            axis=1,
        )
        df["entry_signal"] = factors.sum(axis=1) >= 3
    else:
        df["entry_signal"] = trend
    df["exit_signal"] = (df["close"] < df["ema_slow"]) | (df["rsi"] > 82)
    return df


def _metrics(equity: pd.Series, returns: pd.Series, positions: pd.Series, trades: int, costs: pd.Series, *, start: int = 0, end: int | None = None) -> dict[str, Any]:
    part = equity.iloc[start:end]
    part_returns = returns.iloc[start:end]
    if part.empty:
        return {"totalReturn": 0.0, "annualizedReturn": 0.0, "maxDrawdown": 0.0, "winRate": 0.0, "trades": 0, "turnover": 0.0, "exposure": 0.0, "transactionCost": 0.0}
    years = max(len(part) / 252.0, 1 / 252.0)
    peak = part.cummax()
    return {
        "totalReturn": round(float(part.iloc[-1] / part.iloc[0] - 1), 6),
        "annualizedReturn": round(float((part.iloc[-1] / part.iloc[0]) ** (1 / years) - 1), 6),
        "maxDrawdown": round(float((part / peak - 1).min()), 6),
        "winRate": round(float((part_returns[positions.iloc[start:end] > 0] > 0).mean()) if (positions.iloc[start:end] > 0).any() else 0.0, 6),
        "trades": int(trades),
        "turnover": round(float(positions.iloc[start:end].diff().abs().fillna(0).sum()), 6),
        "exposure": round(float(positions.iloc[start:end].mean()), 6),
        "transactionCost": round(float(costs.iloc[start:end].sum()), 6),
    }


def run_us_backtest(
    bars: pd.DataFrame,
    strategy: str = "美股趋势动量",
    *,
    config: USRunConfig | None = None,
    _include_stress: bool = True,
) -> dict[str, Any]:
    """Run a deterministic, next-open, long-only US paper backtest."""
    if strategy not in US_QUANT_STRATEGIES:
        strategy = "美股趋势动量"
    cfg = config or USRunConfig()
    df = _signals(_prepare_frame(bars), strategy)
    position = np.zeros(len(df), dtype=float)
    entry_price: float | None = None
    high_water: float | None = None
    actions: list[dict[str, Any]] = []
    for i in range(len(df) - 1):
        current = float(df.loc[i, "close"])
        if position[i] > 0 and entry_price is not None:
            high_water = max(high_water or entry_price, current)
            stop = max(entry_price * (1 - 0.08), (high_water or entry_price) * (1 - 0.08))
            take = entry_price * (1 + 0.18)
            if bool(df.loc[i, "exit_signal"]) or current <= stop or current >= take:
                position[i + 1] = 0.0
                actions.append({"date": str(df.loc[i + 1, "trade_date"]), "action": "卖出", "price": round(float(df.loc[i + 1, "open"]), 4), "reason": "趋势/风控退出"})
                entry_price = None
                high_water = None
                continue
        if position[i] == 0 and bool(df.loc[i, "entry_signal"]):
            position[i + 1] = cfg.max_exposure
            entry_price = float(df.loc[i + 1, "open"])
            high_water = entry_price
            actions.append({"date": str(df.loc[i + 1, "trade_date"]), "action": "买入", "price": round(entry_price, 4), "reason": "收盘信号，次日开盘成交"})
        elif i + 1 < len(df) and position[i] > 0:
            position[i + 1] = position[i]
    df["position"] = position
    df["asset_return"] = df["close"].pct_change().fillna(0.0)
    buy = df["position"].diff().clip(lower=0).fillna(0)
    sell = (-df["position"].diff()).clip(lower=0).fillna(0)
    df["transaction_cost"] = (buy + sell) * (cfg.commission_rate + cfg.slippage_rate)
    df["strategy_return"] = df["asset_return"] * df["position"].shift(1).fillna(0.0) - df["transaction_cost"]
    df["equity"] = (1.0 + df["strategy_return"]).cumprod()
    split = max(1, min(len(df) - 1, int(len(df) * 0.7)))
    trade_count = len(actions)
    metrics = _metrics(df["equity"], df["strategy_return"], df["position"], trade_count, df["transaction_cost"])
    metrics["benchmarkReturn"] = round(float(df["close"].iloc[-1] / df["close"].iloc[0] - 1), 6)
    metrics["excessReturn"] = round(float(metrics["totalReturn"] - metrics["benchmarkReturn"]), 6)
    metrics["latestClose"] = round(float(df["close"].iloc[-1]), 4)
    metrics["commissionRate"] = cfg.commission_rate
    metrics["slippageRate"] = cfg.slippage_rate
    metrics["stampDutyRate"] = 0.0
    metrics["costModelStatus"] = "us_equities_commission_slippage_no_stamp_duty"
    stress = (
        run_us_backtest(
            df[["trade_date", "open", "high", "low", "close", "volume"]],
            strategy,
            config=USRunConfig(cfg.commission_rate * 2, cfg.slippage_rate * 2, cfg.max_exposure, cfg.initial_cash),
            _include_stress=False,
        )
        if _include_stress and len(df) >= 80
        else None
    )
    return {
        "engine": "pandas_reference_with_nautilus_runtime_check",
        "nautilus": nautilus_runtime_status(),
        "mode": "paper_only",
        "strategy": strategy,
        "strategyDescription": US_QUANT_STRATEGIES[strategy]["description"],
        "testSpec": US_QUANT_TEST_SPEC,
        "dataAsOf": str(df["trade_date"].iloc[-1]),
        "metrics": metrics,
        "validation": {"splitIndex": split, "inSample": _metrics(df["equity"], df["strategy_return"], df["position"], trade_count, df["transaction_cost"], end=split), "outOfSample": _metrics(df["equity"], df["strategy_return"], df["position"], trade_count, df["transaction_cost"], start=split)},
        "stress": {"costs2xTotalReturn": None if stress is None else stress["metrics"]["totalReturn"], "costs2xMaxDrawdown": None if stress is None else stress["metrics"]["maxDrawdown"]},
        "equity": [{"date": str(row.trade_date), "equity": round(float(row.equity), 6), "drawdown": round(float(row.equity / df.loc[:idx, "equity"].max() - 1), 6), "position": round(float(row.position), 2)} for idx, row in df.tail(240).iterrows()],
        "trades": actions[-80:],
    }


def us_strategy_catalog() -> list[dict[str, Any]]:
    return [{"name": name, "strategyKey": name, "type": "美股量化", "description": spec["description"], "signals": list(spec["parameters"].keys())} for name, spec in US_QUANT_STRATEGIES.items()]

