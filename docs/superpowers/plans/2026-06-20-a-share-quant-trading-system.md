# A Share Quant Trading System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-subagents (recommended) or $superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Build a local, modular A-share quant trading system with cached AKShare/Tushare-style data, a strategy framework, A-share-aware backtesting, risk controls, paper trading, QMT / miniQMT safety boundaries, and a local dashboard.

**Architecture:** Use a Python package named `aquant` with focused modules for config, data, strategy, risk, backtest, broker, reporting, and dashboard. Keep QMT integration isolated behind a broker adapter so the system runs without QMT installed. Use test-first development for every core behavior.

**Tech Stack:** Python 3.11+, pandas, numpy, pydantic, pytest, Streamlit, Plotly, optional AKShare/Tushare adapters, local CSV/Parquet cache.

---

## File Structure

- Create: `pyproject.toml` - package metadata, runtime dependencies, pytest config.
- Create: `README.md` - local setup, run commands, safety notes.
- Create: `src/aquant/__init__.py` - package marker.
- Create: `src/aquant/config.py` - typed runtime settings and safety flags.
- Create: `src/aquant/models.py` - shared dataclasses/enums for bars, signals, orders, fills, positions, metrics.
- Create: `src/aquant/data/providers.py` - provider protocol, fixture provider, optional AKShare/Tushare provider boundaries.
- Create: `src/aquant/data/cache.py` - local cache load/save and cache key rules.
- Create: `src/aquant/strategy/base.py` - strategy protocol and strategy result types.
- Create: `src/aquant/strategy/moving_average.py` - built-in double moving average strategy.
- Create: `src/aquant/risk/rules.py` - risk checks and reason codes.
- Create: `src/aquant/backtest/engine.py` - daily-bar A-share backtest loop.
- Create: `src/aquant/broker/base.py` - broker protocol.
- Create: `src/aquant/broker/paper.py` - paper broker implementation.
- Create: `src/aquant/broker/qmt.py` - QMT / miniQMT adapter boundary and safety guard.
- Create: `src/aquant/reporting/metrics.py` - performance metrics.
- Create: `src/aquant/app.py` - Streamlit local dashboard.
- Create: `tests/fixtures.py` - reusable sample bars and configs.
- Create tests matching each module under `tests/`.

## Task 1: Project Skeleton And Shared Models

**Files:**
- Create: `pyproject.toml`
- Create: `README.md`
- Create: `src/aquant/__init__.py`
- Create: `src/aquant/models.py`
- Test: `tests/test_models.py`

- [ ] **Step 1: Write the failing model tests**

```python
from datetime import date

from aquant.models import Bar, Order, OrderSide, Signal, SignalType


def test_bar_uses_a_share_symbol_and_trade_date():
    bar = Bar(
        symbol="000001.SZ",
        trade_date=date(2024, 1, 2),
        open=10.0,
        high=10.5,
        low=9.8,
        close=10.2,
        volume=1000000,
        amount=10200000.0,
    )

    assert bar.symbol == "000001.SZ"
    assert bar.trade_date.isoformat() == "2024-01-02"


def test_order_value_uses_price_times_quantity():
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10.2)

    assert order.notional == 10200.0


def test_signal_keeps_reason_for_audit():
    signal = Signal(
        symbol="000001.SZ",
        signal_type=SignalType.ENTER,
        target_weight=0.1,
        reason="short_ma_crossed_above_long_ma",
    )

    assert signal.reason == "short_ma_crossed_above_long_ma"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_models.py -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'aquant'`.

- [ ] **Step 3: Add minimal package config and models**

```toml
[project]
name = "aquant"
version = "0.1.0"
description = "Local A-share quant trading system"
requires-python = ">=3.11"
dependencies = [
  "pandas>=2.2",
  "numpy>=1.26",
  "pydantic>=2.7",
  "streamlit>=1.35",
  "plotly>=5.22",
]

[project.optional-dependencies]
data = ["akshare>=1.14", "tushare>=1.4"]
dev = ["pytest>=8.2"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

```python
# src/aquant/models.py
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
```

```python
# src/aquant/__init__.py
__all__ = ["models"]
```

- [ ] **Step 4: Add README safety framing**

```markdown
# AQuant

Local A-share quant trading system for research, backtesting, daily signal generation, paper trading, and QMT / miniQMT trade preparation.

