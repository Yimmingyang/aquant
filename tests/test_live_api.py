from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest

from aquant import live_api
from aquant.portfolio.store import PortfolioStore


def make_db_path() -> Path:
    root = Path("data") / "test-dbs" / "live-api"
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{uuid4().hex}.db"


class FakeProvider:
    def __init__(self, token: str, timeout: int = 10):
        self.token = token
        self.timeout = timeout

    def index_snapshot(self, index_codes: dict[str, str]) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "name": "上证指数",
                    "price": 4096.14,
                    "pct": -0.24,
                    "amount": 5120.5,
                }
            ]
        )


def test_live_api_market_overview_items_uses_server_side_token(monkeypatch):
    monkeypatch.setenv("FUYAO_TOKEN", "secret-token")
    monkeypatch.setattr(live_api, "ThsFinancialApiProvider", FakeProvider)
    live_api._CACHE["expires_at"] = 0.0

    items = live_api.market_overview_items()

    assert items == [{"name": "上证指数", "price": 4096.14, "pct": -0.24, "amount": 5120.5}]
    assert "secret-token" not in str(items)


def test_live_api_market_overview_items_falls_back_without_token(monkeypatch):
    monkeypatch.delenv("FUYAO_TOKEN", raising=False)
    monkeypatch.delenv("FUYAO_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    live_api._CACHE["expires_at"] = 0.0

    items = live_api.market_overview_items()

    assert items
    assert {"name", "price", "pct", "amount"} <= set(items[0])


def test_live_api_hot_stocks_items_returns_fast_fallback(monkeypatch):
    monkeypatch.delenv("FUYAO_TOKEN", raising=False)
    monkeypatch.delenv("FUYAO_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    live_api._HOT_CACHE["expires_at"] = 0.0

    items = live_api.hot_stocks_items()

    assert items
    assert {"symbol", "name", "price", "pct", "amount"} <= set(items[0])


def test_live_api_hot_stocks_items_reads_gem_rows_from_paged_ths_snapshot(monkeypatch):
    monkeypatch.setenv("FUYAO_TOKEN", "secret-token")
    live_api._HOT_CACHE["expires_at"] = 0.0

    class FakeProvider:
        def __init__(self, token: str, timeout: int = 8):
            self.token = token
            self.timeout = timeout

        def market_snapshot_page(self, limit: int = 100, offset: int = 0):
            if offset == 0:
                return [
                    {"thscode": "000001.SZ", "ticker": "000001", "last_price": 10.23, "price_change_ratio_pct": -1.82, "turnover": 100000000},
                ]
            if offset == 300:
                return [
                    {"thscode": "300750.SZ", "ticker": "300750", "last_price": 199.5, "price_change_ratio_pct": 3.21, "turnover": 5200000000},
                    {"thscode": "300059.SZ", "ticker": "300059", "last_price": 15.8, "price_change_ratio_pct": 1.18, "turnover": 3100000000},
                ]
            return []

        def tickers_search(self, query: str, limit: int = 1):
            return [{"name": "宁德时代" if query == "300750" else "东方财富"}]

    monkeypatch.setattr(live_api, "ThsFinancialApiProvider", FakeProvider)

    items = live_api.hot_stocks_items()

    assert items[0]["symbol"] == "300750.SZ"
    assert items[0]["name"] == "宁德时代"
    assert items[0]["amount"] == 52.0


def test_live_api_portfolio_summary_payload_is_public_safe():
    payload = live_api.portfolio_summary_payload()

    assert {"totalAsset", "todayPnl", "holdingCount", "riskScore"} <= set(payload)


def test_live_api_strategy_catalog_payload_has_descriptions():
    payload = live_api.strategy_catalog_payload()

    assert payload
    assert {"name", "type", "description", "signals"} <= set(payload[0])


def test_live_api_symbol_search_matches_code_and_name():
    by_code = live_api.symbol_search_payload("000001")
    by_name = live_api.symbol_search_payload("平安")

    assert any(item["symbol"] == "000001.SZ" for item in by_code)
    assert any("平安" in item["name"] for item in by_name)


def test_live_api_authenticate_payload_returns_account_token():
    store = PortfolioStore(make_db_path())
    store.bootstrap_admin("admin", "admin")

    payload = live_api.authenticate_payload("admin", "admin", store=store)

    assert payload["ok"] is True
    assert payload["account"]["username"] == "admin"
    assert payload["token"]


def test_live_api_account_token_rejects_tampering():
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    token = live_api.issue_account_token(account)
    encoded, signature = token.rsplit(".", maxsplit=1)
    tampered = f"{encoded[:-1]}X.{signature}"

    with pytest.raises(PermissionError):
        live_api.account_from_token(tampered, store=store)


def test_live_api_holding_payload_returns_real_portfolio_summary():
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    store.upsert_holding(account.id, "000001.SZ", "平安银行", cost_price=10, quantity=200)
    token = live_api.issue_account_token(account)

    payload = live_api.holdings_payload(token, store=store, prices={"000001.SZ": 12.0})

    assert payload["account"]["username"] == "admin"
    assert payload["summary"]["totalAsset"] == 2400.0
    assert payload["holdings"][0]["股票名称"] == "平安银行"
    assert payload["advice"][0]["股票代码"] == "000001.SZ"


def test_live_api_upsert_holding_payload_saves_quantity_as_shares():
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    token = live_api.issue_account_token(account)

    payload = live_api.upsert_holding_payload(
        token,
        {
            "symbol": "002402.SZ",
            "name": "和而泰",
            "costPrice": 34,
            "quantity": 1100,
            "takeProfitPrice": 42,
            "stopLossPrice": 30,
            "note": "测试",
        },
        store=store,
        prices={"002402.SZ": 35.0},
    )

    assert payload["ok"] is True
    saved = store.list_holdings(account.id)[0]
    assert saved.quantity == 1100
    assert saved.take_profit_price == 42


def test_live_api_upsert_holding_payload_normalizes_plain_code(monkeypatch):
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    token = live_api.issue_account_token(account)

    monkeypatch.setattr(
        live_api,
        "symbol_search_payload",
        lambda query, limit=12: [{"symbol": "002402.SZ", "name": "HeTai", "market": "A"}],
    )

    payload = live_api.upsert_holding_payload(
        token,
        {
            "symbol": "002402",
            "name": "",
            "costPrice": 34,
            "quantity": 1100,
            "takeProfitPrice": None,
            "stopLossPrice": None,
            "note": "test",
        },
        store=store,
        prices={"002402.SZ": 23.5},
    )

    assert payload["ok"] is True
    saved = store.list_holdings(account.id)[0]
    assert saved.symbol == "002402.SZ"
    assert saved.name == "HeTai"


def test_live_api_delete_holding_payload_removes_holding():
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    store.upsert_holding(account.id, "002402.SZ", "和而泰", cost_price=34, quantity=1100)
    token = live_api.issue_account_token(account)

    payload = live_api.delete_holding_payload(token, "002402.SZ", store=store, prices={})

    assert payload["ok"] is True
    assert store.list_holdings(account.id) == []
    assert payload["holdings"] == []


def test_live_api_watchlist_payload_round_trips_items():
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    token = live_api.issue_account_token(account)

    created = live_api.add_watchlist_payload(
        token,
        {"symbol": "300750.SZ", "name": "宁德时代", "tag": "策略候选池"},
        store=store,
    )
    deleted = live_api.delete_watchlist_payload(token, "300750.SZ", store=store)

    assert created["ok"] is True
    assert created["items"][0]["symbol"] == "300750.SZ"
    assert deleted["ok"] is True
    assert deleted["items"] == []


def test_live_api_bars_payload_normalizes_kline_rows(monkeypatch):
    live_api._BARS_CACHE.clear()

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {"symbol": symbol, "trade_date": "2026-06-25", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 1000, "amount": 10500},
                    {"symbol": symbol, "trade_date": "2026-06-26", "open": 10.5, "high": 12, "low": 10, "close": 11.5, "volume": 2000, "amount": 23000},
                ]
            )

    monkeypatch.setattr(live_api, "create_market_data_provider", lambda *args, **kwargs: FakeProvider())

    payload = live_api.bars_payload("000001.SZ", "2026-06-01", "2026-06-26", "akshare")

    assert payload["symbol"] == "000001.SZ"
    assert payload["quote"]["latestClose"] == 11.5
    assert payload["bars"][0]["date"] == "2026-06-25"


