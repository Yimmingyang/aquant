from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Alert:
    symbol: str
    level: str
    message: str


def portfolio_summary(holdings: pd.DataFrame, latest_prices: dict[str, float]) -> pd.DataFrame:
    if holdings.empty:
        return pd.DataFrame(
            columns=[
                "symbol",
                "name",
                "cost_price",
                "quantity",
                "last_price",
                "market_value",
                "pnl",
                "pnl_pct",
                "weight",
                "take_profit_price",
                "stop_loss_price",
                "risk_score",
            ]
        )
    df = holdings.copy()
    df["last_price"] = df["symbol"].map(latest_prices).fillna(df["cost_price"])
    df["market_value"] = df["quantity"] * df["last_price"]
    df["cost_value"] = df["quantity"] * df["cost_price"]
    df["pnl"] = df["market_value"] - df["cost_value"]
    df["pnl_pct"] = df["pnl"] / df["cost_value"].replace(0, pd.NA)
    total_value = float(df["market_value"].sum()) or 1.0
    df["weight"] = df["market_value"] / total_value
    df["risk_score"] = df.apply(holding_risk_score, axis=1)
    return df


def _safe_float(value: object, default: float = 0.0) -> float:
    if value is None or pd.isna(value):
        return default
    return float(value)


def _safe_int(value: object, default: int = 0) -> int:
    if value is None or pd.isna(value):
        return default
    return int(float(value))


def holding_risk_score(row: pd.Series) -> int:
    score = 10.0
    weight = _safe_float(row.get("weight"))
    pnl_pct = _safe_float(row.get("pnl_pct"))
    last_price = _safe_float(row.get("last_price"))
    take_profit = _optional_float(row.get("take_profit_price"))
    stop_loss = _optional_float(row.get("stop_loss_price"))

    score += min(max(weight, 0) * 55, 40)

    if pnl_pct < 0:
        score += min(abs(pnl_pct) * 95, 35)
    elif pnl_pct > 0.2:
        score += min((pnl_pct - 0.2) * 35, 10)

    if stop_loss is not None and last_price:
        if last_price <= stop_loss:
            score += 18
        elif last_price <= stop_loss * 1.03:
            score += 10
    if take_profit is not None and last_price:
        if last_price >= take_profit:
            score += 8
        elif last_price >= take_profit * 0.98:
            score += 5
    return min(max(round(score), 0), 100)


def build_alerts(summary: pd.DataFrame) -> list[Alert]:
    alerts: list[Alert] = []
    for _, row in summary.iterrows():
        symbol = str(row["symbol"])
        name = str(row.get("name", symbol))
        last_price = _safe_float(row.get("last_price"))
        take_profit = _optional_float(row.get("take_profit_price"))
        stop_loss = _optional_float(row.get("stop_loss_price"))
        risk_score = _safe_int(row.get("risk_score"))
        if take_profit is not None and last_price >= take_profit * 0.98:
            alerts.append(Alert(symbol, "止盈观察", f"{name} 接近止盈价 {float(take_profit):.2f}"))
        if stop_loss is not None and last_price <= stop_loss * 1.03:
            alerts.append(Alert(symbol, "止损观察", f"{name} 接近止损价 {float(stop_loss):.2f}"))
        if risk_score >= 70:
            alerts.append(Alert(symbol, "高风险", f"{name} 风险评分 {risk_score}，建议复盘仓位和止损线"))
    return alerts


def holding_strategy_advice(summary: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "股票代码",
        "股票名称",
        "当前价",
        "成本价",
        "持仓股数",
        "浮动盈亏",
        "盈亏比例",
        "仓位占比",
        "风险评分",
        "趋势状态",
        "保守建议",
        "保守原因",
        "进攻建议",
        "进攻原因",
    ]
    if summary.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, object]] = []
    for _, row in summary.iterrows():
        pnl_pct = _safe_float(row.get("pnl_pct"))
        weight = _safe_float(row.get("weight"))
        risk_score = _safe_int(row.get("risk_score"))
        last_price = _safe_float(row.get("last_price"))
        cost_price = _safe_float(row.get("cost_price"))
        ma5 = _optional_float(row.get("ma5"))
        ma20 = _optional_float(row.get("ma20"))
        rsi = _optional_float(row.get("rsi"))
        volume_ratio = _optional_float(row.get("volume_ratio"))
        take_profit = _optional_float(row.get("take_profit_price"))
        stop_loss = _optional_float(row.get("stop_loss_price"))

        trend_state = _holding_trend_state(last_price, ma5, ma20, rsi, volume_ratio)
        conservative, conservative_reason = _conservative_holding_advice(
            pnl_pct,
            weight,
            risk_score,
            last_price,
            ma20,
            take_profit,
            stop_loss,
        )
        aggressive, aggressive_reason = _aggressive_holding_advice(
            pnl_pct,
            weight,
            risk_score,
            last_price,
            ma5,
            ma20,
            rsi,
            volume_ratio,
        )

        rows.append(
            {
                "股票代码": str(row["symbol"]),
                "股票名称": str(row.get("name", row["symbol"])),
                "当前价": f"{last_price:.2f}",
                "成本价": f"{cost_price:.2f}",
                "持仓股数": f"{_safe_int(row.get('quantity')):,}",
                "浮动盈亏": f"{_safe_float(row.get('pnl')):+,.0f}",
                "盈亏比例": "-" if pd.isna(pnl_pct) else f"{pnl_pct:+.2%}",
                "仓位占比": f"{weight:.2%}",
                "风险评分": str(risk_score),
                "趋势状态": trend_state,
                "保守建议": conservative,
                "保守原因": conservative_reason,
                "进攻建议": aggressive,
                "进攻原因": aggressive_reason,
            }
        )
    return pd.DataFrame(rows, columns=columns)


