from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class TradingMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"


class DataProviderName(str, Enum):
    THS_API = "ths_api"
    AKSHARE = "akshare"
    TUSHARE = "tushare"
    US_STOCK = "us_stock"
    GLOBAL_STOCK = "global_stock"
    FIXTURE = "fixture"


class AppConfig(BaseModel):
    data_provider: DataProviderName = DataProviderName.FIXTURE
    tushare_token: str | None = None
    cache_dir: str = "data/cache"
    initial_cash: float = 1_000_000.0
    commission_rate: float = Field(default=0.0003, ge=0)
    min_commission: float = Field(default=5.0, ge=0)
    stamp_duty_rate: float = Field(default=0.0005, ge=0)
    slippage_bps: float = Field(default=5.0, ge=0)
    max_position_pct: float = Field(default=0.1, ge=0, le=1)
    max_total_exposure: float = Field(default=0.8, ge=0, le=1)
    max_holdings: int = Field(default=10, ge=1)
    min_cash_reserve: float = Field(default=10_000.0, ge=0)
    max_drawdown_stop: float = Field(default=0.2, ge=0, le=1)
    trading_mode: TradingMode = TradingMode.PAPER
    live_order_enabled: bool = False
    live_runtime_confirmed: bool = False

    def can_submit_live_orders(self) -> bool:
        return (
            self.trading_mode == TradingMode.LIVE
            and self.live_order_enabled
            and self.live_runtime_confirmed
        )