def test_live_api_bars_payload_forces_ths_provider(monkeypatch):
    live_api._BARS_CACHE.clear()
    calls: list[str] = []

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "symbol": symbol,
                        "trade_date": "2026-06-26",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 1000,
                        "amount": 10500,
                    }
                ]
            )

    def fake_create_market_data_provider(provider_name: str, **kwargs):
        calls.append(provider_name)
        return FakeProvider()

    monkeypatch.setattr(live_api, "create_market_data_provider", fake_create_market_data_provider)

    live_api.bars_payload("000001.SZ", "2026-06-01", "2026-06-26", "akshare")

    assert calls == ["ths_api"]


def test_live_api_bars_payload_uses_short_cache(monkeypatch):
    live_api._BARS_CACHE.clear()
    calls = {"count": 0}

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            calls["count"] += 1
            return pd.DataFrame(
                [
                    {
                        "symbol": symbol,
                        "trade_date": "2026-06-26",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 1000,
                        "amount": 10500,
                    },
                ]
            )

    monkeypatch.setattr(live_api, "create_market_data_provider", lambda *args, **kwargs: FakeProvider())

    live_api.bars_payload("000001.SZ", "2026-06-01", "2026-06-26", "akshare")
    live_api.bars_payload("000001.SZ", "2026-06-01", "2026-06-26", "akshare")

    assert calls["count"] == 1


