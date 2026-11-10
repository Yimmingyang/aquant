import builtins
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from aquant.config import DataProviderName
from aquant.data.cache import BarCache
from aquant.data.cache import cached_bars_cover_range
from aquant.data.providers import (
    AkshareProvider,
    FallbackMarketDataProvider,
    FixtureProvider,
    ThsFinancialApiProvider,
    TushareProvider,
    create_market_data_provider,
    create_resilient_market_data_provider,
    normalize_daily_bars,
)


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


def test_cache_round_trip_reuses_normalized_data():
    cache = BarCache(Path("data/cache/test_cache_round_trip"))
    bars = pd.DataFrame(
        [{"symbol": "000001.SZ", "trade_date": date(2024, 1, 2), "close": 10.5}]
    )

    cache.save("fixture", "000001.SZ", "1d", bars)
    loaded = cache.load("fixture", "000001.SZ", "1d")

    assert loaded is not None
    assert loaded.iloc[0]["symbol"] == "000001.SZ"


def test_cached_bars_cover_range_accepts_recent_trading_day_cache_for_today_request():
    cached = pd.DataFrame(
        [
            {"symbol": "000001.SZ", "trade_date": date(2026, 1, 1), "close": 9.8},
            {"symbol": "000001.SZ", "trade_date": date(2026, 6, 19), "close": 10.5},
            {"symbol": "000001.SZ", "trade_date": date(2026, 6, 22), "close": 10.8},
        ]
    )

    assert cached_bars_cover_range(
        cached,
        "2026-01-01",
        "2026-06-23",
        today=date(2026, 6, 23),
    )


def test_cached_bars_cover_range_rejects_stale_cache_for_old_historical_request():
    cached = pd.DataFrame(
        [{"symbol": "000001.SZ", "trade_date": date(2024, 1, 2), "close": 10.5}]
    )

    assert not cached_bars_cover_range(
        cached,
        "2024-01-01",
        "2024-03-01",
        today=date(2026, 6, 23),
    )


def test_fixture_provider_returns_requested_symbol():
    provider = FixtureProvider()

    bars = provider.daily_bars("000001.SZ", "2024-01-01", "2024-01-05")

    assert set(bars["symbol"]) == {"000001.SZ"}


class FakeAkshareClient:
    def __init__(self):
        self.calls = []

    def stock_zh_a_hist(self, **kwargs):
        self.calls.append(kwargs)
        return pd.DataFrame(
            [
                {
                    "日期": "2024-01-02",
                    "股票代码": "000001",
                    "开盘": 10.0,
                    "最高": 11.0,
                    "最低": 9.5,
                    "收盘": 10.6,
                    "成交量": 12345,
                    "成交额": 987654.0,
                }
            ]
        )


class FakeAkshareClientWithChineseColumns:
    def stock_zh_a_hist(self, **kwargs):
        return pd.DataFrame(
            [
                {
                    "日期": "2024-01-02",
                    "股票代码": "000001",
                    "开盘": 10.0,
                    "最高": 11.0,
                    "最低": 9.5,
                    "收盘": 10.6,
                    "成交量": 12345,
                    "成交额": 987654.0,
                }
            ]
        )


class FakeAkshareClientWithDailyFallback:
    def __init__(self):
        self.hist_calls = []
        self.daily_calls = []

    def stock_zh_a_hist(self, **kwargs):
        self.hist_calls.append(kwargs)
        raise ConnectionError("eastmoney disconnected")

    def stock_zh_a_daily(self, **kwargs):
        self.daily_calls.append(kwargs)
        return pd.DataFrame(
            [
                {
                    "date": "2024-01-02",
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.5,
                    "close": 10.6,
                    "volume": 1234500,
                    "amount": 9876540.0,
                }
            ]
        )


def test_akshare_provider_formats_request_and_normalizes_daily_bars():
    client = FakeAkshareClient()
    provider = AkshareProvider(client=client)

    bars = provider.daily_bars("000001.SZ", "2024-01-02", "2024-01-05")

    assert client.calls == [
        {
            "symbol": "000001",
            "period": "daily",
            "start_date": "20240102",
            "end_date": "20240105",
            "adjust": "qfq",
        }
    ]
    assert bars.iloc[0]["symbol"] == "000001.SZ"
    assert bars.iloc[0]["trade_date"] == date(2024, 1, 2)
    assert bars.iloc[0]["open"] == 10.0
    assert bars.iloc[0]["close"] == 10.6
    assert bars.iloc[0]["volume"] == 12345
    assert bars.iloc[0]["amount"] == 987654.0