Default mode is paper trading. Real order submission must remain disabled unless explicit safety flags are configured and confirmed at runtime.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest
```

## Dashboard

```powershell
streamlit run src/aquant/app.py
```
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/test_models.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

Run: `git add pyproject.toml README.md src/aquant/__init__.py src/aquant/models.py tests/test_models.py && git commit -m "feat: add project skeleton and shared models"`

## Task 2: Runtime Config And Safety Flags

**Files:**
- Create: `src/aquant/config.py`
- Test: `tests/test_config.py`

- [ ] **Step 1: Write failing config tests**

```python
import pytest

from aquant.config import AppConfig, TradingMode


def test_default_trading_mode_is_paper():
    config = AppConfig()

    assert config.trading_mode == TradingMode.PAPER
    assert config.live_order_enabled is False
    assert config.live_runtime_confirmed is False


def test_live_submission_requires_two_explicit_flags():
    config = AppConfig(trading_mode=TradingMode.LIVE, live_order_enabled=True)

    assert config.can_submit_live_orders() is False

    confirmed = AppConfig(
        trading_mode=TradingMode.LIVE,
        live_order_enabled=True,
        live_runtime_confirmed=True,
    )
    assert confirmed.can_submit_live_orders() is True


def test_invalid_risk_limits_are_rejected():
    with pytest.raises(ValueError):
        AppConfig(max_position_pct=1.2)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_config.py -v`

Expected: FAIL with `ModuleNotFoundError` or missing `AppConfig`.

- [ ] **Step 3: Implement config**

```python
# src/aquant/config.py
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class TradingMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"


class DataProviderName(str, Enum):
    AKSHARE = "akshare"
    TUSHARE = "tushare"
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_config.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add src/aquant/config.py tests/test_config.py && git commit -m "feat: add runtime config safety flags"`

## Task 3: Data Normalization And Cache

**Files:**
- Create: `src/aquant/data/__init__.py`
- Create: `src/aquant/data/providers.py`
- Create: `src/aquant/data/cache.py`
- Test: `tests/test_data.py`

- [ ] **Step 1: Write failing data tests**

```python
from datetime import date

import pandas as pd

from aquant.data.cache import BarCache
from aquant.data.providers import FixtureProvider, normalize_daily_bars


def test_normalize_daily_bars_maps_vendor_columns():
    raw = pd.DataFrame(
        [
            {
                "code": "000001",
                "date": "2024-01-02",
                "open_price": 10,
                "high_price": 11,
                "low_price": 9,
                "close_price": 10.5,
                "volume": 1000,
                "amount": 10500,
            }
        ]
    )

    bars = normalize_daily_bars(raw, suffix=".SZ")

    assert bars.iloc[0]["symbol"] == "000001.SZ"
    assert bars.iloc[0]["trade_date"] == date(2024, 1, 2)
    assert bars.iloc[0]["close"] == 10.5


def test_cache_round_trip_reuses_normalized_data(tmp_path):
    cache = BarCache(tmp_path)
    bars = pd.DataFrame(
        [{"symbol": "000001.SZ", "trade_date": date(2024, 1, 2), "close": 10.5}]
    )

    cache.save("fixture", "000001.SZ", "1d", bars)
    loaded = cache.load("fixture", "000001.SZ", "1d")

    assert loaded is not None
    assert loaded.iloc[0]["symbol"] == "000001.SZ"


def test_fixture_provider_returns_requested_symbol():
    provider = FixtureProvider()

    bars = provider.daily_bars("000001.SZ", "2024-01-01", "2024-01-05")

    assert set(bars["symbol"]) == {"000001.SZ"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_data.py -v`

Expected: FAIL because data modules do not exist.

- [ ] **Step 3: Implement provider and cache**

```python
# src/aquant/data/providers.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import pandas as pd


class MarketDataProvider(Protocol):
    name: str

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        ...


def normalize_daily_bars(raw: pd.DataFrame, suffix: str = "") -> pd.DataFrame:
    column_map = {
        "code": "symbol",
        "date": "trade_date",
        "open_price": "open",
        "high_price": "high",
        "low_price": "low",
        "close_price": "close",
        "volume": "volume",
        "amount": "amount",
    }
    df = raw.rename(columns=column_map).copy()
    df["symbol"] = df["symbol"].astype(str).str.zfill(6) + suffix
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    for col in ["adj_factor", "is_suspended", "limit_up", "limit_down"]:
        if col not in df.columns:
            df[col] = False if col == "is_suspended" else None
    return df[
        [
            "symbol",
            "trade_date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "adj_factor",
            "is_suspended",
            "limit_up",
            "limit_down",
        ]
    ]


@dataclass
class FixtureProvider:
    name: str = "fixture"

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        dates = pd.date_range(start=start, end=end, freq="B")
        rows = []
        for index, trade_date in enumerate(dates):
            close = 10.0 + index * 0.1
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": trade_date.date(),
                    "open": close - 0.05,
                    "high": close + 0.2,
                    "low": close - 0.2,
                    "close": close,
                    "volume": 1_000_000,
                    "amount": close * 1_000_000,
                    "adj_factor": None,
                    "is_suspended": False,
                    "limit_up": round(close * 1.1, 2),
                    "limit_down": round(close * 0.9, 2),
                }
            )
        return pd.DataFrame(rows)
