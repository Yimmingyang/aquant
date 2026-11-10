from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math

import pandas as pd

from aquant.config import AppConfig
from aquant.models import Fill, Order, OrderSide, Position


@dataclass(frozen=True)
class ExecutionResult:
    fill: Fill | None
    reason_code: str = "filled"
    message: str = "order filled"


_A_SHARE_PRICE_TICK = Decimal("0.01")


def _optional_finite_float(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _known_boolean(value: object) -> bool | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y"}:
            return True
        if normalized in {"0", "false", "no", "n"}:
            return False
        return None
    return bool(value)


def _execution_price(open_price: float, side: OrderSide, slippage_bps: float) -> float:
    try:
        raw_open = Decimal(str(open_price))
        slippage = Decimal(str(slippage_bps)) / Decimal("10000")
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("invalid execution price input") from exc
    multiplier = Decimal("1") + slippage if side == OrderSide.BUY else Decimal("1") - slippage
    return float((raw_open * multiplier).quantize(_A_SHARE_PRICE_TICK, rounding=ROUND_HALF_UP))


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
        # Signals are created after the prior close and execute at the next
        # available daily open.  ``order.price`` is planning metadata and must
        # not silently replace the observed execution-day open.
        open_price = _optional_finite_float(bar.get("open"))
        if open_price is None or open_price <= 0:
            return ExecutionResult(None, "execution_price_unavailable", "execution-day open price is unavailable")
        execution_price = _execution_price(open_price, order.side, self.config.slippage_bps)
        if execution_price <= 0:
            return ExecutionResult(None, "invalid_execution_price", "slippage produced a non-positive execution price")

        suspended = _known_boolean(bar.get("is_suspended"))
        if suspended is True:
            return ExecutionResult(None, "suspended", "symbol is suspended")

        limit_up = _optional_finite_float(bar.get("limit_up"))
        limit_down = _optional_finite_float(bar.get("limit_down"))
        if (
            order.side == OrderSide.BUY
            and limit_up is not None
            and execution_price >= limit_up
        ):
            return ExecutionResult(
                None,
                "limit_up_buy_blocked",
                "daily-bar simulation conservatively does not assume a buy fill at limit-up",
            )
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
            and limit_down is not None
            and execution_price <= limit_down
        ):
            return ExecutionResult(
                None,
                "limit_down_sell_blocked",
                "daily-bar simulation conservatively does not assume a sell fill at limit-down",
            )

        relevant_limit_name, relevant_limit = (
            ("limit_up", limit_up) if order.side == OrderSide.BUY else ("limit_down", limit_down)
        )
        unknown_constraints = [
            name
            for name, value in (("suspension", suspended), (relevant_limit_name, relevant_limit))
            if value is None
        ]
        if unknown_constraints:
            fields = ",".join(unknown_constraints)
            return ExecutionResult(
                None,
                "execution_constraints_unavailable",
                f"order retained because market constraints are unavailable: {fields}",
            )

        notional = order.quantity * execution_price
        commission = max(notional * self.config.commission_rate, self.config.min_commission)
        stamp_duty = notional * self.config.stamp_duty_rate if order.side == OrderSide.SELL else 0.0
        fill = Fill(
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=round(execution_price, 4),
            commission=round(commission, 2),
            stamp_duty=round(stamp_duty, 2),
        )
        return ExecutionResult(fill)