def test_akshare_provider_accepts_real_chinese_columns():
    provider = AkshareProvider(client=FakeAkshareClientWithChineseColumns())

    bars = provider.daily_bars("000001.SZ", "2024-01-02", "2024-01-05")

    assert bars.iloc[0]["symbol"] == "000001.SZ"
    assert bars.iloc[0]["trade_date"] == date(2024, 1, 2)
    assert bars.iloc[0]["open"] == 10.0
    assert bars.iloc[0]["close"] == 10.6


def test_akshare_provider_falls_back_to_sina_daily_when_hist_endpoint_disconnects():
    client = FakeAkshareClientWithDailyFallback()
    provider = AkshareProvider(client=client)

    bars = provider.daily_bars("600519.SH", "2024-01-02", "2024-01-05")

    assert client.hist_calls[0]["symbol"] == "600519"
    assert client.daily_calls == [
        {
            "symbol": "sh600519",
            "start_date": "20240102",
            "end_date": "20240105",
            "adjust": "qfq",
        }
    ]
    assert bars.iloc[0]["symbol"] == "600519.SH"
    assert bars.iloc[0]["close"] == 10.6


def test_akshare_provider_reports_missing_optional_dependency(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "akshare":
            raise ImportError("missing akshare")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    provider = AkshareProvider(client=None)

    with pytest.raises(RuntimeError, match="akshare"):
        provider.daily_bars("000001.SZ", "2024-01-02", "2024-01-05")


def test_create_market_data_provider_resolves_akshare_and_fixture():
    assert isinstance(create_market_data_provider(DataProviderName.FIXTURE), FixtureProvider)
    assert isinstance(create_market_data_provider(DataProviderName.AKSHARE), AkshareProvider)


class FakeTusharePro:
    def __init__(self):
        self.calls = []

    def daily(self, **kwargs):
        self.calls.append(kwargs)
        return pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20240102",
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.5,
                    "close": 10.6,
                    "vol": 123.45,
                    "amount": 9876.54,
                }
            ]
        )


def test_tushare_provider_formats_request_and_normalizes_daily_bars():
    client = FakeTusharePro()
    provider = TushareProvider(client=client, token="test-token")

    bars = provider.daily_bars("000001.SZ", "2024-01-02", "2024-01-05")

    assert client.calls == [
        {
            "ts_code": "000001.SZ",
            "start_date": "20240102",
            "end_date": "20240105",
        }
    ]
    assert bars.iloc[0]["symbol"] == "000001.SZ"
    assert bars.iloc[0]["trade_date"] == date(2024, 1, 2)
    assert bars.iloc[0]["volume"] == 123450.0
    assert bars.iloc[0]["amount"] == 9876540.0


def test_create_market_data_provider_resolves_tushare():
    assert isinstance(
        create_market_data_provider(DataProviderName.TUSHARE, tushare_token="test-token"),
        TushareProvider,
    )


def test_create_market_data_provider_resolves_us_stock():
    from aquant.data.providers import YahooUsStockProvider

    assert isinstance(create_market_data_provider(DataProviderName.US_STOCK), YahooUsStockProvider)


def test_futu_us_stock_provider_normalizes_us_bars_and_quotes():
    from aquant.data.providers import FutuUsStockProvider

    class FakeApi:
        RET_OK = 0

        class KLType:
            K_DAY = "K_DAY"

        class AuType:
            QFQ = "QFQ"

        class SubType:
            QUOTE = "QUOTE"

    class FakeContext:
        closed = False

        def request_history_kline(self, code, **kwargs):
            assert code == "US.AAPL"
            assert kwargs["ktype"] == "K_DAY"
            return 0, pd.DataFrame([{
                "time_key": "2026-10-08 16:00:00", "open": 250, "high": 255,
                "low": 249, "close": 254, "volume": 1000, "turnover": 254000,
            }]), None

        def subscribe(self, codes, subtypes, subscribe_push=False):
            assert codes == ["US.AAPL"]
            assert subtypes == ["QUOTE"]
            return 0, ""

        def get_stock_quote(self, codes):
            return 0, pd.DataFrame([{
                "last_price": 255, "prev_close_price": 254, "high_price": 256,
                "low_price": 250, "volume": 2000, "turnover": 510000, "name": "Apple",
            }])

        def close(self):
            self.closed = True

    contexts = []

    def make_context(host, port):
        assert (host, port) == ("127.0.0.1", 11111)
        context = FakeContext()
        contexts.append(context)
        return context

    provider = FutuUsStockProvider(host="127.0.0.1", context_factory=make_context, api=FakeApi())
    bars = provider.daily_bars("AAPL", "2026-10-01", "2026-10-09")
    quote = provider.quote("US.AAPL")

    assert bars.iloc[0]["symbol"] == "AAPL"
    assert bars.iloc[0]["close"] == 254
    assert quote and quote["latestClose"] == 255
    assert all(context.closed for context in contexts)


class FakeYahooResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "chart": {
                "result": [
                    {
                        "timestamp": [1704153600, 1704240000],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [187.15, 184.22],
                                    "high": [188.44, 185.88],
                                    "low": [183.89, 183.43],
                                    "close": [185.64, 184.25],
                                    "volume": [82488700, 58414500],
                                }
                            ]
                        },
                    }
                ]
            }
        }


class FakeYahooSession:
    def __init__(self):
        self.calls = []

    def get(self, url, *, params, timeout):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        return FakeYahooResponse()


class FakeYahooRateLimitedSession:
    def __init__(self):
        self.calls = []

    def get(self, url, *, params=None, timeout):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if "query1.finance.yahoo.com" in url:
            raise RuntimeError("429")
        return type(
            "FakeStooqResponse",
            (),
            {
                "text": "Date,Open,High,Low,Close,Volume\n2024-01-02,187.15,188.44,183.89,185.64,82488700\n",
                "raise_for_status": lambda self: None,
            },
        )()


class FakeAllExternalSourcesBlockedSession:
    def get(self, url, *, params=None, timeout):
        raise RuntimeError("blocked")


def test_yahoo_us_stock_provider_requests_chart_and_normalizes_daily_bars():
    from aquant.data.providers import YahooUsStockProvider

    session = FakeYahooSession()
    provider = YahooUsStockProvider(session=session)

    bars = provider.daily_bars("AAPL", "2024-01-02", "2024-01-04")

    assert session.calls[0]["url"] == "https://query1.finance.yahoo.com/v8/finance/chart/AAPL"
    assert session.calls[0]["params"]["interval"] == "1d"
    assert bars.iloc[0]["symbol"] == "AAPL"
    assert bars.iloc[0]["open"] == 187.15
    assert bars.iloc[-1]["close"] == 184.25


def test_yahoo_us_stock_provider_falls_back_to_stooq_when_yahoo_is_limited():
    from aquant.data.providers import YahooUsStockProvider

    session = FakeYahooRateLimitedSession()
    provider = YahooUsStockProvider(session=session)

    bars = provider.daily_bars("AAPL", "2024-01-02", "2024-01-04")

    assert session.calls[1]["url"] == "https://stooq.com/q/d/l/"
    assert session.calls[1]["params"] == {"s": "aapl.us", "d1": "20240102", "d2": "20240104", "i": "d"}
    assert bars.iloc[0]["symbol"] == "AAPL"
    assert bars.iloc[0]["close"] == 185.64


def test_yahoo_us_stock_provider_falls_back_to_akshare_when_web_sources_fail(monkeypatch):
    from aquant.data.providers import YahooUsStockProvider

    class FakeAkshare:
        def stock_us_daily(self, symbol, adjust=""):
            assert symbol == "AAPL"
            return pd.DataFrame(
                [
                    {
                        "date": "2024-01-02",
                        "open": 187.15,
                        "high": 188.44,
                        "low": 183.89,
                        "close": 185.64,
                        "volume": 82488700,
                    }
                ]
            )

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "akshare":
            return FakeAkshare()
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    provider = YahooUsStockProvider(session=FakeAllExternalSourcesBlockedSession())

    bars = provider.daily_bars("AAPL", "2024-01-02", "2024-01-04")

    assert bars.iloc[0]["symbol"] == "AAPL"
    assert bars.iloc[0]["close"] == 185.64


class FakeFuyaoResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeFuyaoSession:
    def __init__(self):
        self.calls = []

    def get(self, url, *, params, headers, timeout):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        if url.endswith("/api/a-share/prices/snapshot"):
            return FakeFuyaoResponse(
                {
                    "code": 0,
                    "message": "success",
                    "request_id": "test-snapshot",
                    "data": {
                        "item": [
                            {
                                "thscode": "000001.SH",
                                "last_price": 4096.14,
                                "price_change_ratio_pct": -0.24621,
                                "turnover": 972783680000,
                            },
                            {
                                "thscode": "399001.SZ",
                                "last_price": 15906.566,
                                "price_change_ratio_pct": 0.330323,
                                "turnover": 1112849660000,
                            },
                        ]
                    },
                }
            )
        return FakeFuyaoResponse(
            {
                "code": 0,
                "message": "success",
                "request_id": "test-request",
                "data": {
                    "item": [
                        {
                            "thscode": "600519.SH",
                            "date_ms": 1704153600000,
                            "open": 100.0,
                            "high": 110.0,
                            "low": 99.0,
                            "close": 108.0,
                            "volume": 1200,
                            "amount": 129600.0,
                            "adj_factor": 1.2,
                            "limit_up": 118.8,
                            "limit_down": 97.2,
                        }
                    ]
                },
            }
        )


