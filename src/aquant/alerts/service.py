from __future__ import annotations

from aquant.portfolio.store import PortfolioStore


ALERT_KINDS = {"price_above", "price_below"}


def create_alert(store: PortfolioStore, account_id: int, symbol: str, name: str, kind: str, threshold: float) -> dict[str, object]:
    if kind not in ALERT_KINDS:
        raise ValueError(f"Unsupported alert kind: {kind}")
    if threshold <= 0:
        raise ValueError("threshold must be positive")
    return store.create_alert(account_id, symbol.upper(), name, kind, threshold)


def list_alerts(store: PortfolioStore, account_id: int) -> list[dict[str, object]]:
    return store.list_alerts(account_id)


def pause_alert(store: PortfolioStore, account_id: int, alert_id: int) -> None:
    store.set_alert_enabled(account_id, alert_id, False)


def evaluate_alerts(store: PortfolioStore, account_id: int, quotes: dict[str, float]) -> list[dict[str, object]]:
    triggered: list[dict[str, object]] = []
    for alert in store.list_alerts(account_id):
        if not alert["enabled"] or alert["last_triggered_at"] is not None:
            continue
        price = quotes.get(str(alert["symbol"]).upper())
        if price is None:
            continue
        threshold = float(alert["threshold"])
        kind = str(alert["kind"])
        matched = price >= threshold if kind == "price_above" else price <= threshold
        if matched:
            store.mark_alert_triggered(account_id, int(alert["id"]))
            triggered.append({**alert, "triggered": True, "current_price": price})
    return triggered
