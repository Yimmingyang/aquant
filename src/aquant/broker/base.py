from __future__ import annotations

from typing import Protocol

from aquant.models import Order, Position


class Broker(Protocol):
    def get_cash(self) -> float:
        ...

    def get_positions(self) -> dict[str, Position]:
        ...

    def submit_order(self, order: Order) -> Order:
        ...
