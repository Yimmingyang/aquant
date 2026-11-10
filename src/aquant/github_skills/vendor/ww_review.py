# Adapted from wwumit/skills-stock; MIT; Copyright (c) 2026 Wei Wu; see accompanying license and modifications.
from collections import defaultdict

def analyze_trades(trades):
    total_pnl = sum(t["pnl"] for t in trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    buys = [t for t in trades if "buy" in t["direction"] or "买入" in t["direction"]]
    sells = [t for t in trades if "sell" in t["direction"] or "卖出" in t["direction"]]

    by_stock = defaultdict(lambda: {"count": 0, "pnl": 0.0, "wins": 0, "losses": 0})
    for t in trades:
        s = t["stock"] or "unknown"
        by_stock[s]["count"] += 1
        by_stock[s]["pnl"] += t["pnl"]
        if t["pnl"] > 0:
            by_stock[s]["wins"] += 1
        elif t["pnl"] < 0:
            by_stock[s]["losses"] += 1

    best = max(trades, key=lambda t: t["pnl"]) if trades else None
    worst = min(trades, key=lambda t: t["pnl"]) if trades else None

    return {
        "total_trades": len(trades),
        "buy_trades": len(buys),
        "sell_trades": len(sells),
        "total_pnl": round(total_pnl, 2),
        "win_trades": len(wins),
        "loss_trades": len(losses),
        "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else 0,
        "avg_pnl": round(total_pnl / len(trades), 2) if trades else 0,
        "avg_win": round(sum(t["pnl"] for t in wins) / len(wins), 2) if wins else 0,
        "avg_loss": round(sum(t["pnl"] for t in losses) / len(losses), 2) if losses else 0,
        "largest_win": {"stock": best["stock"], "pnl": round(best["pnl"], 2)} if best else None,
        "largest_loss": {"stock": worst["stock"], "pnl": round(worst["pnl"], 2)} if worst else None,
        "by_stock": {k: {"trades": v["count"], "pnl": round(v["pnl"], 2),
                         "win_rate": round(v["wins"]/v["count"]*100, 1) if v["count"] else 0}
                    for k, v in sorted(by_stock.items(), key=lambda x: -x[1]["pnl"])},
    }

def attribution_by_period(trades, period="month"):
    """按月度或季度进行归因分解。"""
    groups = defaultdict(list)
    for t in trades:
        if period == "month":
            key = t["year_month"]
        elif period == "quarter":
            key = f"{t['year']}Q{t['quarter']}" if t["year"] else "unknown"
        else:
            key = str(t["year"]) if t["year"] else "unknown"
        if key and key != "None-None":
            groups[key].append(t)

    result = {}
    for period_key in sorted(groups):
        g = groups[period_key]
        total = sum(t["pnl"] for t in g)
        wins = [t for t in g if t["pnl"] > 0]
        losses = [t for t in g if t["pnl"] < 0]
        best = max(g, key=lambda t: t["pnl"]) if g else None
        worst = min(g, key=lambda t: t["pnl"]) if g else None
        result[period_key] = {
            "trades": len(g),
            "pnl": round(total, 2),
            "win_rate": round(len(wins) / len(g) * 100, 1) if g else 0,
            "best_trade": f"{best['stock']} ({best['pnl']:+,.0f})" if best else "",
            "worst_trade": f"{worst['stock']} ({worst['pnl']:+,.0f})" if worst else "",
        }
    return result