def test_live_api_strategy_analysis_payload_returns_action(monkeypatch):
    live_api._BARS_CACHE.clear()

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            dates = pd.date_range("2026-05-01", periods=40)
            closes = [10.0] * 35 + [11.0, 12.0, 13.0, 14.0, 15.0]
            return pd.DataFrame(
                {
                    "symbol": symbol,
                    "trade_date": dates.date,
                    "open": closes,
                    "high": [value + 0.5 for value in closes],
                    "low": [value - 0.5 for value in closes],
                    "close": closes,
                    "volume": [1000] * 40,
                    "amount": [10000] * 40,
                }
            )

    monkeypatch.setattr(live_api, "create_market_data_provider", lambda *args, **kwargs: FakeProvider())

    payload = live_api.strategy_analysis_payload("000001.SZ", "\u53cc\u5747\u7ebf\u8d8b\u52bf\u7b56\u7565", provider_name="ths_api")

    assert payload["action"] in {"\u7ee7\u7eed\u89c2\u5bdf", "\u504f\u5f3a\u89c2\u5bdf", "\u504f\u5f31\u89c2\u5bdf"}
    assert "MA5" in payload["reason"]

def test_live_api_backtest_payload_returns_equity_and_metrics(monkeypatch):
    live_api._BARS_CACHE.clear()

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            dates = pd.date_range("2026-05-01", periods=40)
            closes = [10 + index * 0.1 for index in range(40)]
            return pd.DataFrame(
                {
                    "symbol": symbol,
                    "trade_date": dates.date,
                    "open": closes,
                    "high": [value + 0.2 for value in closes],
                    "low": [value - 0.2 for value in closes],
                    "close": closes,
                    "volume": [1000] * 40,
                    "amount": [10000] * 40,
                }
            )

    monkeypatch.setattr(live_api, "create_market_data_provider", lambda *args, **kwargs: FakeProvider())

    payload = live_api.backtest_payload("000001.SZ", "双均线趋势策略", days=90)

    assert payload["symbol"] == "000001.SZ"
    assert {"totalReturn", "maxDrawdown", "trades", "winRate"} <= set(payload["metrics"])
    assert payload["equity"]


