from __future__ import annotations

from aquant.config import AppConfig
from aquant.models import Order, Position


class QmtBroker:
    def __init__(self, config: AppConfig):
        self.config = config

    def get_cash(self) -> float:
        raise RuntimeError("QMT account access is not configured in this environment")

    def get_positions(self) -> dict[str, Position]:
        raise RuntimeError("QMT account access is not configured in this environment")

    def submit_order(self, order: Order) -> Order:
        if not self.config.can_submit_live_orders():
            raise PermissionError(
                "live QMT order submission requires explicit config and runtime confirmation"
            )
        raise NotImplementedError(
            "wire this method to local QMT / miniQMT APIs only in a controlled environment"
        )
