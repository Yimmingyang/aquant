# Adapted from wwumit/skills-stock; MIT; Copyright (c) 2026 Wei Wu; see accompanying license and modifications.


def _score_rsi(rsi):
    """RSI评分：30-70为中性，<30超卖加分，>70超买减分。"""
    if rsi is None:
        return 50
    if rsi < 30:
        return min(100, 50 + (30 - rsi) * 2.5)  # 超卖，看多信号
    elif rsi > 70:
        return max(0, 50 - (rsi - 70) * 2.5)    # 超买，看空信号
    elif rsi < 50:
        return 50 + (50 - rsi) * 0.8  # 偏弱但可接受
    else:
        return 50 - (rsi - 50) * 0.8

def _score_ma_signal(signal):
    """均线信号评分。"""
    s = str(signal).strip().lower() if signal else ""
    scores = {
        "bullish": 85, "金叉": 85, "多头": 85, "买入": 85,
        "bearish": 15, "死叉": 15, "空头": 15, "卖出": 15,
        "cross": 75, "cross_up": 80, "cross_down": 20,
    }
    return scores.get(s, 50)

def _score_volume_ratio(vr):
    """量比评分：>1.5放量加分。"""
    if vr is None:
        return 50
    if vr > 2.0:
        return min(100, 50 + (vr - 2.0) * 20)
    elif vr > 1.5:
        return 65
    elif vr > 1.0:
        return 55
    elif vr > 0.5:
        return 45
    else:
        return 30