def _optional_float(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _holding_trend_state(
    last_price: float,
    ma5: float | None,
    ma20: float | None,
    rsi: float | None,
    volume_ratio: float | None,
) -> str:
    if ma5 is not None and ma20 is not None:
        if last_price >= ma5 >= ma20:
            base = "强势多头"
        elif ma5 >= ma20 and last_price < ma5:
            base = "多头回踩"
        elif last_price >= ma5 and ma5 < ma20:
            base = "低位修复"
        else:
            base = "弱势整理"
    else:
        base = "趋势数据不足"
    details: list[str] = []
    if rsi is not None:
        if rsi <= 35:
            details.append("RSI低位")
        elif rsi >= 70:
            details.append("RSI高位")
        else:
            details.append("RSI健康")
    if volume_ratio is not None:
        details.append("量能放大" if volume_ratio >= 1.5 else "量能一般")
    return f"{base}｜{'、'.join(details)}" if details else base


def _conservative_holding_advice(
    pnl_pct: float,
    weight: float,
    risk_score: int,
    last_price: float,
    ma20: float | None,
    take_profit: float | None,
    stop_loss: float | None,
) -> tuple[str, str]:
    if stop_loss is not None and last_price <= stop_loss * 1.03:
        return "止损预警", f"现价接近或跌破止损价 {stop_loss:.2f}，当前亏损 {pnl_pct:.2%}，先保护本金。"
    if risk_score >= 70 or pnl_pct <= -0.25:
        return "止损预警", f"亏损 {pnl_pct:.2%}，风险评分 {risk_score}，不宜继续放大风险。"
    if weight >= 0.5:
        return "减仓观察", f"仓位占比 {weight:.2%} 偏高，先降低单票集中度。"
    if take_profit is not None and last_price >= take_profit * 0.98:
        return "止盈保护", f"现价接近止盈价 {take_profit:.2f}，优先锁定已有利润。"
    if ma20 is not None and last_price < ma20 and pnl_pct < -0.08:
        return "减仓观察", f"现价跌破 MA20 且亏损 {pnl_pct:.2%}，趋势未修复。"
    return "控仓持有", f"当前风险评分 {risk_score}，仓位 {weight:.2%}，保守策略先控制仓位。"


def _aggressive_holding_advice(
    pnl_pct: float,
    weight: float,
    risk_score: int,
    last_price: float,
    ma5: float | None,
    ma20: float | None,
    rsi: float | None,
    volume_ratio: float | None,
) -> tuple[str, str]:
    if risk_score >= 70 or weight >= 0.6 or pnl_pct <= -0.25:
        return "禁止补仓", f"盈亏 {pnl_pct:+.2%}，仓位 {weight:.2%}，风险评分 {risk_score}，先等风险释放。"
    trend_repair = ma5 is not None and ma20 is not None and last_price >= ma5 and ma5 >= ma20
    pullback_repair = ma5 is not None and ma20 is not None and last_price >= ma20 and ma5 >= ma20
    low_repair = rsi is not None and 35 <= rsi <= 60
    volume_ok = volume_ratio is not None and volume_ratio >= 1.5
    if (trend_repair or pullback_repair) and volume_ok:
        return "小仓试探", f"价格处于均线修复区且量能放大，量能约 {volume_ratio:.2f}，可用小仓验证。"
    if trend_repair:
        return "等待放量确认", "趋势已经修复，但量能没有明显放大。"
    if low_repair and pnl_pct > -0.18:
        return "低吸观察", f"RSI {rsi:.1f} 处于修复区，等待站上关键均线。"
    return "等待确认", "尚未同时满足趋势修复、量能放大和风险可控。"