def test_live_api_optimizer_payload_returns_ranked_parameters(monkeypatch):
    live_api._BARS_CACHE.clear()

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            dates = pd.date_range("2026-01-01", periods=90)
            closes = [10 + index * 0.05 for index in range(90)]
            return pd.DataFrame(
                {
                    "symbol": symbol,
                    "trade_date": dates.date,
                    "open": closes,
                    "high": [value + 0.2 for value in closes],
                    "low": [value - 0.2 for value in closes],
                    "close": closes,
                    "volume": [1000] * 90,
                    "amount": [10000] * 90,
                }
            )

    monkeypatch.setattr(live_api, "create_market_data_provider", lambda *args, **kwargs: FakeProvider())

    payload = live_api.optimizer_payload("000001.SZ", days=180)

    assert payload["symbol"] == "000001.SZ"
    assert payload["results"]
    assert {"shortWindow", "longWindow", "returnPct", "trades"} <= set(payload["results"][0])


def test_live_api_journal_payload_round_trips_entries():
    store = PortfolioStore(make_db_path())
    account = store.bootstrap_admin("admin", "admin")
    token = live_api.issue_account_token(account)

    created = live_api.add_journal_payload(
        token,
        {"symbol": "000001.SZ", "title": "复盘", "content": "按计划执行。"},
        store=store,
    )
    listed = live_api.journal_payload(token, store=store)

    assert created["ok"] is True
    assert listed["items"][0]["title"] == "复盘"


def test_live_api_admin_payload_creates_account():
    store = PortfolioStore(make_db_path())
    admin = store.bootstrap_admin("admin", "admin")
    token = live_api.issue_account_token(admin)

    created = live_api.create_account_payload(
        token,
        {"username": "alice", "password": "alice-pass", "role": "user"},
        store=store,
    )
    listed = live_api.admin_accounts_payload(token, store=store)

    assert created["ok"] is True
    assert any(item["username"] == "alice" for item in listed["items"])


def test_live_api_symbol_search_supports_us_market_code_and_name():
    by_code = live_api.symbol_search_payload("AAPL", market="us")
    by_name = live_api.symbol_search_payload("NVIDIA", market="us")

    assert any(item["symbol"] == "AAPL" for item in by_code)
    assert any(item["symbol"] == "NVDA" for item in by_name)


def test_live_api_symbol_search_allows_direct_us_ticker_passthrough():
    matches = live_api.symbol_search_payload("PLTR", market="us")

    assert matches
    assert matches[0]["symbol"] == "PLTR"
    assert matches[0]["name"] == "PLTR"


def test_live_api_bars_payload_uses_us_provider_for_us_market(monkeypatch):
    live_api._BARS_CACHE.clear()
    calls: list[str] = []

    class FakeProvider:
        def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "symbol": symbol,
                        "trade_date": "2026-06-26",
                        "open": 200,
                        "high": 205,
                        "low": 198,
                        "close": 204,
                        "volume": 1200000,
                        "amount": 244800000,
                    }
                ]
            )

    def fake_create_market_data_provider(provider_name: str, **kwargs):
        calls.append(provider_name)
        return FakeProvider()

    monkeypatch.setattr(live_api, "create_market_data_provider", fake_create_market_data_provider)

    payload = live_api.bars_payload("AAPL", "2026-06-01", "2026-06-26", market="us")

    assert payload["symbol"] == "AAPL"
    assert calls == ["us_stock"]


def test_live_api_market_overview_items_supports_us_market():
    items = live_api.market_overview_items(market="us")

    names = {item["name"] for item in items}
    assert "S&P 500" in names
    assert "Nasdaq" in names


def test_live_api_hot_stocks_items_supports_us_market():
    items = live_api.hot_stocks_items(market="us")

    symbols = {item["symbol"] for item in items}
    assert "NVDA" in symbols
    assert "AAPL" in symbols