```

```python
# src/aquant/data/cache.py
from __future__ import annotations

from pathlib import Path

import pandas as pd


class BarCache:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, provider: str, symbol: str, frequency: str) -> Path:
        safe_symbol = symbol.replace(".", "_")
        return self.root / provider / frequency / f"{safe_symbol}.csv"

    def save(self, provider: str, symbol: str, frequency: str, bars: pd.DataFrame) -> Path:
        path = self._path(provider, symbol, frequency)
        path.parent.mkdir(parents=True, exist_ok=True)
        bars.to_csv(path, index=False)
        return path

    def load(self, provider: str, symbol: str, frequency: str) -> pd.DataFrame | None:
        path = self._path(provider, symbol, frequency)
        if not path.exists():
            return None
        df = pd.read_csv(path)
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        return df
```

```python
# src/aquant/data/__init__.py
from .cache import BarCache
from .providers import FixtureProvider, MarketDataProvider, normalize_daily_bars

__all__ = ["BarCache", "FixtureProvider", "MarketDataProvider", "normalize_daily_bars"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_data.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add src/aquant/data tests/test_data.py && git commit -m "feat: add market data providers and cache"`

## Task 4: Strategy Interface And Moving Average Example

**Files:**
- Create: `src/aquant/strategy/__init__.py`
- Create: `src/aquant/strategy/base.py`
- Create: `src/aquant/strategy/moving_average.py`
- Test: `tests/test_strategy.py`

- [ ] **Step 1: Write failing strategy tests**

```python
from datetime import date, timedelta

import pandas as pd

from aquant.models import SignalType
from aquant.strategy.moving_average import MovingAverageStrategy


def _bars(closes):
    start = date(2024, 1, 1)
    return pd.DataFrame(
        [
            {"symbol": "000001.SZ", "trade_date": start + timedelta(days=i), "close": close}
            for i, close in enumerate(closes)
        ]
    )


def test_moving_average_strategy_enters_on_bullish_cross():
    strategy = MovingAverageStrategy(short_window=2, long_window=3, target_weight=0.2)

    signals = strategy.generate(_bars([10, 10, 10, 12]))

    assert signals[-1].symbol == "000001.SZ"
    assert signals[-1].signal_type == SignalType.ENTER
    assert signals[-1].target_weight == 0.2


def test_moving_average_strategy_exits_on_bearish_cross():
    strategy = MovingAverageStrategy(short_window=2, long_window=3, target_weight=0.2)

    signals = strategy.generate(_bars([12, 12, 12, 10]))

    assert signals[-1].signal_type == SignalType.EXIT
    assert signals[-1].target_weight == 0.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_strategy.py -v`

Expected: FAIL because strategy modules do not exist.

- [ ] **Step 3: Implement strategy protocol and moving average strategy**

```python
# src/aquant/strategy/base.py
from __future__ import annotations

from typing import Protocol

import pandas as pd

from aquant.models import Signal


class Strategy(Protocol):
    name: str

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        ...
```

```python
# src/aquant/strategy/moving_average.py
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from aquant.models import Signal, SignalType


@dataclass(frozen=True)
class MovingAverageStrategy:
    short_window: int = 5
    long_window: int = 20
    target_weight: float = 0.1
    name: str = "double_moving_average"

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        signals: list[Signal] = []
        for symbol, frame in bars.groupby("symbol"):
            ordered = frame.sort_values("trade_date").copy()
            ordered["short_ma"] = ordered["close"].rolling(self.short_window).mean()
            ordered["long_ma"] = ordered["close"].rolling(self.long_window).mean()
            if len(ordered) < self.long_window + 1:
                continue
            previous = ordered.iloc[-2]
            current = ordered.iloc[-1]
            if previous["short_ma"] <= previous["long_ma"] and current["short_ma"] > current["long_ma"]:
                signals.append(
                    Signal(
                        symbol=symbol,
                        signal_type=SignalType.ENTER,
                        target_weight=self.target_weight,
                        reason="short_ma_crossed_above_long_ma",
                    )
                )
            elif previous["short_ma"] >= previous["long_ma"] and current["short_ma"] < current["long_ma"]:
                signals.append(
                    Signal(
                        symbol=symbol,
                        signal_type=SignalType.EXIT,
                        target_weight=0.0,
                        reason="short_ma_crossed_below_long_ma",
                    )
                )
        return signals
```

```python
# src/aquant/strategy/__init__.py
from .base import Strategy
from .moving_average import MovingAverageStrategy

__all__ = ["MovingAverageStrategy", "Strategy"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_strategy.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add src/aquant/strategy tests/test_strategy.py && git commit -m "feat: add moving average strategy"`

## Task 5: Risk Rules

**Files:**
- Create: `src/aquant/risk/__init__.py`
- Create: `src/aquant/risk/rules.py`
- Test: `tests/test_risk.py`

- [ ] **Step 1: Write failing risk tests**

```python
from aquant.config import AppConfig
from aquant.models import Order, OrderSide, Position
from aquant.risk.rules import RiskEngine


def test_risk_blocks_blacklisted_symbol():
    engine = RiskEngine(AppConfig(), blacklist={"000001.SZ"})
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    result = engine.check_order(order, cash=100000, positions={})

    assert result.allowed is False
    assert result.reason_code == "blacklisted_symbol"


def test_risk_blocks_oversized_single_position():
    config = AppConfig(initial_cash=100000, max_position_pct=0.1)
    engine = RiskEngine(config)
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=2000, price=10)

    result = engine.check_order(order, cash=100000, positions={})

    assert result.allowed is False
    assert result.reason_code == "max_position_pct"


def test_risk_allows_small_order_with_cash_reserve():
    config = AppConfig(initial_cash=100000, max_position_pct=0.2, min_cash_reserve=1000)
    engine = RiskEngine(config)
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    result = engine.check_order(order, cash=100000, positions={})

    assert result.allowed is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_risk.py -v`

Expected: FAIL because risk modules do not exist.

- [ ] **Step 3: Implement risk engine**

```python
# src/aquant/risk/rules.py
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
```

```python
# src/aquant/risk/__init__.py
from .rules import RiskEngine, RiskResult

__all__ = ["RiskEngine", "RiskResult"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_risk.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add src/aquant/risk tests/test_risk.py && git commit -m "feat: add order risk checks"`

## Task 6: Backtest Engine

**Files:**
- Create: `src/aquant/backtest/__init__.py`
- Create: `src/aquant/backtest/engine.py`
- Test: `tests/test_backtest.py`

- [ ] **Step 1: Write failing backtest tests**

```python
from datetime import date

import pandas as pd

from aquant.backtest.engine import BacktestEngine
from aquant.config import AppConfig
from aquant.models import Order, OrderSide


def test_backtest_blocks_buy_at_limit_up():
    bars = pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "trade_date": date(2024, 1, 2),
                "open": 11.0,
                "high": 11.0,
                "low": 11.0,
                "close": 11.0,
                "volume": 1000,
                "amount": 11000,
                "is_suspended": False,
                "limit_up": 11.0,
                "limit_down": 9.0,
            }
        ]
    )
    engine = BacktestEngine(AppConfig())
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=100, price=11.0)

    result = engine.execute_order(order, bars.iloc[0], cash=100000, positions={})

    assert result.fill is None
    assert result.reason_code == "limit_up_buy_blocked"


