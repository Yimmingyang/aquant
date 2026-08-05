from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.config import AppConfig
from aquant.models import Fill, Order, OrderSide, Position


@dataclass(frozen=True)
class ExecutionResult:
    fill: Fill | None
    reason_code: str = "filled"
    message: str = "order filled"


class BacktestEngine:
    def __init__(self, config: AppConfig):
        self.config = config

    def execute_order(
        self,
        order: Order,
        bar: pd.Series,
        cash: float,
        positions: dict[str, Position],
    ) -> ExecutionResult:
        if bool(bar.get("is_suspended", False)):
            return ExecutionResult(None, "suspended", "symbol is suspended")
        if (
            order.side == OrderSide.BUY
            and bar.get("limit_up") is not None
            and order.price >= float(bar["limit_up"])
        ):
            return ExecutionResult(None, "limit_up_buy_blocked", "cannot buy at limit-up")
        if order.side == OrderSide.SELL:
            position = positions.get(order.symbol)
            if position is not None and order.quantity > position.available_quantity:
                return ExecutionResult(
                    None,
                    "t_plus_one_blocked",
                    "sell quantity exceeds available T+1 quantity",
                )
        if (
            order.side == OrderSide.SELL
            and bar.get("limit_down") is not None
            and order.price <= float(bar["limit_down"])
        ):
            return ExecutionResult(None, "limit_down_sell_blocked", "cannot sell at limit-down")

        commission = max(order.notional * self.config.commission_rate, self.config.min_commission)
        stamp_duty = order.notional * self.config.stamp_duty_rate if order.side == OrderSide.SELL else 0.0
        fill = Fill(
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=order.price,
            commission=round(commission, 2),
            stamp_duty=round(stamp_duty, 2),
        )
        return ExecutionResult(fill)
