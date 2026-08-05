from __future__ import annotations

from dataclasses import replace

from aquant.models import Order, OrderStatus, Position


class PaperBroker:
    def __init__(self, cash: float):
        self.cash = cash
        self.positions: dict[str, Position] = {}
        self.orders: list[Order] = []

    def get_cash(self) -> float:
        return self.cash

    def get_positions(self) -> dict[str, Position]:
        return self.positions

    def submit_order(self, order: Order) -> Order:
        accepted = replace(order, status=OrderStatus.ACCEPTED)
        self.orders.append(accepted)
        return accepted