def test_backtest_applies_sell_stamp_duty_and_commission():
    bar = pd.Series(
        {
            "symbol": "000001.SZ",
            "trade_date": date(2024, 1, 3),
            "close": 10.0,
            "is_suspended": False,
            "limit_up": 11.0,
            "limit_down": 9.0,
        }
    )
    config = AppConfig(commission_rate=0.001, min_commission=5.0, stamp_duty_rate=0.001)
    engine = BacktestEngine(config)
    order = Order(symbol="000001.SZ", side=OrderSide.SELL, quantity=1000, price=10.0)

    result = engine.execute_order(order, bar, cash=0, positions={})

    assert result.fill is not None
    assert result.fill.commission == 10.0
    assert result.fill.stamp_duty == 10.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_backtest.py -v`

Expected: FAIL because backtest engine does not exist.

- [ ] **Step 3: Implement execution rules**

```python
# src/aquant/backtest/engine.py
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
        if order.side == OrderSide.BUY and bar.get("limit_up") is not None and order.price >= float(bar["limit_up"]):
            return ExecutionResult(None, "limit_up_buy_blocked", "cannot buy at limit-up")
        if order.side == OrderSide.SELL and bar.get("limit_down") is not None and order.price <= float(bar["limit_down"]):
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
```

```python
# src/aquant/backtest/__init__.py
from .engine import BacktestEngine, ExecutionResult

