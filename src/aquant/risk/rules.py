from __future__ import annotations

from dataclasses import dataclass

from aquant.config import AppConfig
from aquant.models import Order, OrderSide, Position


@dataclass(frozen=True)
class RiskResult:
    allowed: bool
    reason_code: str = "ok"
    message: str = "order passed risk checks"


class RiskEngine:
    def __init__(self, config: AppConfig, blacklist: set[str] | None = None):
        self.config = config
        self.blacklist = blacklist or set()

    def check_order(
        self,
        order: Order,
        cash: float,
        positions: dict[str, Position],
    ) -> RiskResult:
        if order.symbol in self.blacklist:
            return RiskResult(False, "blacklisted_symbol", f"{order.symbol} is blacklisted")
        if order.side == OrderSide.BUY and cash - order.notional < self.config.min_cash_reserve:
            return RiskResult(False, "min_cash_reserve", "order would breach minimum cash reserve")

        position_value = order.notional
        if order.symbol in positions:
            position_value += positions[order.symbol].market_value
        account_equity = cash + sum(position.market_value for position in positions.values())
        if account_equity > 0 and position_value / account_equity > self.config.max_position_pct:
            return RiskResult(False, "max_position_pct", "order would exceed per-symbol limit")

        exposure = sum(position.market_value for position in positions.values())
        if order.side == OrderSide.BUY:
            exposure += order.notional
        if account_equity > 0 and exposure / account_equity > self.config.max_total_exposure:
            return RiskResult(False, "max_total_exposure", "order would exceed total exposure limit")

        return RiskResult(True)
