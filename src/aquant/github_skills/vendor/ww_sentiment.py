# Adapted from wwumit/skills-stock; MIT; Copyright (c) 2026 Wei Wu; see accompanying license and modifications.


COLUMN_MAP = {
    'date': ['date', '日期', 'trade_date', 'trade_date'],
    'index_name': ['index', '指数', 'name', 'index_name', '品种'],
    'change_pct': ['change_pct', 'change', 'pct_chg', '涨跌幅', '涨幅', '涨跌幅%', 'change_percent'],
    'close_limit_up': ['close_limit_up', 'limit_up', '涨停', '涨停家数', 'close_limit_up_cnt'],
    'close_limit_down': ['close_limit_down', 'limit_down', '跌停', '跌停家数', 'close_limit_down_cnt'],
    'advance_count': ['advance_count', 'advance', '上涨', '涨', 'advance_cnt', 'raise'],
    'decline_count': ['decline_count', 'decline', '下跌', '跌', 'decline_cnt', 'fall'],
    'volume': ['volume', 'vol', '成交量', 'volume_total', 'vol_total', '成交量(亿)'],
    'amount': ['amount', 'turnover', '成交额', '成交额(亿)', 'amount_total', 'amt'],
    'new_high': ['new_high', 'new_52w_high', '新高', '52周新高', 'new_high_52w'],
    'new_low': ['new_low', 'new_52w_low', '新低', '52周新低', 'new_low_52w'],
    'above_ma20': ['above_ma20', 'above_ma20_pct', '高于MA20', 'above_ma20%%', 'above_ma20_pct'],
    'avg_change': ['avg_change', 'avg_pct', '平均涨跌', 'avg_change_pct', '平均涨跌幅'],
    'close': ['close', '收盘', 'close_price', '收盘价'],
    'count': ['count', 'total', '总数', 'total_count', '样本数'],
}

def _find_column(row, candidates):
    """查找第一个匹配的列名"""
    for c in candidates:
        if c in row:
            return c
    return None

def _safe_float(val, default=0.0):
    """安全转浮点"""
    if val is None or val == '':
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

def score_trend(row, col_index, prev_rows=None):
    """维度2：趋势极端度（满分30分）"""
    score = 0
    max_score = 30
    details = []

    # 涨跌幅（15分）
    chg_col = _find_column(col_index, COLUMN_MAP['change_pct'])
    if chg_col:
        chg = _safe_float(row.get(chg_col))
        if chg > 3.5:
            score += 14 + min(1, (chg - 3.5) / 2)
            details.append(f"涨幅{chg:.1f}%, 强势")
        elif chg > 2.0:
            score += 11 + (chg - 2.0) * 2
            details.append(f"涨幅{chg:.1f}%, 偏强")
        elif chg > 0.5:
            score += 7 + (chg - 0.5) * 2.7
            details.append(f"涨幅{chg:.1f}%, 微涨")
        elif chg > -0.5:
            score += 5 + chg * 4
            details.append(f"涨幅{chg:.1f}%, 窄幅震荡")
        elif chg > -2.0:
            score += 4 + (chg + 0.5) * 2
            details.append(f"涨幅{chg:.1f}%, 偏弱")
        elif chg > -3.5:
            score += 2 + (chg + 2.0) * 1.3
            details.append(f"涨幅{chg:.1f}%, 弱势")
        else:
            score += max(0, 0 + (chg + 3.5) / 3.5 * 2)
            details.append(f"涨幅{chg:.1f}%, 恐慌")
    else:
        details.append("缺少涨跌幅数据")

    # 与MA20偏离（8分）
    above_col = _find_column(col_index, COLUMN_MAP['above_ma20'])
    if above_col:
        above_pct = _safe_float(row.get(above_col))
        if above_pct > 0.7:
            score += 8
            details.append(f"高于MA20占比{above_pct:.0%}, 趋势极强")
        elif above_pct > 0.55:
            score += 6 + (above_pct - 0.55) * 13
            details.append(f"高于MA20占比{above_pct:.0%}, 趋势偏强")
        elif above_pct > 0.45:
            score += 4 + (above_pct - 0.45) * 20
            details.append(f"高于MA20占比{above_pct:.0%}, 均衡")
        elif above_pct > 0.3:
            score += 2 + (above_pct - 0.3) * 13
            details.append(f"高于MA20占比{above_pct:.0%}, 趋势偏弱")
        else:
            score += max(0, above_pct / 0.3 * 2)
            details.append(f"高于MA20占比{above_pct:.0%}, 趋势极弱")
    else:
        details.append("缺少MA20数据")

    # 平均涨跌幅（7分）
    avg_col = _find_column(col_index, COLUMN_MAP['avg_change'])
    if avg_col:
        avg = _safe_float(row.get(avg_col))
        if avg > 1.5:
            score += 7
            details.append(f"平均涨跌{avg:.2f}%, 个股普涨")
        elif avg > 0.5:
            score += 4 + (avg - 0.5) * 3
            details.append(f"平均涨跌{avg:.2f}%, 个股偏涨")
        elif avg > -0.5:
            score += 2 + (avg + 0.5) * 2
            details.append(f"平均涨跌{avg:.2f}%, 个股震荡")
        elif avg > -1.5:
            score += 1 + (avg + 0.5) * 1
            details.append(f"平均涨跌{avg:.2f}%, 个股偏跌")
        else:
            score += max(0, 0 + (avg + 1.5) / 1.5 * 1)
            details.append(f"平均涨跌{avg:.2f}%, 个股普跌")
    else:
        details.append("缺少平均涨跌幅数据")

    score = min(score, max_score)
    return score, max_score, "; ".join(details)