__all__ = ["BacktestEngine", "ExecutionResult"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_backtest.py -v`

Expected: PASS.

- [ ] **Step 5: Add follow-up failing test for T+1**

```python
from aquant.models import Position


def test_backtest_blocks_same_day_sell_when_available_quantity_is_zero():
    bar = pd.Series(
        {
            "symbol": "000001.SZ",
            "trade_date": date(2024, 1, 2),
            "close": 10.0,
            "is_suspended": False,
            "limit_up": 11.0,
            "limit_down": 9.0,
        }
    )
    engine = BacktestEngine(AppConfig())
    order = Order(symbol="000001.SZ", side=OrderSide.SELL, quantity=100, price=10.0)
    positions = {
        "000001.SZ": Position(
            symbol="000001.SZ",
            quantity=100,
            available_quantity=0,
            cost_basis=10.0,
            last_price=10.0,
        )
    }

    result = engine.execute_order(order, bar, cash=10000, positions=positions)

    assert result.fill is None
    assert result.reason_code == "t_plus_one_blocked"
```

- [ ] **Step 6: Run test to verify T+1 test fails**

Run: `python -m pytest tests/test_backtest.py::test_backtest_blocks_same_day_sell_when_available_quantity_is_zero -v`

Expected: FAIL because sell availability is not checked.

- [ ] **Step 7: Implement minimal T+1 check**

Add before sell limit-down check:

```python
        if order.side == OrderSide.SELL:
            position = positions.get(order.symbol)
            if position is not None and order.quantity > position.available_quantity:
                return ExecutionResult(None, "t_plus_one_blocked", "sell quantity exceeds available T+1 quantity")
```

- [ ] **Step 8: Run all backtest tests**

Run: `python -m pytest tests/test_backtest.py -v`

Expected: PASS.

- [ ] **Step 9: Commit**

Run: `git add src/aquant/backtest tests/test_backtest.py && git commit -m "feat: add a-share backtest execution rules"`

## Task 7: Paper Broker And QMT Safety Boundary

**Files:**
- Create: `src/aquant/broker/__init__.py`
- Create: `src/aquant/broker/base.py`
- Create: `src/aquant/broker/paper.py`
- Create: `src/aquant/broker/qmt.py`
- Test: `tests/test_broker.py`

- [ ] **Step 1: Write failing broker tests**

```python
import pytest

from aquant.broker.paper import PaperBroker
from aquant.broker.qmt import QmtBroker
from aquant.config import AppConfig, TradingMode
from aquant.models import Order, OrderSide, OrderStatus


def test_paper_broker_accepts_and_records_orders():
    broker = PaperBroker(cash=100000)
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    accepted = broker.submit_order(order)

    assert accepted.status == OrderStatus.ACCEPTED
    assert broker.orders[-1].symbol == "000001.SZ"


def test_qmt_broker_blocks_live_submit_without_confirmation():
    broker = QmtBroker(AppConfig(trading_mode=TradingMode.LIVE, live_order_enabled=True))
    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=10)

    with pytest.raises(PermissionError):
        broker.submit_order(order)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_broker.py -v`

Expected: FAIL because broker modules do not exist.

- [ ] **Step 3: Implement broker protocol, paper broker, and QMT guard**

```python
# src/aquant/broker/base.py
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
```

```python
# src/aquant/broker/paper.py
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
```

```python
# src/aquant/broker/qmt.py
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
            raise PermissionError("live QMT order submission requires explicit config and runtime confirmation")
        raise NotImplementedError("wire this method to local QMT / miniQMT APIs only in a controlled environment")
