from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class SignalType(str, Enum):
    ENTER = "enter"
    EXIT = "exit"
    HOLD = "hold"


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(str, Enum):
    PLANNED = "planned"
    ACCEPTED = "accepted"
    FILLED = "filled"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Bar:
    symbol: str
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    adj_factor: float | None = None
    is_suspended: bool = False
    limit_up: float | None = None
    limit_down: float | None = None


@dataclass(frozen=True)
class Signal:
    symbol: str
    signal_type: SignalType
    target_weight: float
    reason: str


@dataclass(frozen=True)
class Order:
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    status: OrderStatus = OrderStatus.PLANNED
    reason: str = ""

    @property
    def notional(self) -> float:
        return self.quantity * self.price


@dataclass(frozen=True)
class Fill:
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    commission: float
    stamp_duty: float


@dataclass
class Position:
    symbol: str
    quantity: int
    available_quantity: int
    cost_basis: float
    last_price: float

    @property
    def market_value(self) -> float:
        return self.quantity * self.last_price
