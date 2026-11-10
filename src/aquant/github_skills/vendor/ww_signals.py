# Adapted from wwumit/skills-stock; MIT; Copyright (c) 2026 Wei Wu; see accompanying license and modifications.
import math

def compute_sma(prices, period):
    if len(prices) < period:
        return None
    return sum(prices[-period:]) / period

def compute_std(prices, period):
    """标准差。"""
    if len(prices) < period:
        return None
    mean = sum(prices[-period:]) / period
    variance = sum((p - mean) ** 2 for p in prices[-period:]) / period
    return math.sqrt(variance)

def compute_rsi(prices, period=14):
    if len(prices) < period + 1:
        return None
    gains, losses = [], []
    for i in range(-period, 0):
        diff = prices[i] - prices[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 50 if avg_gain == 0 else 100
    rs = avg_gain / avg_loss
    return round(100 - 100 / (1 + rs), 1)

def compute_atr(highs, lows, closes, period=14):
    if len(closes) < period + 1:
        return None
    trs = []
    for i in range(-period, 0):
        h = highs[i]; l = lows[i]; pc = closes[i-1]
        tr = max(h-l, abs(h-pc), abs(l-pc))
        trs.append(tr)
    return round(sum(trs) / period, 2)

def compute_ema(prices, period):
    """指数移动平均。"""
    if len(prices) < period:
        return None
    multiplier = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    for p in prices[period:]:
        ema = (p - ema) * multiplier + ema
    return round(ema, 2)

def compute_bollinger(prices, period=20, num_std=2):
    """布林带：中轨(MA20)、上轨/下轨(±2σ)、带宽、%b。"""
    if len(prices) < period:
        return None, None, None, None, None
    ma = compute_sma(prices, period)
    std = compute_std(prices, period)
    if ma is None or std is None:
        return None, None, None, None, None
    upper = round(ma + num_std * std, 2)
    lower = round(ma - num_std * std, 2)
    bandwidth = round((upper - lower) / ma * 100, 2) if ma > 0 else 0
    current = prices[-1]
    b_pct = round((current - lower) / (upper - lower), 3) if (upper - lower) > 0 else 0.5
    return round(ma, 2), upper, lower, bandwidth, b_pct

def find_support_resistance(prices, lookback=20):
    """基于近期高低点识别支撑位和阻力位。"""
    if len(prices) < lookback:
        lookback = len(prices)
    recent = prices[-lookback:]
    high = max(recent)
    low = min(recent)
    # 寻找局部极值
    supports = []
    resistances = []
    for i in range(2, len(recent) - 2):
        if recent[i] < recent[i-1] and recent[i] < recent[i+1]:
            supports.append(recent[i])
        if recent[i] > recent[i-1] and recent[i] > recent[i+1]:
            resistances.append(recent[i])
    # 取最近的局部极值的均值
    s1 = round(sum(supports[-3:]) / len(supports[-3:]), 2) if supports else round(low, 2)
    r1 = round(sum(resistances[-3:]) / len(resistances[-3:]), 2) if resistances else round(high, 2)
    return s1, r1, round(low, 2), round(high, 2)

def compute_composite_score(signals_dict):
    """多信号综合评分（0-100）。"""
    score = 50  # 中性起点
    details = []

    # RSI
    rsi = signals_dict.get("rsi")
    if rsi is not None:
        if rsi < 30:
            score += 15
            details.append("RSI超卖(+15)")
        elif rsi > 70:
            score -= 15
            details.append("RSI超买(-15)")
        elif 30 <= rsi <= 40:
            score += 8
            details.append("RSI偏低(+8)")
        elif 60 <= rsi <= 70:
            score -= 8
            details.append("RSI偏高(-8)")

    # 均线
    ma_signal = signals_dict.get("ma_signal", "")
    if "多头" in ma_signal:
        score += 20
        details.append("多头排列(+20)")
    elif "空头" in ma_signal:
        score -= 20
        details.append("空头排列(-20)")
    elif "偏强" in ma_signal:
        score += 8
        details.append("短线偏强(+8)")
    elif "偏弱" in ma_signal:
        score -= 8
        details.append("短线偏弱(-8)")

    # MACD
    macd_hist = signals_dict.get("macd_hist")
    if macd_hist is not None:
        if macd_hist > 0:
            score += 10
            details.append("MACD金叉(+10)")
        else:
            score -= 10
            details.append("MACD死叉(-10)")

    # 成交量
    vol_signal = signals_dict.get("vol_signal", "")
    if "放量↑↑" in vol_signal:
        score += 12
        details.append("放量↑↑(+12)")
    elif "放量↑" in vol_signal:
        score += 6
        details.append("放量↑(+6)")
    elif "缩量↓↓" in vol_signal:
        score -= 8
        details.append("缩量↓↓(-8)")

    # 布林带位置
    bb_pct = signals_dict.get("bb_pct")
    if bb_pct is not None:
        if bb_pct > 0.9:
            score -= 10
            details.append("布林上轨附近(-10)")
        elif bb_pct < 0.1:
            score += 12
            details.append("布林下轨附近(+12)")

    score = max(0, min(100, score))
    return score, details


def corrected_macd(prices,fast=12,slow=26,signal=9):
    """Corrected EMA MACD; upstream price-SMA histogram is excluded."""
    if len(prices)<slow+signal:return None,None,None
    ef=es=prices[0];dea=0.0
    for price in prices:
        ef+=(price-ef)*2/(fast+1);es+=(price-es)*2/(slow+1)
        dif=ef-es;dea+=(dif-dea)*2/(signal+1)
    return dif,dea,2*(dif-dea)