def test_ths_financial_api_provider_requests_historical_bars_and_normalizes_response():
    session = FakeFuyaoSession()
    provider = ThsFinancialApiProvider(token="secret-token", session=session)

    bars = provider.daily_bars("600519.SH", "2024-01-02", "2024-01-05")

    assert session.calls == [
        {
            "url": "https://fuyao.aicubes.cn/api/a-share/prices/historical",
            "params": {
                "thscode": "600519.SH",
                "interval": "1d",
                "start": 1704153600000,
                "end": 1704412800000,
                "adjust": "forward",
            },
            "headers": {"X-api-key": "secret-token"},
            "timeout": 30,
        }
    ]
    assert bars.iloc[0]["symbol"] == "600519.SH"
    assert bars.iloc[0]["trade_date"] == date(2024, 1, 2)
    assert bars.iloc[0]["open"] == 100.0
    assert bars.iloc[0]["close"] == 108.0
    assert bars.iloc[0]["volume"] == 1200
    assert bars.iloc[0]["amount"] == 129600.0
    assert bars.iloc[0]["adj_factor"] == 1.2
    assert not bars.iloc[0]["is_suspended"]


def test_ths_financial_api_provider_rejects_missing_token(monkeypatch):
    monkeypatch.delenv("FUYAO_TOKEN", raising=False)
    monkeypatch.delenv("FUYAO_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)
    provider = ThsFinancialApiProvider(token=None, session=FakeFuyaoSession())

    with pytest.raises(RuntimeError, match="FUYAO_TOKEN"):
        provider.daily_bars("600519.SH", "2024-01-02", "2024-01-05")


def test_create_market_data_provider_resolves_ths_financial_api():
    assert isinstance(
        create_market_data_provider(DataProviderName.THS_API, fuyao_token="test-token"),
        ThsFinancialApiProvider,
    )


def test_ths_financial_api_provider_requests_index_snapshot_and_normalizes_market_overview():
    session = FakeFuyaoSession()
    provider = ThsFinancialApiProvider(token="secret-token", session=session)

    overview = provider.index_snapshot(
        {
            "上证指数": "000001.SH",
            "深证成指": "399001.SZ",
        }
    )

    assert session.calls[0] == {
        "url": "https://fuyao.aicubes.cn/api/a-share/prices/snapshot",
        "params": {"thscodes": "000001.SH,399001.SZ"},
        "headers": {"X-api-key": "secret-token"},
        "timeout": 30,
    }
    assert overview.to_dict("records") == [
        {"名称": "上证指数", "最新价": 4096.14, "涨跌幅": -0.24621, "成交额": 9727.8368},
        {"名称": "深证成指", "最新价": 15906.566, "涨跌幅": 0.330323, "成交额": 11128.4966},
    ]


class AlwaysFailProvider:
    name = "broken"

    def daily_bars(self, symbol, start, end):
        raise RuntimeError("source unavailable")


def test_fallback_market_data_provider_uses_next_source_when_primary_fails():
    fallback = FakeTusharePro()
    provider = FallbackMarketDataProvider(
        [AlwaysFailProvider(), TushareProvider(client=fallback, token="test-token")]
    )

    bars = provider.daily_bars("000001.SZ", "2024-01-02", "2024-01-05")

    assert bars.iloc[0]["symbol"] == "000001.SZ"
    assert fallback.calls[0]["ts_code"] == "000001.SZ"


def test_resilient_provider_adds_tushare_after_akshare_when_token_exists():
    provider = create_resilient_market_data_provider(DataProviderName.AKSHARE, tushare_token="test-token")

    assert isinstance(provider, FallbackMarketDataProvider)
    assert [source.name for source in provider.sources] == ["akshare", "tushare"]


def test_resilient_provider_uses_ths_then_tushare_then_akshare_when_all_tokens_exist():
    provider = create_resilient_market_data_provider(
        DataProviderName.THS_API,
        tushare_token="tushare-token",
        fuyao_token="fuyao-token",
    )

    assert isinstance(provider, FallbackMarketDataProvider)
    assert [source.name for source in provider.sources] == ["ths_api", "tushare", "akshare"]


def test_resilient_provider_uses_fixture_only_when_explicitly_allowed():
    provider = create_resilient_market_data_provider(
        DataProviderName.THS_API,
        tushare_token="tushare-token",
        fuyao_token="fuyao-token",
        include_fixture=True,
    )

    assert isinstance(provider, FallbackMarketDataProvider)
    assert [source.name for source in provider.sources][-1] == "fixture"