```

```python
# src/aquant/broker/__init__.py
from .base import Broker
from .paper import PaperBroker
from .qmt import QmtBroker

__all__ = ["Broker", "PaperBroker", "QmtBroker"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_broker.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add src/aquant/broker tests/test_broker.py && git commit -m "feat: add paper broker and qmt safety boundary"`

## Task 8: Reporting Metrics

**Files:**
- Create: `src/aquant/reporting/__init__.py`
- Create: `src/aquant/reporting/metrics.py`
- Test: `tests/test_reporting.py`

- [ ] **Step 1: Write failing reporting tests**

```python
import pandas as pd

from aquant.reporting.metrics import summarize_returns


def test_summarize_returns_calculates_total_return_and_drawdown():
    equity = pd.Series([100.0, 110.0, 105.0, 120.0])

    metrics = summarize_returns(equity)

    assert metrics["total_return"] == 0.2
    assert round(metrics["max_drawdown"], 4) == -0.0455


def test_summarize_returns_handles_empty_equity():
    metrics = summarize_returns(pd.Series([], dtype=float))

    assert metrics["total_return"] == 0.0
    assert metrics["max_drawdown"] == 0.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_reporting.py -v`

Expected: FAIL because reporting module does not exist.

- [ ] **Step 3: Implement metrics**

```python
# src/aquant/reporting/metrics.py
from __future__ import annotations

import pandas as pd


def summarize_returns(equity: pd.Series) -> dict[str, float]:
    if equity.empty:
        return {
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "volatility": 0.0,
            "sharpe": 0.0,
        }
    total_return = float(equity.iloc[-1] / equity.iloc[0] - 1)
    running_max = equity.cummax()
    drawdown = equity / running_max - 1
    returns = equity.pct_change().dropna()
    volatility = float(returns.std() * (252 ** 0.5)) if not returns.empty else 0.0
    sharpe = float((returns.mean() / returns.std()) * (252 ** 0.5)) if len(returns) > 1 and returns.std() != 0 else 0.0
    return {
        "total_return": round(total_return, 6),
        "max_drawdown": round(float(drawdown.min()), 6),
        "volatility": round(volatility, 6),
        "sharpe": round(sharpe, 6),
    }
```

```python
# src/aquant/reporting/__init__.py
from .metrics import summarize_returns

__all__ = ["summarize_returns"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_reporting.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add src/aquant/reporting tests/test_reporting.py && git commit -m "feat: add reporting metrics"`

## Task 9: Minimal Local Dashboard

**Files:**
- Create: `src/aquant/app.py`
- Test: `tests/test_dashboard_contract.py`

- [ ] **Step 1: Write failing dashboard contract test**

```python
from pathlib import Path


def test_dashboard_shows_trading_mode_and_core_views():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    assert "Trading Mode" in source
    assert "Backtest" in source
    assert "Signals" in source
    assert "Portfolio" in source
    assert "Risk Logs" in source
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_contract.py -v`

Expected: FAIL because `src/aquant/app.py` does not exist.

- [ ] **Step 3: Implement dashboard shell**

```python
# src/aquant/app.py
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from aquant.config import AppConfig, TradingMode


st.set_page_config(page_title="AQuant", layout="wide")

config = AppConfig(
    trading_mode=TradingMode(st.sidebar.selectbox("Trading Mode", ["paper", "live"], index=0))
)

st.sidebar.metric("Mode", config.trading_mode.value.upper())
if config.trading_mode == TradingMode.LIVE:
    st.sidebar.error("Live mode is guarded. Real QMT submission still requires explicit config and runtime confirmation.")
else:
    st.sidebar.success("Paper mode")

tabs = st.tabs(["Overview", "Backtest", "Signals", "Portfolio", "Risk Logs", "Settings"])

with tabs[0]:
    st.subheader("Overview")
    col1, col2, col3 = st.columns(3)
    col1.metric("Data Provider", config.data_provider.value)
    col2.metric("Initial Cash", f"{config.initial_cash:,.0f}")
    col3.metric("Max Exposure", f"{config.max_total_exposure:.0%}")

with tabs[1]:
    st.subheader("Backtest")
    equity = pd.DataFrame({"day": [1, 2, 3], "equity": [1_000_000, 1_010_000, 1_006_000]})
    st.plotly_chart(px.line(equity, x="day", y="equity"), use_container_width=True)

with tabs[2]:
    st.subheader("Signals")
    st.dataframe(pd.DataFrame(columns=["symbol", "signal", "target_weight", "reason"]), use_container_width=True)

with tabs[3]:
    st.subheader("Portfolio")
    st.dataframe(pd.DataFrame(columns=["symbol", "quantity", "available", "market_value"]), use_container_width=True)

with tabs[4]:
    st.subheader("Risk Logs")
    st.dataframe(pd.DataFrame(columns=["symbol", "reason_code", "message"]), use_container_width=True)

with tabs[5]:
    st.subheader("Settings")
    st.write(config.model_dump())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_contract.py -v`

Expected: PASS.

- [ ] **Step 5: Run dashboard smoke check**

Run: `streamlit run src/aquant/app.py`

Expected: Local dashboard opens with Overview, Backtest, Signals, Portfolio, Risk Logs, and Settings tabs. Trading Mode is visible in the sidebar.

- [ ] **Step 6: Commit**

Run: `git add src/aquant/app.py tests/test_dashboard_contract.py && git commit -m "feat: add local dashboard shell"`

## Task 10: Integration Smoke Test And Documentation

**Files:**
- Modify: `README.md`
- Create: `tests/test_system_smoke.py`

- [ ] **Step 1: Write failing smoke test**

```python
from aquant.broker.paper import PaperBroker
from aquant.config import AppConfig
from aquant.data.providers import FixtureProvider
from aquant.models import Order, OrderSide, OrderStatus
from aquant.risk.rules import RiskEngine
from aquant.strategy.moving_average import MovingAverageStrategy


def test_fixture_strategy_risk_paper_broker_flow():
    config = AppConfig(max_position_pct=0.2)
    provider = FixtureProvider()
    bars = provider.daily_bars("000001.SZ", "2024-01-01", "2024-03-01")
    strategy = MovingAverageStrategy(short_window=3, long_window=5, target_weight=0.1)
    signals = strategy.generate(bars)
    broker = PaperBroker(cash=config.initial_cash)
    risk = RiskEngine(config)

    order = Order(symbol="000001.SZ", side=OrderSide.BUY, quantity=1000, price=float(bars.iloc[-1]["close"]))
    result = risk.check_order(order, cash=broker.get_cash(), positions=broker.get_positions())

    assert isinstance(signals, list)
    assert result.allowed is True
    assert broker.submit_order(order).status == OrderStatus.ACCEPTED
```

- [ ] **Step 2: Run smoke test**

Run: `python -m pytest tests/test_system_smoke.py -v`

Expected: PASS after prior tasks are complete.

- [ ] **Step 3: Update README with actual commands and structure**

```markdown
## Project Structure

- `src/aquant/data` - data providers and local cache
- `src/aquant/strategy` - strategy interface and examples
- `src/aquant/backtest` - A-share execution rules
- `src/aquant/risk` - risk checks
- `src/aquant/broker` - paper broker and QMT boundary
- `src/aquant/reporting` - metrics
- `src/aquant/app.py` - local dashboard

## Verification

```powershell
python -m pytest
streamlit run src/aquant/app.py
```

## Trading Safety

The QMT / miniQMT adapter is guarded by default. Live submission requires:

1. `trading_mode = live`
2. `live_order_enabled = true`
3. `live_runtime_confirmed = true`

Paper trading remains the default.
```

- [ ] **Step 4: Run all tests**

Run: `python -m pytest -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Run: `git add README.md tests/test_system_smoke.py && git commit -m "test: add system smoke coverage"`

## Verification

Final verification commands:

- `python -m pytest -v`
- `streamlit run src/aquant/app.py`

Expected final state:

- All tests pass.
- Dashboard starts locally.
- Trading mode is visible.
- Paper mode is default.
- QMT live order submission is blocked unless all safety flags are explicitly enabled.

## Plan Self-Review

- Spec coverage: covered data, strategy, backtest, risk, broker/QMT safety, reporting, dashboard, tests, and docs.
- Blocked-keyword scan: no blocked planning keywords remain.
- Type consistency: shared model names are introduced before use and reused consistently across tasks.
- Scope control: first version avoids full live trading implementation, distributed services, and tick-level backtesting.

## Next Skill

Use `$superpower-subagents` or `$superpower-executing-plans` to implement this plan task-by-task.
