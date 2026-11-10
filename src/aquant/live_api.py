from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pandas as pd

from aquant.analytics.portfolio import holding_strategy_advice, portfolio_summary
from aquant.analytics.stock import stock_quote_summary
from aquant.alerts.service import create_alert, list_alerts, pause_alert
from aquant.config import AppConfig, DataProviderName
from aquant.data.providers import FutuUsStockProvider, GlobalStockDataProvider, ThsFinancialApiProvider, create_market_data_provider
from aquant.market.realtime import intraday_unavailable
from aquant.market.contracts import unavailable_payload
from aquant.portfolio.store import Account, PortfolioStore
from aquant.paper_trading import STRATEGY_POLICY, PaperTradingStore
from aquant.paper_quote_cache import PaperQuoteCache
from aquant.research.signal_store import ResearchStore
from aquant.research.training import model_status
from aquant.strategy import BreakoutStrategy, MovingAverageStrategy, RSIStrategy, VolumeTrendStrategy
from aquant.strategy import AShareTrendMomentumStrategy
from aquant.strategy.consensus import build_consensus
from aquant.strategy.engine import build_a_share_engine_result
from aquant.strategy.advanced import ADVANCED_STRATEGY_DISPLAY_NAMES, ADVANCED_STRATEGY_SPECS, build_advanced_strategy, AdvancedAShareStrategy
from aquant.strategy.optimizer import optimize_moving_average
from aquant.research.us_quant import US_QUANT_TEST_SPEC, run_us_backtest, us_strategy_catalog, nautilus_runtime_status
from aquant.us_strategy_center import us_strategy_catalog as us_center_catalog
from aquant.us_strategy_service import USStrategyService


INDEX_CODES = {
    "上证指数": "000001.SH",
    "深证成指": "399001.SZ",
    "创业板指": "399006.SZ",
    "沪深300": "000300.SH",
    "中证500": "000905.SH",
    "中证1000": "000852.SH",
}

FALLBACK_ITEMS = [
    {"name": "上证指数", "price": 3028.5, "pct": 0.42, "amount": 4250.0},
    {"name": "深证成指", "price": 9630.2, "pct": 0.68, "amount": 5120.0},
    {"name": "创业板指", "price": 1898.3, "pct": -0.18, "amount": 2210.0},
    {"name": "沪深300", "price": 3588.6, "pct": 0.31, "amount": 2860.0},
    {"name": "中证500", "price": 5488.2, "pct": 0.77, "amount": 1980.0},
    {"name": "中证1000", "price": 5742.4, "pct": -0.36, "amount": 2460.0},
]

_CACHE: dict[str, object] = {"expires_at": 0.0, "items": FALLBACK_ITEMS, "source": "Fallback sample"}

FALLBACK_HOT_STOCKS = [
    {"symbol": "300750.SZ", "name": "宁德时代", "price": 189.2, "pct": 2.18, "amount": 42.5},
    {"symbol": "300059.SZ", "name": "东方财富", "price": 14.8, "pct": 1.62, "amount": 31.7},
    {"symbol": "300760.SZ", "name": "迈瑞医疗", "price": 286.4, "pct": -0.42, "amount": 18.9},
    {"symbol": "300015.SZ", "name": "爱尔眼科", "price": 11.3, "pct": 0.85, "amount": 15.4},
    {"symbol": "300124.SZ", "name": "汇川技术", "price": 58.6, "pct": 1.06, "amount": 13.2},
]

SYMBOL_CATALOG = [
    {"symbol": "000001.SZ", "name": "平安银行", "market": "A股"},
    {"symbol": "000002.SZ", "name": "万科A", "market": "A股"},
    {"symbol": "000063.SZ", "name": "中兴通讯", "market": "A股"},
    {"symbol": "000333.SZ", "name": "美的集团", "market": "A股"},
    {"symbol": "002402.SZ", "name": "和而泰", "market": "A股"},
    {"symbol": "002594.SZ", "name": "比亚迪", "market": "A股"},
    {"symbol": "300015.SZ", "name": "爱尔眼科", "market": "A股"},
    {"symbol": "300059.SZ", "name": "东方财富", "market": "A股"},
    {"symbol": "300124.SZ", "name": "汇川技术", "market": "A股"},
    {"symbol": "300750.SZ", "name": "宁德时代", "market": "A股"},
    {"symbol": "300760.SZ", "name": "迈瑞医疗", "market": "A股"},
    {"symbol": "600519.SH", "name": "贵州茅台", "market": "A股"},
    {"symbol": "601318.SH", "name": "中国平安", "market": "A股"},
]

STRATEGY_CATALOG = [
    {
        "name": "双均线趋势策略",
        "type": "趋势",
        "description": "用短期均线和长期均线判断趋势方向，适合顺势持有和趋势确认。",
        "signals": ["MA5 上穿 MA20", "价格站上中期均线", "趋势转弱时减仓"],
    },
    {
        "name": "突破策略",
        "type": "动量",
        "description": "观察股价是否突破近 N 日高点，适合强势股和题材延续行情。",
        "signals": ["突破近 60 日高点", "突破后成交量确认", "跌回突破位则失效"],
    },
    {
        "name": "RSI 反转策略",
        "type": "反转",
        "description": "用 RSI 判断超买超卖，适合震荡市场中的低吸和止盈提醒。",
        "signals": ["RSI 低于 30 观察低吸", "RSI 高于 70 观察止盈", "背离时提高权重"],
    },
    {
        "name": "放量趋势策略",
        "type": "量价",
        "description": "结合均线和成交量放大判断资金参与度，适合发现温和启动机会。",
        "signals": ["收盘站上均线", "成交量高于均量", "量价背离时警惕回撤"],
    },
]

_HOT_CACHE: dict[str, object] = {"expires_at": 0.0, "items": FALLBACK_HOT_STOCKS, "source": "Fallback sample"}
FALLBACK_HOT_STOCKS = [
    {"symbol": "300750.SZ", "name": "\u5b81\u5fb7\u65f6\u4ee3", "price": 189.2, "pct": 2.18, "amount": 42.5},
    {"symbol": "300059.SZ", "name": "\u4e1c\u65b9\u8d22\u5bcc", "price": 14.8, "pct": 1.62, "amount": 31.7},
    {"symbol": "300760.SZ", "name": "\u8fc8\u745e\u533b\u7597", "price": 286.4, "pct": -0.42, "amount": 18.9},
    {"symbol": "300015.SZ", "name": "\u7231\u5c14\u773c\u79d1", "price": 11.3, "pct": 0.85, "amount": 15.4},
    {"symbol": "300124.SZ", "name": "\u6c47\u5ddd\u6280\u672f", "price": 58.6, "pct": 1.06, "amount": 13.2},
]
SYMBOL_CATALOG = [
    {"symbol": "000001.SZ", "name": "\u5e73\u5b89\u94f6\u884c", "market": "A\u80a1"},
    {"symbol": "000002.SZ", "name": "\u4e07\u79d1A", "market": "A\u80a1"},
    {"symbol": "000063.SZ", "name": "\u4e2d\u5174\u901a\u8baf", "market": "A\u80a1"},
    {"symbol": "000333.SZ", "name": "\u7f8e\u7684\u96c6\u56e2", "market": "A\u80a1"},
    {"symbol": "002402.SZ", "name": "\u548c\u800c\u6cf0", "market": "A\u80a1"},
    {"symbol": "002594.SZ", "name": "\u6bd4\u4e9a\u8fea", "market": "A\u80a1"},
    {"symbol": "300015.SZ", "name": "\u7231\u5c14\u773c\u79d1", "market": "A\u80a1"},
    {"symbol": "300059.SZ", "name": "\u4e1c\u65b9\u8d22\u5bcc", "market": "A\u80a1"},
    {"symbol": "300124.SZ", "name": "\u6c47\u5ddd\u6280\u672f", "market": "A\u80a1"},
    {"symbol": "300750.SZ", "name": "\u5b81\u5fb7\u65f6\u4ee3", "market": "A\u80a1"},
    {"symbol": "300760.SZ", "name": "\u8fc8\u745e\u533b\u7597", "market": "A\u80a1"},
    {"symbol": "600519.SH", "name": "\u8d35\u5dde\u8305\u53f0", "market": "A\u80a1"},
    {"symbol": "601318.SH", "name": "\u4e2d\u56fd\u5e73\u5b89", "market": "A\u80a1"},
]
STRATEGY_CATALOG = [
    {
        "name": "\u53cc\u5747\u7ebf\u8d8b\u52bf\u7b56\u7565",
        "type": "\u8d8b\u52bf",
        "description": "\u7528\u77ed\u671f\u5747\u7ebf\u548c\u957f\u671f\u5747\u7ebf\u5224\u65ad\u8d8b\u52bf\u65b9\u5411\uff0c\u9002\u5408\u987a\u52bf\u6301\u6709\u548c\u8d8b\u52bf\u786e\u8ba4\u3002",
        "signals": ["MA5 \u4e0a\u7a7f MA20", "\u4ef7\u683c\u7ad9\u4e0a\u4e2d\u671f\u5747\u7ebf", "\u8d8b\u52bf\u8f6c\u5f31\u65f6\u964d\u4ed3"],
    },
    {
        "name": "\u7a81\u7834\u7b56\u7565",
        "type": "\u52a8\u91cf",
        "description": "\u89c2\u5bdf\u80a1\u4ef7\u662f\u5426\u7a81\u7834\u8fd1 N \u65e5\u9ad8\u70b9\uff0c\u9002\u5408\u5f3a\u52bf\u80a1\u548c\u9898\u6750\u5ef6\u7eed\u884c\u60c5\u3002",
        "signals": ["\u7a81\u7834\u8fd1 20 \u65e5\u9ad8\u70b9", "\u7a81\u7834\u540e\u6210\u4ea4\u91cf\u786e\u8ba4", "\u8dcc\u56de\u7a81\u7834\u4f4d\u5219\u5931\u6548"],
    },
    {
        "name": "RSI \u53cd\u8f6c\u7b56\u7565",
        "type": "\u53cd\u8f6c",
        "description": "\u7528 RSI \u5224\u65ad\u8d85\u4e70\u8d85\u5356\uff0c\u9002\u5408\u9707\u8361\u5e02\u4e2d\u7684\u4f4e\u5438\u548c\u6b62\u76c8\u63d0\u9192\u3002",
        "signals": ["RSI \u4f4e\u4e8e 30 \u89c2\u5bdf\u4f4e\u5438", "RSI \u9ad8\u4e8e 70 \u89c2\u5bdf\u6b62\u76c8", "\u80cc\u79bb\u65f6\u63d0\u9ad8\u6743\u91cd"],
    },
    {
        "name": "\u653e\u91cf\u8d8b\u52bf\u7b56\u7565",
        "type": "\u91cf\u4ef7",
        "description": "\u7ed3\u5408\u5747\u7ebf\u548c\u6210\u4ea4\u91cf\u653e\u5927\u5224\u65ad\u8d44\u91d1\u53c2\u4e0e\u5ea6\uff0c\u9002\u5408\u53d1\u73b0\u6e29\u548c\u542f\u52a8\u673a\u4f1a\u3002",
        "signals": ["\u6536\u76d8\u7ad9\u4e0a\u5747\u7ebf", "\u6210\u4ea4\u91cf\u9ad8\u4e8e\u5747\u91cf", "\u91cf\u4ef7\u80cc\u79bb\u65f6\u8b66\u60d5\u56de\u64a4"],
    },
    {
        "name": "32策略共识模型",
        "type": "美股共识",
        "description": "用趋势、动量、量价、波动、短线和风控六组共 32 个条件投票，进攻型阈值为 28 票强买入或强卖出。",
        "signals": ["bull >= 28 强买入", "bear >= 28 强卖出", "20 票以上给出加仓/减仓"],
    },
]
_HOT_CACHE = {"expires_at": 0.0, "items": FALLBACK_HOT_STOCKS, "source": "Fallback sample"}
_BARS_CACHE: dict[tuple[str, str, str, str], tuple[float, dict[str, object]]] = {}
_PAPER_QUOTE_CACHE: dict[str, tuple[float, dict[str, object]]] = {}
_PAPER_MARK_CACHE = PaperQuoteCache()
US_INDEX_SYMBOLS = [
    ("S&P 500 ETF", "SPY"),
    ("Nasdaq 100 ETF", "QQQ"),
    ("Dow Jones ETF", "DIA"),
    ("Russell 2000 ETF", "IWM"),
]
US_HOT_SYMBOLS = [
    ("NVDA", "NVIDIA"),
    ("AAPL", "Apple"),
    ("MSFT", "Microsoft"),
    ("TSLA", "Tesla"),
    ("AMZN", "Amazon"),
    ("META", "Meta Platforms"),
    ("GOOGL", "Alphabet A"),
    ("AMD", "Advanced Micro Devices"),
    ("NFLX", "Netflix"),
    ("QQQ", "Nasdaq 100 ETF"),
    ("SPY", "S&P 500 ETF"),
]
US_SYMBOL_CATALOG = [{"symbol": symbol, "name": name, "market": "美股"} for symbol, name in US_HOT_SYMBOLS]
US_MARKET_OVERVIEW_FALLBACK = [
    {"name": "S&P 500 ETF", "price": 0.0, "pct": 0.0, "amount": 0.0},
    {"name": "Nasdaq 100 ETF", "price": 0.0, "pct": 0.0, "amount": 0.0},
    {"name": "Dow Jones ETF", "price": 0.0, "pct": 0.0, "amount": 0.0},
    {"name": "Russell 2000 ETF", "price": 0.0, "pct": 0.0, "amount": 0.0},
]
US_HOT_STOCKS_FALLBACK = [{"symbol": symbol, "name": name, "price": 0.0, "pct": 0.0, "amount": 0.0} for symbol, name in US_HOT_SYMBOLS]
_US_CACHE: dict[str, object] = {"expires_at": 0.0, "items": US_MARKET_OVERVIEW_FALLBACK, "source": "Fallback sample"}
_US_HOT_CACHE: dict[str, object] = {"expires_at": 0.0, "items": US_HOT_STOCKS_FALLBACK, "source": "Fallback sample"}
_US_REFRESHING: set[str] = set()
_US_QUANT_CACHE: dict[str, object] = {"expires_at": 0.0, "payload": {"status": "warming", "items": []}}
US_UNDER_100_UNIVERSE = [
    "SOFI", "RIVN", "LCID", "NIO", "BAC", "PFE", "PYPL", "SNAP", "T", "VZ",
    "CCL", "MARA", "RBLX", "XLF", "XLE", "F", "GM", "INTC", "PLTR", "AMD",
    "AAL", "UAL", "DKNG", "HOOD", "UBER", "PINS", "ET", "KVUE",
]


def _normalize_market(market: str | None) -> str:
    return "us" if str(market or "").strip().lower() == "us" else "cn"


def _normalize_a_share_symbol(symbol: str) -> str:
    value = symbol.strip().upper().replace(" ", "")
    if not value:
        return "000001.SZ"
    if "." in value:
        return value
    if value.isdigit() and len(value) == 6:
        if value.startswith(("5", "6", "9")):
            return f"{value}.SH"
        return f"{value}.SZ"
    return value


def _normalize_market_symbol(symbol: str, market: str) -> str:
    if _normalize_market(market) == "us":
        return symbol.strip().upper().replace(" ", "")
    return _normalize_a_share_symbol(symbol)


def _market_provider_name(market: str) -> str:
    if _normalize_market(market) == "us":
        return DataProviderName.US_STOCK.value
    configured = os.getenv("AQUANT_DATA_PROVIDER", "ths_api").strip().lower()
    allowed = {
        DataProviderName.THS_API.value,
        DataProviderName.TUSHARE.value,
        DataProviderName.AKSHARE.value,
    }
    return configured if configured in allowed else DataProviderName.THS_API.value


def _compute_quote_item(name: str, symbol: str, provider_name: str) -> dict[str, float | str] | None:
    provider = create_market_data_provider(
        provider_name,
        tushare_token=os.getenv("TUSHARE_TOKEN"),
        fuyao_token=os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY"),
    )
    if provider_name == DataProviderName.US_STOCK.value:
        quote_reader = getattr(provider, "quote", None)
        if callable(quote_reader):
            try:
                quote = quote_reader(symbol)
                if quote:
                    return {
                        "name": str(quote.get("name") or name),
                        "price": float(quote.get("latestClose") or 0),
                        "pct": float(quote.get("changePct") or 0),
                        "amount": float(quote.get("amount") or 0) / 100_000_000,
                        "symbol": symbol,
                        "asOf": str(quote.get("asOf") or ""),
                        "dataSource": "Futu OpenD",
                    }
            except Exception:
                pass
    end = date.today()
    start = end - timedelta(days=12)
    bars = provider.daily_bars(symbol, start.isoformat(), end.isoformat()).sort_values("trade_date").reset_index(drop=True)
    if bars.empty:
        return None
    latest = float(bars.iloc[-1]["close"])
    previous = float(bars.iloc[-2]["close"]) if len(bars) > 1 else latest
    pct = 0.0 if previous == 0 else (latest / previous - 1)
    amount = float(bars.iloc[-1].get("amount", 0) or 0)
    return {"name": name, "price": latest, "pct": pct, "amount": amount / 100_000_000 if provider_name == DataProviderName.US_STOCK.value else amount, "symbol": symbol, "dataSource": "Futu OpenD" if provider_name == DataProviderName.US_STOCK.value else provider_name}


def store() -> PortfolioStore:
    current = PortfolioStore(os.getenv("AQUANT_DB_PATH", "data/aquant.db"))
    current.bootstrap_admin("admin", os.getenv("AQUANT_ADMIN_PASSWORD", "admin"))
    return current


def research_store() -> ResearchStore:
    return ResearchStore(os.getenv("AQUANT_DB_PATH", "data/aquant.db"))


def _token_secret() -> bytes:
    """Return the server-side key used to sign login tokens.

    Docker Compose requires ``AQUANT_TOKEN_SECRET`` for the public API.  The
    fallback keeps direct library use and the test suite working, but must not
    be used for an Internet-facing deployment.
    """

    return os.getenv("AQUANT_TOKEN_SECRET", "aquant-development-token-secret").encode("utf-8")


def issue_account_token(account: Account) -> str:
    """Create a signed, short-lived token without embedding trusted roles."""

    now = int(time.time())
    payload = {"id": account.id, "issued_at": now, "expires_at": now + 7 * 24 * 60 * 60}
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    signature = hmac.new(_token_secret(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def account_from_token(token: str, *, store: PortfolioStore | None = None) -> Account:
    try:
        encoded, signature = token.rsplit(".", maxsplit=1)
        expected = hmac.new(_token_secret(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid token signature")
        padded = encoded + "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        account_id = int(payload["id"])
        if int(payload["expires_at"]) < int(time.time()):
            raise ValueError("expired token")
    except Exception as exc:
        raise PermissionError("请先登录后使用；如果已经登录，请重新登录。") from exc
    return (store or globals()["store"]()).get_account(account_id)


def account_payload(account: Account) -> dict[str, object]:
    return {"id": account.id, "username": account.username, "role": account.role, "isActive": account.is_active}


def authenticate_payload(username: str, password: str, *, store: PortfolioStore | None = None) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = current_store.authenticate(username, password)
    if account is None:
        return {"ok": False, "message": "账号或密码不正确，或账号已被停用。"}
    return {"ok": True, "account": account_payload(account), "token": issue_account_token(account)}


def _row_to_item(row: pd.Series) -> dict[str, float | str]:
    values = list(row.values)
    return {
        "name": str(values[0]),
        "price": float(values[1] or 0),
        "pct": float(values[2] or 0),
        "amount": float(values[3] or 0),
    }


def _refresh_us_quote_cache(kind: str) -> None:
    """Refresh US dashboard data off the request thread.

    The first request returns the last snapshot immediately; this worker then
    updates the snapshot from Futu OpenD.  That keeps a slow quote context from
    blocking the dashboard or creating a thundering herd on cache expiry.
    """
    cache = _US_CACHE if kind == "overview" else _US_HOT_CACHE
    if kind in _US_REFRESHING:
        return
    _US_REFRESHING.add(kind)
    try:
        targets = US_INDEX_SYMBOLS if kind == "overview" else US_HOT_SYMBOLS
        rows: list[dict[str, float | str]] = []
        with ThreadPoolExecutor(max_workers=min(6, len(targets))) as executor:
            futures = [executor.submit(_compute_quote_item, name, symbol, DataProviderName.US_STOCK.value) for symbol, name in targets] if kind == "hot" else [executor.submit(_compute_quote_item, name, symbol, DataProviderName.US_STOCK.value) for name, symbol in targets]
            for future in as_completed(futures):
                try:
                    item = future.result()
                except Exception:
                    item = None
                if item:
                    rows.append(item if kind == "overview" else {"symbol": str(item.get("symbol") or ""), **item})
        if rows:
            if kind == "hot":
                rows.sort(key=lambda item: float(item.get("amount") or 0), reverse=True)
            cache["items"] = rows
            cache["source"] = "Futu OpenD"
            cache["expires_at"] = time.time() + (10 if kind == "overview" else 20)
    finally:
        _US_REFRESHING.discard(kind)


def market_overview_items(market: str = "cn") -> list[dict[str, float | str]]:
    if _normalize_market(market) == "us":
        now = time.time()
        items = list(_US_CACHE["items"])  # type: ignore[arg-type]
        if now >= float(_US_CACHE["expires_at"]):
            threading.Thread(target=_refresh_us_quote_cache, args=("overview",), daemon=True).start()
        return items

    now = time.time()
    if now < float(_CACHE["expires_at"]):
        return list(_CACHE["items"])  # type: ignore[arg-type]

    token = os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY")
    items: list[dict[str, float | str]] = FALLBACK_ITEMS
    if token:
        try:
            df = ThsFinancialApiProvider(token=token, timeout=10).index_snapshot(INDEX_CODES)
            if not df.empty:
                items = [_row_to_item(row) for _, row in df.head(6).iterrows()]
                _CACHE["source"] = "THS Financial API"
        except Exception:
            items = FALLBACK_ITEMS
            _CACHE["source"] = "Fallback sample"
    _CACHE["items"] = items
    _CACHE["expires_at"] = now + 15
    return items


def hot_stocks_items(market: str = "cn") -> list[dict[str, float | str]]:
    if _normalize_market(market) == "us":
        now = time.time()
        items = list(_US_HOT_CACHE["items"])  # type: ignore[arg-type]
        if now >= float(_US_HOT_CACHE["expires_at"]):
            threading.Thread(target=_refresh_us_quote_cache, args=("hot",), daemon=True).start()
        return items

    now = time.time()
    if now < float(_HOT_CACHE["expires_at"]):
        return list(_HOT_CACHE["items"])  # type: ignore[arg-type]

    token = os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY")
    items: list[dict[str, float | str]] = FALLBACK_HOT_STOCKS
    if token:
        try:
            provider = ThsFinancialApiProvider(token=token, timeout=8)
            page_size = 300
            offsets = range(0, 1800, page_size)
            with ThreadPoolExecutor(max_workers=6) as executor:
                page_results = executor.map(
                    lambda offset: provider.market_snapshot_page(limit=page_size, offset=offset),
                    offsets,
                )
                rows = [row for chunk in page_results for row in chunk]
            parsed: list[dict[str, float | str]] = []
            for row in rows:
                symbol = str(row.get("thscode") or row.get("ticker") or "").strip().upper()
                code = symbol.split(".", maxsplit=1)[0]
                if not code.startswith(("300", "301", "302")):
                    continue
                parsed.append(
                    {
                        "symbol": symbol,
                        "name": str(row.get("name") or symbol),
                        "price": float(row.get("last_price") or 0),
                        "pct": float(row.get("price_change_ratio_pct") or 0),
                        "amount": float(row.get("turnover") or row.get("amount") or 0) / 100_000_000,
                    }
                )
            if parsed:
                top_items = sorted(parsed, key=lambda item: float(item["amount"]), reverse=True)[:20]
                def enrich_name(item: dict[str, float | str]) -> dict[str, float | str]:
                    if item["name"] == item["symbol"]:
                        details = provider.tickers_search(str(item["symbol"]).split(".", maxsplit=1)[0], limit=1)
                        if details:
                            item["name"] = str(details[0].get("name") or item["symbol"])
                    return item

                with ThreadPoolExecutor(max_workers=6) as executor:
                    top_items = list(executor.map(enrich_name, top_items))
                items = top_items
                _HOT_CACHE["source"] = "THS Financial API"
        except Exception:
            items = FALLBACK_HOT_STOCKS
            _HOT_CACHE["source"] = "Fallback sample"
    _HOT_CACHE["items"] = items
    _HOT_CACHE["expires_at"] = now + 30
    return items


def portfolio_summary_payload() -> dict[str, float | int | str]:
    return {
        "totalAsset": 0,
        "todayPnl": 0,
        "holdingCount": 0,
        "riskScore": 0,
        "status": "登录后读取你的真实持仓",
    }


def _holdings_frame(account_id: int, current_store: PortfolioStore) -> pd.DataFrame:
    rows = [asdict(record) for record in current_store.list_holdings(account_id)]
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


def _summary_payload(summary: pd.DataFrame) -> dict[str, float | int]:
    if summary.empty:
        return {"totalAsset": 0.0, "totalCost": 0.0, "totalPnl": 0.0, "pnlPct": 0.0, "holdingCount": 0, "riskScore": 0}
    total_asset = float(summary["market_value"].sum())
    total_cost = float(summary["cost_value"].sum())
    total_pnl = float(summary["pnl"].sum())
    return {
        "totalAsset": round(total_asset, 2),
        "totalCost": round(total_cost, 2),
        "totalPnl": round(total_pnl, 2),
        "pnlPct": round(total_pnl / total_cost, 6) if total_cost else 0.0,
        "holdingCount": int(summary["quantity"].sum()),
        "riskScore": int(summary["risk_score"].max()) if not summary.empty else 0,
    }


def _safe_float(value: object, default: float = 0.0) -> float:
    if value is None or pd.isna(value):
        return default
    return float(value)


def _safe_int(value: object, default: int = 0) -> int:
    if value is None or pd.isna(value):
        return default
    return int(float(value))


def _nullable_float(value: object) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _safe_bool(value: object, default: bool = False) -> bool:
    """Normalize vendor/JSON booleans without treating ``"false"`` as true."""
    if value is None or pd.isna(value):
        return default
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized in {"0", "false", "no", "n", "off", "", "none", "null", "nan"}:
            return False
    return bool(value)


def _nullable_bool(value: object) -> bool | None:
    """Preserve an unknown vendor boolean instead of inventing ``False``."""
    if value is None or pd.isna(value):
        return None
    return _safe_bool(value)


def _normalize_symbol_and_name(raw_symbol: str, raw_name: str = "") -> tuple[str, str]:
    symbol = raw_symbol.strip().upper()
    name = raw_name.strip()
    if not symbol and not name:
        return "", ""
    query = symbol or name
    matches = symbol_search_payload(query, limit=12)
    compact_symbol = symbol.replace(".", "")
    compact_digits = compact_symbol[:6] if compact_symbol[:6].isdigit() else compact_symbol
    for item in matches:
        candidate_symbol = str(item["symbol"]).upper()
        candidate_code = candidate_symbol.split(".", maxsplit=1)[0]
        candidate_name = str(item.get("name") or "").strip()
        if symbol and (candidate_symbol == symbol or candidate_code == compact_digits or candidate_symbol.replace(".", "") == compact_symbol):
            return candidate_symbol, candidate_name or name or candidate_symbol
        if name and candidate_name == name:
            return candidate_symbol, candidate_name
    if "." not in symbol and compact_digits.isdigit():
        if compact_digits.startswith(("5", "6", "9")):
            symbol = f"{compact_digits}.SH"
        else:
            symbol = f"{compact_digits}.SZ"
    return symbol, name or symbol


def _holding_rows(summary: pd.DataFrame) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for _, row in summary.iterrows():
        rows.append(
            {
                "\u80a1\u7968\u4ee3\u7801": str(row["symbol"]),
                "\u80a1\u7968\u540d\u79f0": str(row.get("name", row["symbol"])),
                "\u6210\u672c\u4ef7": round(_safe_float(row["cost_price"]), 3),
                "\u5f53\u524d\u4ef7": round(_safe_float(row["last_price"]), 3),
                "\u6301\u4ed3\u80a1\u6570": _safe_int(row["quantity"]),
                "\u5e02\u503c": round(_safe_float(row["market_value"]), 2),
                "\u6d6e\u52a8\u76c8\u4e8f": round(_safe_float(row["pnl"]), 2),
                "\u76c8\u4e8f\u6bd4\u4f8b": round(_safe_float(row.get("pnl_pct")), 6),
                "\u4ed3\u4f4d\u5360\u6bd4": round(_safe_float(row.get("weight")), 6),
                "\u98ce\u9669\u8bc4\u5206": _safe_int(row.get("risk_score")),
                "\u6b62\u76c8\u4ef7": _nullable_float(row.get("take_profit_price")),
                "\u6b62\u635f\u4ef7": _nullable_float(row.get("stop_loss_price")),
                "\u5907\u6ce8": str(row.get("note", "")),
            }
        )
    return rows

def _holding_advice_rows(summary: pd.DataFrame) -> list[dict[str, object]]:
    if summary.empty:
        return []

    code_key = "\u80a1\u7968\u4ee3\u7801"
    name_key = "\u80a1\u7968\u540d\u79f0"
    conservative_key = "\u4fdd\u5b88\u5efa\u8bae"
    aggressive_key = "\u8fdb\u653b\u5efa\u8bae"
    reason_key = "\u539f\u56e0"

    rows: list[dict[str, object]] = []
    for _, row in summary.iterrows():
        pnl_pct = _safe_float(row.get("pnl_pct"))
        risk_score = _safe_int(row.get("risk_score"))
        weight = _safe_float(row.get("weight"))
        stop_loss = _nullable_float(row.get("stop_loss_price"))
        last_price = _safe_float(row.get("last_price"))
        cost_price = _safe_float(row.get("cost_price"))

        reasons: list[str] = []
        if risk_score >= 80:
            reasons.append("\u98ce\u9669\u8bc4\u5206\u5df2\u8fdb\u5165\u9ad8\u98ce\u9669\u533a\u95f4")
        elif risk_score >= 65:
            reasons.append("\u98ce\u9669\u8bc4\u5206\u504f\u9ad8\uff0c\u9700\u8981\u66f4\u5bc6\u5207\u5730\u8ddf\u8e2a")

        if weight >= 0.30:
            reasons.append(f"\u5355\u7968\u4ed3\u4f4d\u5360\u6bd4 {weight:.2%}\uff0c\u96c6\u4e2d\u5ea6\u504f\u9ad8")
        elif weight >= 0.20:
            reasons.append(f"\u5355\u7968\u4ed3\u4f4d\u5360\u6bd4 {weight:.2%}\uff0c\u5bf9\u7ec4\u5408\u6ce2\u52a8\u5f71\u54cd\u8f83\u5927")

        if pnl_pct <= -0.15:
            reasons.append(f"\u5f53\u524d\u6d6e\u4e8f {pnl_pct:+.2%}\uff0c\u56de\u64a4\u5df2\u7ecf\u6bd4\u8f83\u6df1")
        elif pnl_pct >= 0.18:
            reasons.append(f"\u5f53\u524d\u6d6e\u76c8 {pnl_pct:+.2%}\uff0c\u53ef\u4ee5\u8003\u8651\u505a\u5229\u6da6\u4fdd\u62a4")

        if stop_loss is None:
            reasons.append("\u5c1a\u672a\u8bbe\u7f6e\u6b62\u635f\u4ef7")
        elif last_price <= stop_loss:
            reasons.append(f"\u73b0\u4ef7 {last_price:.2f} \u5df2\u8dcc\u7834\u6b62\u635f\u4ef7 {stop_loss:.2f}")
        elif stop_loss > 0:
            distance = (last_price - stop_loss) / stop_loss
            if distance <= 0.03:
                reasons.append(f"\u73b0\u4ef7\u8ddd\u79bb\u6b62\u635f\u4ef7\u4ec5 {distance:.2%}\uff0c\u9700\u8981\u4e25\u5bc6\u89c2\u5bdf")

        if cost_price > 0 and last_price < cost_price and not reasons:
            reasons.append("\u73b0\u4ef7\u4ecd\u4f4e\u4e8e\u6210\u672c\u4ef7\uff0c\u4fee\u590d\u8d8b\u52bf\u4ecd\u9700\u786e\u8ba4")

        if risk_score >= 70 or pnl_pct <= -0.20:
            conservative = "\u51cf\u4ed3 / \u6b62\u635f\u89c2\u5bdf"
            aggressive = "\u6682\u505c\u8865\u4ed3"
        elif pnl_pct >= 0.18:
            conservative = "\u6b62\u76c8\u4fdd\u62a4"
            aggressive = "\u56de\u8e29\u540e\u518d\u89c2\u5bdf"
        else:
            conservative = "\u63a7\u4ed3\u6301\u6709"
            aggressive = "\u7b49\u5f85\u8d8b\u52bf\u786e\u8ba4"

        default_reason = (
            f"\u5f53\u524d\u76c8\u4e8f {pnl_pct:+.2%}\uff0c"
            f"\u98ce\u9669\u8bc4\u5206 {risk_score}\uff0c"
            f"\u4ed3\u4f4d\u5360\u6bd4 {weight:.2%}\u3002"
        )
        rows.append(
            {
                code_key: str(row["symbol"]),
                name_key: str(row.get("name", row["symbol"])),
                conservative_key: conservative,
                aggressive_key: aggressive,
                reason_key: "\uff1b".join(reasons) or default_reason,
            }
        )
    return rows

def watchlist_payload(token: str, *, store: PortfolioStore | None = None) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    return {
        "account": account_payload(account),
        "items": [asdict(item) for item in current_store.list_watchlist(account.id)],
    }


def holdings_payload(
    token: str,
    *,
    store: PortfolioStore | None = None,
    prices: dict[str, float] | None = None,
) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    holdings = _holdings_frame(account.id, current_store)
    live_prices = prices if prices is not None else _fetch_live_prices(holdings["symbol"].tolist() if not holdings.empty else [])
    summary = portfolio_summary(holdings, live_prices) if not holdings.empty else portfolio_summary(pd.DataFrame(), {})
    summary_payload = _summary_payload(summary)
    if not holdings.empty:
        current_store.save_equity_snapshot(account.id, date.today().isoformat(), float(summary_payload["totalAsset"]))
    return {
        "account": account_payload(account),
        "summary": summary_payload,
        "holdings": _holding_rows(summary),
        "advice": _holding_advice_rows(summary),
    }


def equity_curve_payload(token: str) -> dict[str, object]:
    account = account_from_token(token)
    frame = store().equity_curve(account.id)
    if frame.empty:
        return unavailable_payload("Real portfolio snapshots", "Open the holdings page after entering a position to create the first snapshot") | {"items": []}
    items = [{"date": str(row["trade_date"]), "total_asset": float(row["equity"]), "isReal": True} for _, row in frame.iterrows()]
    return {"status": "ok", "isReal": True, "dataSource": "Real portfolio snapshots", "updatedAt": int(time.time()), "items": items}


def _fetch_live_prices(symbols: list[str]) -> dict[str, float]:
    normalized_symbols = {item.strip().upper() for item in symbols if item}

    def fetch_one(raw_symbol: str) -> tuple[str, float] | None:
        try:
            symbol, _ = _normalize_symbol_and_name(raw_symbol)
            if not symbol:
                return None
            end = date.today()
            start = end - timedelta(days=12)
            payload = bars_payload(symbol, start.isoformat(), end.isoformat(), DataProviderName.THS_API.value)
            latest = float(payload.get("quote", {}).get("latestClose") or 0)  # type: ignore[union-attr]
            if latest > 0:
                return symbol, latest
        except Exception:
            return None
        return None

    prices: dict[str, float] = {}
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(normalized_symbols)))) as executor:
        for result in executor.map(fetch_one, normalized_symbols):
            if result is not None:
                prices[result[0]] = result[1]
    return prices


def upsert_holding_payload(
    token: str,
    payload: dict[str, object],
    *,
    store: PortfolioStore | None = None,
    prices: dict[str, float] | None = None,
) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    normalized_symbol, normalized_name = _normalize_symbol_and_name(
        str(payload.get("symbol") or "").strip(),
        str(payload.get("name") or "").strip(),
    )
    for record in current_store.list_holdings(account.id):
        record_symbol = str(record.symbol or "").strip().upper()
        record_name = str(record.name or "").strip()
        if record_symbol:
            continue
        if normalized_name and record_name == normalized_name:
            current_store.delete_holding(account.id, record_symbol)
    current_store.upsert_holding(
        account.id,
        normalized_symbol,
        normalized_name,
        cost_price=float(payload.get("costPrice") or 0),
        quantity=int(float(payload.get("quantity") or 0)),
        take_profit_price=_optional_price(payload.get("takeProfitPrice")),
        stop_loss_price=_optional_price(payload.get("stopLossPrice")),
        note=str(payload.get("note") or ""),
    )
    return {"ok": True, **holdings_payload(token, store=current_store, prices=prices)}


def delete_holding_payload(
    token: str,
    symbol: str,
    *,
    store: PortfolioStore | None = None,
    prices: dict[str, float] | None = None,
) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    current_store.delete_holding(account.id, symbol.strip().upper())
    return {"ok": True, **holdings_payload(token, store=current_store, prices=prices)}


def add_watchlist_payload(
    token: str,
    payload: dict[str, object],
    *,
    store: PortfolioStore | None = None,
) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    item = current_store.add_watchlist_item(
        account.id,
        str(payload.get("symbol") or "").strip().upper(),
        str(payload.get("name") or payload.get("symbol") or "").strip(),
        str(payload.get("tag") or "").strip(),
    )
    return {"ok": True, "item": asdict(item), **watchlist_payload(token, store=current_store)}


def delete_watchlist_payload(
    token: str,
    symbol: str,
    *,
    store: PortfolioStore | None = None,
) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    current_store.delete_watchlist_item(account.id, symbol.strip().upper())
    return {"ok": True, **watchlist_payload(token, store=current_store)}


def _optional_price(value: object) -> float | None:
    if value in {None, ""}:
        return None
    price = float(value)
    return price if price > 0 else None


GITHUB_STRATEGY_NAMES = {"GitHub 动量因子", "GitHub 低波动因子", "GitHub 量价技术评分", "GitHub Skills 技术融合"}


def strategy_catalog_payload() -> list[dict[str, object]]:
    advanced = [
        {"name": ADVANCED_STRATEGY_DISPLAY_NAMES[key], "strategyKey": key, "type": category, "description": description, "signals": ["历史K线因子评分", "T+1信号执行", "交易成本与风险过滤"]}
        for key, category, description in ADVANCED_STRATEGY_SPECS
    ]
    try:
        from .github_skills.adapter import research_catalog
        github_catalog = research_catalog()
    except Exception:
        github_catalog = []
    from aquant.cn_strategy_contract import annotate_catalog
    from aquant.cn_manager_runtime import catalog as manager_catalog
    registered = annotate_catalog(STRATEGY_CATALOG + advanced + us_strategy_catalog() + github_catalog + [
        {
            "name": "A股趋势动量策略",
            "type": "A股专用",
            "description": "收盘后结合 MA20/MA60、20日突破、成交量确认、涨跌停和停牌过滤，适配 A 股 T+1 交易规则。",
            "signals": ["突破20日高点", "MA20高于MA60", "成交量至少为20日均量1.2倍", "跌破MA20或回撤8%退出"],
        }
    ])
    managers=manager_catalog()
    names={item["name"] for item in managers}
    return managers + [item for item in registered if item.get("name") not in names]


def symbol_search_payload(query: str, limit: int = 8, market: str = "cn") -> list[dict[str, str]]:
    keyword = query.strip().upper()
    if not keyword:
        return []
    if _normalize_market(market) == "us":
        results = [item for item in US_SYMBOL_CATALOG if keyword in item["symbol"] or keyword in item["name"].upper()]
        if results:
            return results[:limit]
        compact = keyword.replace(" ", "")
        if compact.isalpha() and compact.isupper() and len(compact) <= 6:
            return [{"symbol": compact, "name": compact, "market": "美股"}]
        try:
            provider_results = GlobalStockDataProvider(timeout=6).search(query.strip(), limit=max(limit, 12))
            if provider_results:
                return provider_results[:limit]
        except Exception:
            pass
        if compact:
            return [{"symbol": compact, "name": compact, "market": "美股"}]
        return []
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    token = os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY")
    if token:
        try:
            provider_results = ThsFinancialApiProvider(token=token, timeout=6).tickers_search(query.strip(), limit=max(limit, 20))
            for item in provider_results:
                symbol = str(item.get("thscode") or item.get("ticker") or "").strip().upper()
                if not symbol:
                    continue
                code = symbol.split(".", maxsplit=1)[0]
                if "." not in symbol:
                    if code.startswith(("6", "9")):
                        symbol = f"{code}.SH"
                    else:
                        symbol = f"{code}.SZ"
                if symbol in seen:
                    continue
                seen.add(symbol)
                results.append(
                    {
                        "symbol": symbol,
                        "name": str(item.get("name") or symbol),
                        "market": "A股",
                    }
                )
                if len(results) >= limit:
                    return results[:limit]
        except Exception:
            pass
    for item in SYMBOL_CATALOG:
        symbol = item["symbol"].upper()
        name = item["name"].upper()
        if symbol in seen:
            continue
        if keyword in symbol or keyword in symbol.replace(".", "") or keyword in name:
            results.append(item)
            seen.add(symbol)
        if len(results) >= limit:
            break
    return results[:limit]


def bars_payload(
    symbol: str,
    start: str,
    end: str,
    provider_name: str = DataProviderName.THS_API.value,
    tushare_token: str | None = None,
    fuyao_token: str | None = None,
    market: str = "cn",
) -> dict[str, object]:
    normalized_market = _normalize_market(market)
    normalized_symbol = _normalize_market_symbol(symbol, normalized_market)
    effective_provider_name = _market_provider_name(normalized_market)
    cache_key = (normalized_symbol, start, end, effective_provider_name)
    cached = _BARS_CACHE.get(cache_key)
    if cached and cached[0] > time.time():
        return cached[1]
    provider = create_market_data_provider(
        effective_provider_name,
        tushare_token=tushare_token or os.getenv("TUSHARE_TOKEN"),
        fuyao_token=fuyao_token or os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY"),
    )
    bars = provider.daily_bars(normalized_symbol, start, end)
    if not isinstance(bars, pd.DataFrame) or bars.empty or "trade_date" not in bars.columns:
        raise RuntimeError(f"No real market data available for {normalized_symbol} in the requested range")
    bars = bars.sort_values("trade_date").reset_index(drop=True)
    quote = stock_quote_summary(bars, normalized_symbol)
    realtime_quote: dict[str, object] | None = None
    if normalized_market == "us":
        quote_reader = getattr(provider, "quote", None)
        if callable(quote_reader):
            try:
                raw_quote = quote_reader(normalized_symbol)
                if isinstance(raw_quote, dict) and raw_quote.get("latestClose"):
                    realtime_quote = raw_quote
            except Exception:
                realtime_quote = None
    payload = {
        "symbol": normalized_symbol,
        "isReal": True,
        "dataSource": (
            {"ths_api": "THS Financial API", "tushare": "Tushare Pro", "akshare": "AKShare"}.get(
                effective_provider_name, effective_provider_name
            )
            if normalized_market == "cn"
            else "Futu OpenD"
        ),
        "quote": {
            "latestDate": None if quote["latest_date"] is None else str(quote["latest_date"]),
            "latestClose": round(float(quote["latest_close"]), 4),
            "change": round(float(quote["change"]), 4),
            "changePct": round(float(quote["change_pct"]), 6),
            "open": round(float(quote["open"]), 4),
            "high": round(float(quote["high"]), 4),
            "low": round(float(quote["low"]), 4),
            "volume": round(float(quote["volume"]), 2),
            "amount": round(float(quote["amount"]), 2),
            "ma5": round(float(quote["ma5"]), 4),
            "ma20": round(float(quote["ma20"]), 4),
        },
        "bars": [
            {
                "date": str(row["trade_date"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
                "amount": _safe_float(row.get("amount")),
                # These fields are execution inputs, not presentation metadata.
                # Keep JSON-native types so a remote paper-trading worker can
                # reconstruct the same bar the provider returned.
                "adj_factor": _nullable_float(row.get("adj_factor")),
                "is_suspended": _nullable_bool(row.get("is_suspended")),
                "limit_up": _nullable_float(row.get("limit_up")),
                "limit_down": _nullable_float(row.get("limit_down")),
            }
            for _, row in bars.iterrows()
        ],
    }
    if realtime_quote:
        payload["quote"].update(
            {
                "latestClose": round(float(realtime_quote.get("latestClose") or payload["quote"]["latestClose"]), 4),
                "change": round(float(realtime_quote.get("change") or 0), 4),
                "changePct": round(float(realtime_quote.get("changePct") or 0), 6),
                "open": round(float(realtime_quote.get("open") or payload["quote"]["open"]), 4),
                "high": round(float(realtime_quote.get("high") or payload["quote"]["high"]), 4),
                "low": round(float(realtime_quote.get("low") or payload["quote"]["low"]), 4),
                "volume": round(float(realtime_quote.get("volume") or payload["quote"]["volume"]), 2),
                "amount": round(float(realtime_quote.get("amount") or payload["quote"]["amount"]), 2),
            }
        )
    _BARS_CACHE[cache_key] = (time.time() + 3600, payload)
    return payload


def intraday_bars_payload(symbol: str, frequency: str, *, market: str = "cn") -> dict[str, object]:
    normalized_market = _normalize_market(market)
    normalized_symbol = _normalize_market_symbol(symbol, normalized_market)
    payload = intraday_unavailable(normalized_symbol, frequency.strip().lower(), normalized_market)
    if normalized_market == "us":
        try:
            provider = create_market_data_provider(DataProviderName.US_STOCK.value)
            reader = getattr(provider, "intraday_bars", None)
            if not callable(reader):
                raise RuntimeError("Futu OpenD intraday reader is unavailable")
            frame = reader(normalized_symbol, frequency.strip().lower(), count=480)
            bars = []
            for _, row in frame.tail(480).iterrows():
                bars.append({
                    "date": str(row.get("trade_date") or ""),
                    "open": float(row.get("open") or 0),
                    "high": float(row.get("high") or 0),
                    "low": float(row.get("low") or 0),
                    "close": float(row.get("close") or 0),
                    "volume": float(row.get("volume") or 0),
                    "amount": float(row.get("amount") or 0),
                })
            return {
                "status": "ok",
                "isReal": bool(bars),
                "dataSource": "Futu OpenD",
                "updatedAt": int(time.time()),
                "symbol": normalized_symbol,
                "frequency": frequency.strip().lower(),
                "bars": bars,
                "message": "" if bars else "Futu OpenD returned no intraday bars",
            }
        except Exception as exc:
            payload["dataSource"] = "Futu OpenD"
            payload["message"] = str(exc)
            return payload
    if normalized_market == "cn":
        from .cn_tushare import fetch_rt_minutes,FREQUENCIES
        interval=FREQUENCIES.get(frequency.strip().lower())
        if not interval:
            payload.update(dataSource="Tushare Pro rt_min",message="不支持的分钟周期")
            return payload
        try:
            result=fetch_rt_minutes([normalized_symbol],frequency=interval)
        except ValueError:
            payload.update(dataSource="Tushare Pro rt_min",message="当前分钟接口只支持沪深股票")
            return payload
        bars=result.get("items",[])
        return {"status":"ok" if bars else "unavailable", "isReal":bool(bars), "dataSource":"Tushare Pro rt_min", "updatedAt":int(time.time()), "symbol":normalized_symbol, "frequency":frequency.strip().lower(), "bars":bars, "source_time":result.get("source_time"), "freshness_status":result.get("status"), "coverage":"latest_minute_snapshot_only", "message":"最新分钟快照，仅包含接口实际返回的分钟；非全天完整分钟线，不用于重算日线策略。" if bars else "Tushare 分钟数据暂不可用；不生成替代或模拟行情。"}
    return payload


def _us_center_daily(symbol: str) -> dict[str, object]:
    provider=create_market_data_provider(DataProviderName.US_STOCK.value)
    frame=provider.daily_bars(symbol,(date.today()-timedelta(days=540)).isoformat(),date.today().isoformat())
    if not isinstance(frame,pd.DataFrame):raise RuntimeError("US daily frame unavailable")
    return {"isReal":not frame.empty,"dataSource":"Futu OpenD","bars":frame.to_dict("records")}


def _us_center_minutes(symbol: str) -> dict[str, object]:
    # Existing presentation provider synthesizes amount=close*volume when
    # turnover is missing. Read raw fields here; research VWAP must not use it.
    provider=create_market_data_provider(DataProviderName.US_STOCK.value)
    api=provider._api()
    ctx=provider._context()
    try:
        code="US."+provider._ticker(symbol)
        ret,_=ctx.subscribe([code],[api.SubType.K_1M],session=api.Session.RTH,subscribe_push=False)
        if ret!=api.RET_OK:raise RuntimeError("US minute subscription unavailable")
        ret,raw=ctx.get_cur_kline(code,num=480,ktype=api.KLType.K_1M,autype=api.AuType.QFQ)
        if ret!=api.RET_OK or not isinstance(raw,pd.DataFrame):raise RuntimeError("US raw minutes unavailable")
        rows=[]
        for row in raw.to_dict("records"):
            item={k:row.get(k) for k in ["open","high","low","close","volume"]}
            item["date"]=str(row.get("time_key",""))
            if "turnover" in row:item["turnover"]=row["turnover"]
            rows.append(item)
        return {"isReal":bool(rows),"dataSource":"Futu OpenD raw turnover","bars":rows}
    finally:provider._close(ctx)


US_STRATEGY_SERVICE = USStrategyService(_us_center_daily, _us_center_minutes)


def ths_research_payload(path: str, params: dict[str, object], *, label: str) -> dict[str, object]:
    source = "THS Financial API"
    try:
        token = os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY")
        if not token:
            return unavailable_payload(source, "FUYAO_TOKEN is not configured") | {"items": []}
        provider = ThsFinancialApiProvider(token=token, timeout=15)
        data = provider._get(path, params)
        if not data:
            return unavailable_payload(source, "The data source returned no records") | {"items": []}
        items = data.get("item") if isinstance(data, dict) else []
        return {
            "status": "ok",
            "isReal": True,
            "dataSource": source,
            "updatedAt": int(data.get("timestamp") or time.time()),
            "label": label,
            "data": data,
            "items": items if isinstance(items, list) else [],
            "message": "",
        }
    except Exception as exc:
        return {
            "status": "error",
            "isReal": False,
            "dataSource": source,
            "updatedAt": int(time.time()),
            "label": label,
            "data": {},
            "items": [],
            "message": str(exc),
        }


def fundamentals_payload(symbol: str, *, market: str = "cn") -> dict[str, object]:
    if _normalize_market(market) != "cn":
        return unavailable_payload("Sina/Yahoo Finance", "US fundamentals are not provided by the configured source") | {"items": []}
    normalized = _normalize_a_share_symbol(symbol)
    income = ths_research_payload("/api/a-share/financials/income-statements", {"thscode": normalized, "period": "annual", "limit": 4}, label="income")
    balance = ths_research_payload("/api/a-share/financials/balance-sheets", {"thscode": normalized, "period": "annual", "limit": 4}, label="balance")
    cashflow = ths_research_payload("/api/a-share/financials/cash-flow-statements", {"thscode": normalized, "period": "annual", "limit": 4}, label="cashflow")
    available = any(item.get("status") == "ok" for item in (income, balance, cashflow))
    return {
        "status": "ok" if available else "unavailable",
        "isReal": available,
        "dataSource": "THS Financial API",
        "updatedAt": int(time.time()),
        "symbol": normalized,
        "income": income,
        "balance": balance,
        "cashflow": cashflow,
    }


def sector_payload(query: str = "", *, market: str = "cn") -> dict[str, object]:
    if _normalize_market(market) != "cn":
        return unavailable_payload("Sina/Yahoo Finance", "US sector data is not provided by the configured source") | {"items": []}
    result = ths_research_payload("/api/a-share-index/catalog/ths-index-list", {"tag": "industry"}, label="industry")
    keyword = query.strip().upper()
    if keyword and result.get("status") == "ok":
        result["items"] = [item for item in result.get("items", []) if keyword in str(item.get("name", "")).upper() or keyword in str(item.get("thscode", "")).upper()]
    return result


def flows_payload(kind: str, *, market: str = "cn") -> dict[str, object]:
    if _normalize_market(market) != "cn":
        return unavailable_payload("Sina/Yahoo Finance", "US market flows are not provided by the configured source") | {"items": []}
    if kind == "longhu":
        return ths_research_payload("/api/a-share/special-data/dragon-tiger-list", {"board_type": "all"}, label="dragon-tiger")
    return unavailable_payload("THS Financial API", f"The configured source does not provide {kind} data") | {"items": []}


def alerts_payload(token: str) -> dict[str, object]:
    account = account_from_token(token)
    return {"status": "ok", "items": list_alerts(store(), account.id)}


def add_alert_payload(token: str, body: dict[str, object]) -> dict[str, object]:
    account = account_from_token(token)
    alert = create_alert(
        store(),
        account.id,
        str(body.get("symbol") or ""),
        str(body.get("name") or ""),
        str(body.get("kind") or "price_above"),
        float(body.get("threshold") or 0),
    )
    return {"status": "ok", "item": alert, "items": list_alerts(store(), account.id)}


def pause_alert_payload(token: str, alert_id: int) -> dict[str, object]:
    account = account_from_token(token)
    pause_alert(store(), account.id, alert_id)
    return {"status": "ok", "items": list_alerts(store(), account.id)}


def _bars_frame_from_payload(bars_result: dict[str, object]) -> pd.DataFrame:
    items = bars_result.get("bars")
    if not isinstance(items, list):
        raise ValueError("bars payload must contain a bars list")

    rows: list[dict[str, object]] = []
    optional_values: dict[str, list[float | None]] = {
        "adj_factor": [],
        "limit_up": [],
        "limit_down": [],
    }
    suspension_values: list[bool | None] = []
    for raw_item in items:
        if not isinstance(raw_item, dict):
            raise ValueError("each bars payload item must be an object")
        rows.append(
            {
                "symbol": str(bars_result["symbol"]),
                "trade_date": raw_item["date"],
                "open": _safe_float(raw_item.get("open")),
                "high": _safe_float(raw_item.get("high")),
                "low": _safe_float(raw_item.get("low")),
                "close": _safe_float(raw_item.get("close")),
                "volume": _safe_float(raw_item.get("volume")),
                "amount": _safe_float(raw_item.get("amount")),
                "is_suspended": _nullable_bool(raw_item.get("is_suspended")),
            }
        )
        suspension_values.append(_nullable_bool(raw_item.get("is_suspended")))
        for field in optional_values:
            optional_values[field].append(_nullable_float(raw_item.get(field)))

    frame = pd.DataFrame(
        rows,
        columns=[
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
        ],
    )
    # Pandas normally converts optional floats to NaN.  BacktestEngine uses
    # ``is not None`` for exchange limits, so retain actual None values.
    for field, values in optional_values.items():
        frame[field] = pd.Series(values, dtype=object)
    if not frame.empty:
        frame["is_suspended"] = pd.Series(suspension_values, dtype=object)
    return frame


def consensus_payload(symbol: str, *, market: str = "us", days: int = 180) -> dict[str, object]:
    end = date.today()
    start = end - timedelta(days=days)
    bars_result = bars_payload(symbol, start.isoformat(), end.isoformat(), _market_provider_name(market), market=market)
    bars = _bars_frame_from_payload(bars_result)
    result = build_consensus(bars)
    payload = result.as_dict()
    return {
        "symbol": str(bars_result["symbol"]),
        "action": result.action,
        "score": result.score,
        "quote": bars_result["quote"],
        **payload,
    }


def strategy_analysis_payload(
    symbol: str,
    strategy_name: str,
    *,
    provider_name: str = DataProviderName.THS_API.value,
    days: int = 180,
    market: str = "cn",
) -> dict[str, object]:
    if _normalize_market(market) == "cn":
        from aquant.cn_strategy_lab import analysis
        return analysis(symbol, strategy_name)
    if strategy_name in GITHUB_STRATEGY_NAMES:
        from .github_skills.adapter import research_result
        if _normalize_market(market) != "cn":
            raise ValueError("该 GitHub 适配策略仅用于 A 股")
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        end = now.date() if (now.hour, now.minute) >= (15, 10) else now.date() - timedelta(days=1)
        while end.weekday() >= 5:
            end -= timedelta(days=1)
        bars_result = bars_payload(symbol, (end-timedelta(days=max(days,430))).isoformat(), end.isoformat(), provider_name, market="cn")
        bars = _bars_frame_from_payload(bars_result)
        known = bars[pd.to_datetime(bars["trade_date"]).dt.date <= end] if not bars.empty else bars
        result = research_result(str(bars_result["symbol"]),strategy_name,known,end,bars_result.get("dataSource","unknown"))
        actual_date = str(pd.to_datetime(known["trade_date"]).max().date()) if not known.empty else None
        result["data_quality"] = {"status": "ok" if actual_date == str(end) else "stale", "requested_completed_date": str(end), "last_observed_date": actual_date}
        result["quote"] = bars_result["quote"]
        return result
    if _normalize_market(market) == "us" and strategy_name in {item["name"] for item in us_strategy_catalog()}:
        end = date.today()
        start = end - timedelta(days=max(days, 120))
        bars_result = bars_payload(symbol, start.isoformat(), end.isoformat(), _market_provider_name("us"), market="us")
        bars = _bars_frame_from_payload(bars_result)
        run = run_us_backtest(bars, strategy_name)
        position = float((run.get("equity") or [{"position": 0}])[-1].get("position") or 0)
        action = "持有 / 偏强" if position > 0 else "空仓 / 观察"
        return {
            "symbol": str(bars_result["symbol"]),
            "strategy": strategy_name,
            "action": action,
            "action_label": action,
            "reason": run.get("strategyDescription", "") + f" 当前仓位 {position:.0%}；信号在收盘生成，次日开盘执行。",
            "quote": bars_result["quote"],
            "metrics": run.get("metrics", {}),
            "validation": run.get("validation", {}),
            "data_source": bars_result.get("dataSource"),
            "data_as_of": run.get("dataAsOf"),
        }
    if _normalize_market(market) == "us" and strategy_name == "32策略共识模型":
        consensus = consensus_payload(symbol, market=market, days=max(days, 180))
        counts = consensus["counts"]
        reason = (
            f"32 个条件中 bull={counts['bull']}、bear={counts['bear']}、neutral={counts['neutral']}。"
            f"当前结论为 {consensus['action']}；强信号阈值是 28 票，进攻阈值是 20 票。"
            "你可以在下方逐条查看趋势、动量、量价、波动和风控的投票原因。"
        )
        return {
            "symbol": str(consensus["symbol"]),
            "strategy": strategy_name,
            "action": str(consensus["action"]),
            "reason": reason,
            "quote": consensus["quote"],
            "consensus": consensus,
        }
    end = date.today()
    start = end - timedelta(days=days)
    bars_result = bars_payload(symbol, start.isoformat(), end.isoformat(), provider_name, market=market)
    bars = _bars_frame_from_payload(bars_result)
    engine_result = build_a_share_engine_result(bars, str(bars_result["symbol"])) if _normalize_market(market) == "cn" else {}
    if engine_result:
        engine_result["data_source"] = bars_result.get("dataSource", "unknown")
    strategy = _strategy_by_name(strategy_name)
    signals = strategy.generate(bars) if not bars.empty else []
    latest_close = float(bars_result["quote"].get("latestClose") or 0)
    ma5 = float(bars_result["quote"].get("ma5") or 0)
    ma20 = float(bars_result["quote"].get("ma20") or 0)
    change_pct = float(bars_result["quote"].get("changePct") or 0)

    if signals:
        signal = signals[-1]
        action = "\u4e70\u5165\u89c2\u5bdf" if signal.signal_type.value == "enter" else "\u5356\u51fa / \u51cf\u4ed3"
        reason = (
            f"{signal.reason}\uff1b"
            f"\u6700\u65b0\u6536\u76d8 {latest_close:.2f}\uff0c"
            f"MA5 {ma5:.2f}\uff0cMA20 {ma20:.2f}\uff0c"
            f"\u5f53\u65e5\u6da8\u8dcc\u5e45 {change_pct:.2%}\u3002"
        )
    else:
        if strategy_name == "\u53cc\u5747\u7ebf\u8d8b\u52bf\u7b56\u7565":
            gap_short = (latest_close / ma5 - 1) if ma5 else 0.0
            gap_mid = (latest_close / ma20 - 1) if ma20 else 0.0
            if ma5 >= ma20 and latest_close >= ma20:
                action = "\u504f\u5f3a\u89c2\u5bdf"
            elif latest_close < ma20:
                action = "\u504f\u5f31\u89c2\u5bdf"
            else:
                action = "\u7ee7\u7eed\u89c2\u5bdf"
            reason = (
                "\u4eca\u5929\u6ca1\u6709\u51fa\u73b0\u65b0\u7684\u5747\u7ebf\u91d1\u53c9\u6216\u6b7b\u53c9\uff0c"
                "\u6240\u4ee5\u7b56\u7565\u6682\u4e0d\u4e0b\u65b0\u6307\u4ee4\u3002"
                f"\u6700\u65b0\u6536\u76d8 {latest_close:.2f}\uff0cMA5 {ma5:.2f}\uff0cMA20 {ma20:.2f}\uff0c"
                f"\u80a1\u4ef7\u76f8\u5bf9 MA5 {gap_short:+.2%}\uff0c\u76f8\u5bf9 MA20 {gap_mid:+.2%}\uff0c"
                f"\u5f53\u65e5\u6da8\u8dcc\u5e45 {change_pct:.2%}\u3002"
            )
        elif strategy_name == "\u7a81\u7834\u7b56\u7565":
            recent_high = float(bars.tail(20)["high"].max()) if not bars.empty else latest_close
            distance = (latest_close / recent_high - 1) if recent_high else 0.0
            action = "\u504f\u5f3a\u89c2\u5bdf" if distance >= -0.02 else "\u7ee7\u7eed\u89c2\u5bdf"
            reason = (
                "\u4eca\u5929\u6ca1\u6709\u5f62\u6210\u6709\u6548\u7a81\u7834\u3002"
                f"\u6700\u65b0\u6536\u76d8 {latest_close:.2f}\uff0c\u8fd1 20 \u65e5\u9ad8\u70b9 {recent_high:.2f}\uff0c"
                f"\u8ddd\u79bb\u7a81\u7834\u4f4d {distance:+.2%}\uff0c\u5f53\u65e5\u6da8\u8dcc\u5e45 {change_pct:.2%}\u3002"
            )
        elif strategy_name in {"\u0052\u0053\u0049\u53cd\u8f6c\u7b56\u7565", "\u0052\u0053\u0049 \u53cd\u8f6c\u7b56\u7565"}:
            delta = bars["close"].diff()
            gains = delta.clip(lower=0).rolling(14).mean()
            losses = (-delta.clip(upper=0)).rolling(14).mean()
            rs = gains / losses.replace(0, pd.NA)
            rsi = (100 - (100 / (1 + rs))).fillna(50)
            latest_rsi = float(rsi.iloc[-1]) if not rsi.empty else 50.0
            if latest_rsi <= 35:
                action = "\u504f\u5f3a\u89c2\u5bdf"
            elif latest_rsi >= 70:
                action = "\u5356\u51fa / \u51cf\u4ed3"
            else:
                action = "\u7ee7\u7eed\u89c2\u5bdf"
            reason = (
                f"\u5f53\u524d RSI \u4e3a {latest_rsi:.1f}\uff0c"
                "\u5c1a\u672a\u8fdb\u5165\u660e\u786e\u7684\u8d85\u5356\u53cd\u5f39\u6216\u8d85\u4e70\u56de\u843d\u89e6\u53d1\u533a\u95f4\uff0c"
                f"\u6700\u65b0\u6536\u76d8 {latest_close:.2f}\uff0c\u5f53\u65e5\u6da8\u8dcc\u5e45 {change_pct:.2%}\u3002"
            )
        elif strategy_name == "A股趋势动量策略":
            ma60 = float(bars["close"].rolling(60).mean().iloc[-1]) if len(bars) >= 60 else 0.0
            previous_high = float(bars["high"].tail(21).iloc[:-1].max()) if len(bars) >= 21 else latest_close
            latest_volume = float(bars["volume"].iloc[-1]) if not bars.empty else 0.0
            avg_volume = float(bars["volume"].tail(20).mean() or 0) if not bars.empty else 0.0
            volume_ratio = latest_volume / avg_volume if avg_volume else 0.0
            high20 = float(bars["high"].tail(20).max()) if not bars.empty else latest_close
            drawdown = latest_close / high20 - 1 if high20 else 0.0
            action = "偏强观察" if latest_close > previous_high and latest_close > ma20 > ma60 and volume_ratio >= 1.2 else "继续观察"
            reason = (
                f"A股策略检查：收盘 {latest_close:.2f}，MA20 {ma20:.2f}，MA60 {ma60:.2f}，"
                f"距20日高点 {latest_close / previous_high - 1:+.2%}，成交量为20日均量 {volume_ratio:.2f} 倍，"
                f"近20日回撤 {drawdown:.2%}。未满足的条件不会产生买入信号。"
            )
        else:
            volume_ratio = 0.0
            if not bars.empty:
                latest_volume = float(bars["volume"].iloc[-1])
                avg_volume = float(bars["volume"].tail(10).mean() or 0)
                volume_ratio = latest_volume / avg_volume if avg_volume else 0.0
            action = "\u504f\u5f3a\u89c2\u5bdf" if ma5 >= ma20 and volume_ratio >= 1.1 else "\u7ee7\u7eed\u89c2\u5bdf"
            reason = (
                "\u4ef7\u683c\u548c\u91cf\u80fd\u8fd8\u6ca1\u6709\u540c\u65f6\u6ee1\u8db3\u653e\u91cf\u8d8b\u52bf\u6761\u4ef6\u3002"
                f"\u6700\u65b0\u6536\u76d8 {latest_close:.2f}\uff0cMA5 {ma5:.2f}\uff0cMA20 {ma20:.2f}\uff0c"
                f"\u91cf\u6bd4\u7ea6 {volume_ratio:.2f}\uff0c\u5f53\u65e5\u6da8\u8dcc\u5e45 {change_pct:.2%}\u3002"
            )
    result = {
        "symbol": str(bars_result["symbol"]),
        "strategy": strategy_name,
        "action": action,
        "action_label": action,
        "reason": reason,
        "quote": bars_result["quote"],
    }
    if engine_result:
        result.update({key: value for key, value in engine_result.items() if key not in {"symbol", "action", "reason", "quote"}})
        result["engine_action"] = engine_result["action"]
        result["engine_reason"] = "；".join([*engine_result.get("passed_conditions", []), *engine_result.get("failed_conditions", [])])
        try:
            confidence = engine_result.get("confidence") or {}
            research_store().save_signal_snapshot(
                {
                    "account_id": None,
                    "symbol": result["symbol"],
                    "signal_date": engine_result.get("signal_date") or date.today().isoformat(),
                    "action_code": engine_result.get("action_code", "data_insufficient"),
                    "opportunity_score": engine_result.get("opportunity_score"),
                    "short_score": engine_result.get("short_score"),
                    "trend_score": engine_result.get("trend_score"),
                    "risk_score": engine_result.get("risk_score"),
                    "confidence_score": confidence.get("score") if isinstance(confidence, dict) else confidence,
                    "features": {
                        **(engine_result.get("features") or {}),
                        "quote": result["quote"],
                        "market_regime": engine_result.get("market_regime"),
                    },
                    "passed_conditions": engine_result.get("passed_conditions", []),
                    "failed_conditions": engine_result.get("failed_conditions", []),
                    "risk_tags": engine_result.get("risk_tags", []),
                    "quote": result["quote"],
                    "data_source": engine_result.get("data_source", "unknown"),
                    "data_as_of": engine_result.get("data_as_of") or result["quote"].get("latestDate") or date.today().isoformat(),
                    "strategy_version": engine_result.get("strategy_version", "unknown"),
                    "parameter_version": engine_result.get("strategy_parameter_version", "unknown"),
                }
            )
        except Exception:
            # Snapshot persistence must never make a live research response fail.
            pass
    return result

def strategy_combination_payload(
    symbols: str,
    strategies: str,
    *,
    provider_name: str = DataProviderName.THS_API.value,
    days: int = 180,
    market: str = "cn",
) -> dict[str, object]:
    """Research-only multi-stock/multi-strategy scorecard.

    This endpoint never writes the paper account and never changes the
    autonomous router.  It gives the strategy-center a transparent vote table
    for the stocks and strategies selected by the user.
    """
    if _normalize_market(market) == "cn":
        from aquant.cn_strategy_lab import compare
        return compare(symbols, strategies)
    symbol_list = list(dict.fromkeys(item.strip().upper() for item in symbols.split(",") if item.strip()))[:20]
    strategy_list = list(dict.fromkeys(item.strip() for item in strategies.split(",") if item.strip()))
    available = set(STRATEGY_POLICY) | GITHUB_STRATEGY_NAMES | {name for _key, name, _description in ADVANCED_STRATEGY_SPECS} | {item["name"] for item in us_strategy_catalog()}
    strategy_list = [name for name in strategy_list if name in available][:16]
    if not symbol_list:
        raise ValueError("请至少选择一只股票。")
    if not strategy_list:
        raise ValueError("请至少选择一个策略。")

    def score_for(result: dict[str, object]) -> float:
        if isinstance(result.get("score"), (int,float)):
            return max(0.,min(100.,float(result["score"])))
        for key in ("opportunity_score", "confidence_score", "trend_score"):
            value = result.get(key)
            if isinstance(value, (int, float)):
                return max(0.0, min(100.0, float(value)))
        action = str(result.get("action") or "")
        if "卖出" in action or "减仓" in action:
            return 25.0
        if "买入" in action or "偏强" in action:
            return 75.0
        if "偏弱" in action:
            return 35.0
        return 50.0

    items: list[dict[str, object]] = []
    for symbol in symbol_list:
        votes: list[dict[str, object]] = []
        for strategy_name in strategy_list:
            try:
                result = strategy_analysis_payload(
                    symbol,
                    strategy_name,
                    provider_name=provider_name,
                    days=max(120, min(int(days), 720)),
                    market=market,
                )
                votes.append({
                    "strategy": strategy_name,
                    "action": result.get("action") or "数据不足",
                    "score": round(score_for(result), 2),
                    "reason": result.get("reason") or "",
                    "data_as_of": result.get("data_as_of") or result.get("quote", {}).get("latestDate"),
                    "score_available": result.get("score_available", True),
                    "logic_steps": result.get("logic_steps", []),
                    "components": result.get("components", {}),
                    "unavailable": result.get("unavailable", {}),
                    "sources": result.get("sources", []),
                })
            except Exception as exc:
                votes.append({
                    "strategy": strategy_name,
                    "action": "数据不可用",
                    "score": 0.0,
                    "reason": f"{type(exc).__name__}: {str(exc)[:120]}",
                    "data_as_of": None,
                    "score_available": False,
                })
        scores = [float(vote["score"]) for vote in votes if vote.get("score_available", True)]
        combined_score = round(sum(scores) / len(scores), 2) if scores else 0.0
        buy_votes = sum(1 for vote in votes if "买入" in str(vote["action"]) or "偏强" in str(vote["action"]))
        sell_votes = sum(1 for vote in votes if "卖出" in str(vote["action"]) or "减仓" in str(vote["action"]))
        if buy_votes > sell_votes and combined_score >= 65:
            combined_action = "组合偏强"
        elif sell_votes > buy_votes and combined_score <= 40:
            combined_action = "组合偏弱"
        else:
            combined_action = "继续观察"
        if not scores:
            combined_action = "数据不足"
        items.append({
            "symbol": symbol,
            "strategies": votes,
            "combined": {
                "score": combined_score,
                "action": combined_action,
                "buy_votes": buy_votes,
                "sell_votes": sell_votes,
                "total_votes": len(votes),
                "scored_votes": len(scores),
                "score_available": bool(scores),
                "method": "available_strategy_score_mean; missing scores excluded",
                "overlap_notice": "GitHub融合与子因子同时选择会重复计权；组合分不是胜率",
            },
        })
    ranked = sorted((item for item in items if item["combined"]["score_available"]), key=lambda item: -item["combined"]["score"])[:10]
    total_score = sum(float(item["combined"]["score"]) for item in ranked)
    for item in items:
        item["combined"]["target_weight_cap"] = 0.0
    if total_score > 0:
        for item in ranked:
            item["combined"]["target_weight_cap"] = min(.1, .8 * float(item["combined"]["score"]) / total_score)
    return {
        "status": "ok",
        "mode": "research_only",
        "symbols": symbol_list,
        "strategies": strategy_list,
        "items": items,
        "allocation": {"max_single_position": .1, "max_total_exposure": .8, "max_holdings": 10,
                       "cash_weight": 1-sum(item["combined"]["target_weight_cap"] for item in items),
                       "method": "proportional_available_scores_then_cap; residual_cash_retained"},
        "data_source": "Tushare Pro" if _market_provider_name(market) == DataProviderName.TUSHARE.value else _market_provider_name(market),
    }


def backtest_payload(
    symbol: str,
    strategy_name: str,
    *,
    provider_name: str = DataProviderName.THS_API.value,
    days: int = 360,
    market: str = "cn",
) -> dict[str, object]:
    if _normalize_market(market) == "us":
        end = date.today()
        start = end - timedelta(days=days)
        bars_result = bars_payload(symbol, start.isoformat(), end.isoformat(), provider_name, market=market)
        bars = _bars_frame_from_payload(bars_result)
        result = run_us_backtest(bars, strategy_name)
        result.update(
            {
                "symbol": str(bars_result["symbol"]),
                "dataSource": bars_result.get("dataSource", "Yahoo Finance"),
                "dataAsOf": bars_result.get("quote", {}).get("latestDate") or result.get("dataAsOf"),
                "strategyVersion": "us_quant_v1",
                "strategyParameterVersion": "us_quant_defaults_v1",
                "dataVersion": "provider_daily_ohlcv",
                "adjustmentVersion": "provider_default",
            }
        )
        return result
    end = date.today()
    start = end - timedelta(days=days)
    bars_result = bars_payload(symbol, start.isoformat(), end.isoformat(), provider_name, market=market)
    bars = _bars_frame_from_payload(bars_result)
    if bars.empty:
        return {"symbol": symbol, "strategy": strategy_name, "metrics": {}, "equity": [], "trades": []}

    df = bars.sort_values("trade_date").reset_index(drop=True).copy()
    df["return"] = df["close"].pct_change().fillna(0)
    strategy = None if strategy_name == "32策略共识模型" else _strategy_by_name(strategy_name)
    if strategy_name == "32策略共识模型":
        positions: list[float] = []
        position = 0.0
        for index in range(len(df)):
            if index < 60:
                positions.append(position)
                continue
            result = build_consensus(df.iloc[: index + 1])
            if result.bull_votes >= 20:
                position = 1.0
            elif result.bear_votes >= 20:
                position = 0.0
            positions.append(position)
        df["position"] = pd.Series(positions, index=df.index).shift(1).fillna(0)
    elif isinstance(strategy, MovingAverageStrategy):
        short_ma = df["close"].rolling(strategy.short_window).mean()
        long_ma = df["close"].rolling(strategy.long_window).mean()
        df["position"] = (short_ma > long_ma).astype(float).shift(1).fillna(0)
    elif isinstance(strategy, BreakoutStrategy):
        prior_high = df["high"].rolling(strategy.lookback).max().shift(1)
        df["position"] = (df["close"] > prior_high).astype(float).replace(0, pd.NA).ffill().fillna(0).shift(1).fillna(0)
    elif isinstance(strategy, RSIStrategy):
        delta = df["close"].diff()
        gains = delta.clip(lower=0).rolling(strategy.window).mean()
        losses = (-delta.clip(upper=0)).rolling(strategy.window).mean()
        rs = gains / losses.replace(0, pd.NA)
        rsi = (100 - (100 / (1 + rs))).fillna(50)
        df["position"] = (rsi < strategy.oversold).astype(float).replace(0, pd.NA).ffill().fillna(0).shift(1).fillna(0)
    elif isinstance(strategy, AShareTrendMomentumStrategy):
        ma20 = df["close"].rolling(20).mean()
        ma60 = df["close"].rolling(60).mean()
        prior_high = df["high"].rolling(strategy.breakout_window).max().shift(1)
        avg_volume = df["volume"].rolling(20).mean()
        high20 = df["high"].rolling(20).max()
        drawdown = df["close"] / high20 - 1
        entry = (df["close"] > prior_high) & (df["close"] > ma20) & (ma20 > ma60) & (df["volume"] >= avg_volume * 1.2)
        exit_signal = (df["close"] < ma20) | (ma20 < ma60) | (drawdown <= -0.08)
        direction = pd.Series(pd.NA, index=df.index, dtype="object")
        direction.loc[entry] = 1.0
        direction.loc[exit_signal] = 0.0
        df["position"] = direction.ffill().fillna(0).astype(float).shift(1).fillna(0)
    elif isinstance(strategy, AdvancedAShareStrategy):
        # The strategy computes each day's state from data available up to that day;
        # shifting execution by one bar preserves the T+1 rule and avoids look-ahead.
        df["position"] = strategy.position_series(df).shift(1).fillna(0.0)
    else:
        price_ma = df["close"].rolling(5).mean()
        volume_ma = df["volume"].rolling(10).mean()
        df["position"] = ((df["close"] > price_ma) & (df["volume"] > volume_ma)).astype(float).shift(1).fillna(0)

    df["turnover"] = df["position"].diff().abs().fillna(0)
    buy_turnover = df["position"].diff().clip(lower=0).fillna(0)
    sell_turnover = (-df["position"].diff()).clip(lower=0).fillna(0)
    commission_rate = 0.0003
    stamp_duty_rate = 0.0005
    slippage_rate = 0.0005
    df["transaction_cost"] = (
        buy_turnover * (commission_rate + slippage_rate)
        + sell_turnover * (commission_rate + stamp_duty_rate + slippage_rate)
    )
    df["strategy_return"] = df["return"] * df["position"] - df["transaction_cost"]
    df["equity"] = (1 + df["strategy_return"]).cumprod()
    df["peak"] = df["equity"].cummax()
    df["drawdown"] = df["equity"] / df["peak"] - 1
    trades = int(df["position"].diff().abs().fillna(0).sum())
    active_returns = df.loc[df["position"] > 0, "strategy_return"]
    win_rate = 0.0 if active_returns.empty else float((active_returns > 0).mean())
    total_return = float(df["equity"].iloc[-1] - 1)
    benchmark_return = float(df["close"].iloc[-1] / df["close"].iloc[0] - 1) if float(df["close"].iloc[0]) else 0.0
    metrics = {
        "totalReturn": round(total_return, 6),
        "benchmarkReturn": round(benchmark_return, 6),
        "excessReturn": round(total_return - benchmark_return, 6),
        "maxDrawdown": round(float(df["drawdown"].min()), 6),
        "trades": trades,
        "winRate": round(win_rate, 6),
        "latestClose": round(float(df["close"].iloc[-1]), 4),
        "commissionRate": commission_rate,
        "stampDutyRate": stamp_duty_rate,
        "slippageRate": slippage_rate,
        "transactionCost": round(float(df["transaction_cost"].sum()), 6),
        "costModelStatus": "proportional_estimate",
    }
    return {
        "symbol": str(bars_result["symbol"]),
        "strategy": strategy_name,
        "dataSource": bars_result.get("dataSource", "unknown"),
        "dataAsOf": bars_result.get("quote", {}).get("latestDate"),
        "strategyVersion": "legacy_strategy_adapter_v1",
        "strategyParameterVersion": "legacy_parameters_v1",
        "dataVersion": "unversioned",
        "adjustmentVersion": "provider_default",
        "metrics": metrics,
        "equity": [
            {
                "date": str(row["trade_date"]),
                "equity": round(float(row["equity"]), 6),
                "drawdown": round(float(row["drawdown"]), 6),
                "position": round(float(row["position"]), 2),
            }
            for _, row in df.tail(160).iterrows()
        ],
        "trades": [
            {"date": str(row["trade_date"]), "action": "开仓" if row["position"] > 0 else "空仓", "close": float(row["close"])}
            for _, row in df.loc[df["position"].diff().abs().fillna(0) > 0].tail(20).iterrows()
        ],
    }


def optimizer_payload(
    symbol: str,
    *,
    provider_name: str = DataProviderName.THS_API.value,
    days: int = 540,
    market: str = "cn",
) -> dict[str, object]:
    end = date.today()
    start = end - timedelta(days=days)
    bars_result = bars_payload(symbol, start.isoformat(), end.isoformat(), provider_name, market=market)
    bars = _bars_frame_from_payload(bars_result)
    windows = [(3, 10), (5, 20), (8, 30), (10, 30), (13, 55), (20, 60)]
    result = optimize_moving_average(bars, windows)
    return {
        "symbol": str(bars_result["symbol"]),
        "results": [
            {
                "shortWindow": int(row["short_window"]),
                "longWindow": int(row["long_window"]),
                "returnPct": round(float(row["return_pct"]), 6),
                "trades": int(row["trades"]),
            }
            for _, row in result.head(10).iterrows()
        ],
    }


def screener_payload(symbols: str, *, provider_name: str = DataProviderName.THS_API.value, market: str = "cn") -> dict[str, object]:
    candidates = [item.strip().upper() for item in symbols.replace("\n", ",").split(",") if item.strip()]
    if not candidates:
        candidates = ["AAPL", "NVDA", "MSFT"] if _normalize_market(market) == "us" else ["000001.SZ", "600519.SH", "300750.SZ", "300059.SZ", "002402.SZ"]
    targets = candidates[:12]

    def scan_symbol(symbol: str) -> dict[str, object]:
        try:
            if _normalize_market(market) == "us":
                consensus = consensus_payload(symbol, market=market, days=220)
                quote = consensus["quote"]
                counts = consensus["counts"]
                return {
                    "symbol": str(consensus["symbol"]),
                    "name": next((item["name"] for item in US_SYMBOL_CATALOG if item["symbol"] == symbol), symbol),
                    "score": int(consensus["score"]),
                    "latestClose": quote["latestClose"],
                    "changePct": quote["changePct"],
                    "signal": consensus["action"],
                    "reason": f"32策略共识：bull={counts['bull']}，bear={counts['bear']}，neutral={counts['neutral']}；{consensus['action']}。",
                }
            analysis = strategy_analysis_payload(symbol, "双均线趋势策略", provider_name=provider_name, days=220, market=market)
            quote = analysis["quote"]
            score = 50
            score += 12 if quote["latestClose"] >= quote["ma20"] else -8
            score += 8 if quote["ma5"] >= quote["ma20"] else -6
            score += 6 if quote["changePct"] >= 0 else -4
            return {
                "symbol": symbol,
                "name": next((item["name"] for item in (US_SYMBOL_CATALOG if _normalize_market(market) == "us" else SYMBOL_CATALOG) if item["symbol"] == symbol), symbol),
                "score": analysis.get("score", max(0, min(100, int(score)))),
                "opportunityScore": analysis.get("opportunity_score"),
                "shortScore": analysis.get("short_score"),
                "trendScore": analysis.get("trend_score"),
                "riskScore": analysis.get("risk_score"),
                "actionCode": analysis.get("action_code"),
                "confidence": analysis.get("confidence"),
                "marketRegime": analysis.get("market_regime"),
                "passedConditions": analysis.get("passed_conditions", []),
                "failedConditions": analysis.get("failed_conditions", []),
                "riskTags": analysis.get("risk_tags", []),
                "latestClose": quote["latestClose"],
                "changePct": quote["changePct"],
                "signal": analysis["action"],
                "reason": analysis["reason"],
            }
        except Exception as exc:
            return {
                "symbol": symbol,
                "name": symbol,
                "score": 0,
                "latestClose": 0,
                "changePct": 0,
                "signal": "数据异常",
                "reason": str(exc),
            }

    rows: list[dict[str, object]] = []
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(targets)))) as executor:
        futures = [executor.submit(scan_symbol, symbol) for symbol in targets]
        for future in as_completed(futures):
            rows.append(future.result())
    rows.sort(key=lambda item: item["score"], reverse=True)
    return {"items": rows}


def _us_board_row(symbol: str, max_price: float) -> dict[str, object] | None:
    provider = create_market_data_provider(DataProviderName.US_STOCK.value)
    quote_reader = getattr(provider, "quote", None)
    quote = quote_reader(symbol) if callable(quote_reader) else None
    if not quote:
        return None
    latest = float(quote.get("latestClose") or 0)
    if latest <= 0 or latest > max_price:
        return None
    end = date.today()
    bars = provider.daily_bars(symbol, (end - timedelta(days=540)).isoformat(), end.isoformat())
    if len(bars) < 80:
        return None
    strategy_rows = []
    for strategy_name in ("美股趋势动量", "美股多因子趋势组合"):
        result = run_us_backtest(bars, strategy_name)
        metrics = result.get("metrics", {})
        oos = result.get("validation", {}).get("outOfSample", {})
        strategy_rows.append({
            "strategy": strategy_name,
            "totalReturn": metrics.get("totalReturn", 0),
            "oosReturn": oos.get("totalReturn", 0),
            "maxDrawdown": metrics.get("maxDrawdown", 0),
            "position": (result.get("equity") or [{}])[-1].get("position", 0),
            "action": (result.get("trades") or [{}])[-1].get("action", "观望"),
            "dataAsOf": result.get("dataAsOf"),
        })
    oos_values = [float(item["oosReturn"] or 0) for item in strategy_rows]
    drawdowns = [abs(float(item["maxDrawdown"] or 0)) for item in strategy_rows]
    positions = [float(item["position"] or 0) for item in strategy_rows]
    # Rank by forward holdout performance and risk-adjusted persistence, not by
    # today's price jump alone.  A current long signal cannot rescue a deeply
    # negative OOS return or a very large historical drawdown.
    score = max(0, min(100, round(50 + 180 * sum(oos_values) / len(oos_values) + 20 * sum(positions) / len(positions) + 100 * float(quote.get("changePct") or 0) - 80 * sum(drawdowns) / len(drawdowns))))
    actions = [str(item["action"]) for item in strategy_rows]
    action = "组合观察" if all(item == "观望" for item in actions) else ("组合偏多" if sum(positions) >= 0.95 else "组合偏空/观望")
    return {
        "symbol": symbol,
        "name": str(quote.get("name") or symbol),
        "latestClose": latest,
        "changePct": float(quote.get("changePct") or 0),
        "score": score,
        "signal": action,
        "strategies": strategy_rows,
        "asOf": str(quote.get("asOf") or ""),
        "dataSource": "Futu OpenD",
        "paperOnly": True,
    }


def _refresh_us_quant_board(max_price: float) -> None:
    try:
        rows: list[dict[str, object]] = []
        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(_us_board_row, symbol, max_price) for symbol in US_UNDER_100_UNIVERSE]
            for future in as_completed(futures):
                try:
                    row = future.result()
                except Exception:
                    row = None
                if row:
                    rows.append(row)
        rows.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
        _US_QUANT_CACHE["payload"] = {
            "status": "ok" if rows else "unavailable",
            "market": "us",
            "maxPrice": max_price,
            "items": rows[:12],
            "dataSource": "Futu OpenD",
            "updatedAt": int(time.time()),
            "paperOnly": True,
            "methodology": "540日历史日线；次日开盘成交；趋势动量与多因子组合各50%；含交易成本/滑点；仅研究排序，不构成买卖指令。",
        }
        _US_QUANT_CACHE["expires_at"] = time.time() + 300
    finally:
        _US_REFRESHING.discard("quant")


def us_quant_board_payload(max_price: float = 100.0) -> dict[str, object]:
    max_price = max(1.0, min(float(max_price), 1000.0))
    payload = dict(_US_QUANT_CACHE["payload"])  # type: ignore[arg-type]
    if time.time() >= float(_US_QUANT_CACHE["expires_at"]) and "quant" not in _US_REFRESHING:
        _US_REFRESHING.add("quant")
        threading.Thread(target=_refresh_us_quant_board, args=(max_price,), daemon=True).start()
    return payload


def journal_payload(token: str, *, store: PortfolioStore | None = None) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    return {"account": account_payload(account), "items": [asdict(entry) for entry in current_store.list_journal(account.id)]}


def research_signals_payload(symbol: str = "", limit: int = 50, *, store: ResearchStore | None = None) -> dict[str, object]:
    current_store = store or research_store()
    items = current_store.list_signal_snapshots(limit=limit, symbol=symbol.strip().upper() or None)
    public_items = [item for item in items if item.get("account_id") is None]
    for item in public_items:
        item.pop("account_id", None)
        item.pop("features", None)
        item.pop("quote", None)
    return {"status": "ok", "items": public_items, "updated_at": int(time.time())}


def research_model_status_payload() -> dict[str, object]:
    return {"status": "ok", "model": model_status()}


def _fetch_paper_mark_quote(symbol: str) -> dict[str, object] | None:
    """Background display-only snapshot; never touches execution or the ledger."""
    provider = create_market_data_provider(
        _market_provider_name("cn"),
        tushare_token=os.getenv("TUSHARE_TOKEN"),
        fuyao_token=os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY"),
    )
    if hasattr(provider, "timeout"):
        provider.timeout = min(float(provider.timeout), 8)
    reader = getattr(provider, "quote", None)
    return reader(symbol) if callable(reader) else None


def paper_trading_status_payload(store_: PaperTradingStore | None = None, *, account_name: str | None = None) -> dict[str, object]:
    """Read-only telemetry for the system paper account; no live-broker path exists."""
    worker_account = os.getenv("AQUANT_PAPER_ACCOUNT", "system-paper-v1").strip() or "system-paper-v1"
    account_name = account_name or os.getenv("AQUANT_PAPER_DISPLAY_ACCOUNT", "").strip() or worker_account
    if account_name not in {worker_account, "system-paper-target-scenario-2026q3"}:
        raise ValueError("不支持的纸面账户")
    target_active = account_name == "system-paper-target-scenario-2026q3" and os.getenv("AQUANT_PAPER_TARGET_ENABLED", "false").lower() in {"true","1","yes"}
    is_scenario = account_name == "system-paper-target-scenario-2026q3" and not target_active
    current_store = store_ or PaperTradingStore()
    payload = current_store.status(account_name)
    paper_account = current_store.account(account_name)
    # The automatic account is autonomous: strategy settings saved by the
    # research UI never constrain its daily router.
    enabled_strategies = list(STRATEGY_POLICY)
    candidates = payload.get("candidates", []) if isinstance(payload.get("candidates"), list) else []
    latest_candidate_date = max((str(item.get("trade_date") or "") for item in candidates), default="")
    latest_candidates = [item for item in candidates if str(item.get("trade_date") or "") == latest_candidate_date]
    positions = payload.get("positions", []) if isinstance(payload.get("positions"), list) else []
    quote_status = {
        "enabled": not is_scenario and os.getenv("AQUANT_PAPER_LIVE_QUOTES", "false").strip().lower() in {"1", "true", "yes"},
        "available": False,
        "source": "账本最近标记价",
        "refreshed_at": None,
        "refreshing": False,
        "unavailable_count": 0,
        "valuation_mode": "ledger_last_mark",
    }
    if quote_status["enabled"] and positions:
        for position in positions:
            symbol = str(position.get("symbol") or "").upper()
            if not symbol:
                continue
            mark_state = _PAPER_MARK_CACHE.get(symbol, _fetch_paper_mark_quote)
            quote = mark_state["quote"]
            quote_status["refreshing"] = bool(quote_status["refreshing"] or mark_state["refreshing"])
            if quote:
                position["last_price"] = round(float(quote.get("latestClose") or position.get("last_price") or 0), 4)
                position["price_as_of"] = quote.get("quoteAsOf") or None
                position["price_source"] = quote.get("dataSource") or "Tushare Pro realtime_quote"
                quote_status["available"] = True
                quote_status["source"] = position["price_source"]
                quote_status["refreshed_at"] = max(int(quote_status["refreshed_at"] or 0), int(mark_state["refreshed_at"] or 0)) or None
            else:
                position["price_as_of"] = None
                position["price_source"] = "账本最近标记价"
                quote_status["unavailable_count"] += 1
        quote_status["valuation_mode"] = "mixed_snapshot_and_ledger" if quote_status["available"] and quote_status["unavailable_count"] else "snapshot" if quote_status["available"] else "ledger_last_mark"
    strategy_results = []
    for strategy_name in STRATEGY_POLICY:
        rows: list[dict[str, object]] = []
        scores: list[float] = []
        for item in latest_candidates:
            votes = item.get("strategy_votes") if isinstance(item.get("strategy_votes"), list) else []
            matched = [vote for vote in votes if isinstance(vote, dict) and str(vote.get("strategy") or "") == strategy_name]
            if matched:
                rows.append(item)
                scores.extend(float(vote.get("score") or 0) for vote in matched)
            elif not votes and str(item.get("strategy_name") or "") == strategy_name:
                rows.append(item)
                scores.append(float(item.get("selection_score") or 0))
        strategy_positions = [item for item in positions if str(item.get("strategy_name") or "") == strategy_name]
        strategy_results.append(
            {
                "strategy": strategy_name,
                "enabled": strategy_name in enabled_strategies,
                "score": round(max(scores, default=0.0), 2),
                "candidate_count": len(rows),
                "selected_count": sum(1 for item in rows if bool(item.get("selected"))),
                "position_count": len(strategy_positions),
                "execution_supported": strategy_name != "32策略共识模型",
            }
        )
    enabled_scores = [float(item["score"]) for item in strategy_results if bool(item["enabled"]) and int(item["candidate_count"]) > 0]
    combined_score = round(sum(enabled_scores) / len(enabled_scores), 2) if enabled_scores else 0.0
    combined_result = "买入候选" if combined_score >= 70 else "持有/观察" if combined_score >= 50 else "暂不交易"
    payload["configuration"] = {
        "strategy": "自动策略路由 v3（系统自主组合）",
        "execution": "signal_at_close_next_available_open",
        "max_holdings": 10,
        "dynamic_universe": os.getenv("AQUANT_PAPER_DYNAMIC_UNIVERSE", "false").strip().lower() in {"1", "true", "yes"},
        "history_limit": min(100, max(1, int(os.getenv("AQUANT_PAPER_HISTORY_LIMIT", "50")))),
        "min_turnover": float(os.getenv("AQUANT_PAPER_MIN_TURNOVER", "50000000")),
        "max_industry_positions": max(1, int(os.getenv("AQUANT_PAPER_MAX_INDUSTRY_POSITIONS", "2"))),
        "industry_risk_rule": "单一行业最多 2 个新建仓位；已有持仓保留并只做风险跟踪。",
        "strategy_policy": STRATEGY_POLICY,
        "available_strategies": list(STRATEGY_POLICY),
        "execution_strategies": [name for name in STRATEGY_POLICY if name != "32策略共识模型"],
        "enabled_strategies": enabled_strategies,
        "autonomous": True,
        "strategy_selection": "系统每天根据市场状态让匹配策略共同投票，自动汇总后决定买入、卖出或观望。",
    }
    from aquant.cn_strategy_contract import automatic_contract
    payload["configuration"]["automatic_contract"] = automatic_contract()
    from .cn_policy import enabled as policy_enabled, LIMITS, sleeve_usage
    if policy_enabled() and paper_account is not None:
        payload["configuration"].update(strategy="科技主池 + 独立防御仓 v1", execution="frozen_daily_intraday_confirmation", strategy_selection="已完成日线条件筛选；盘中使用有效当前报价复核原入场区间与风险线。GitHub 融合分仅作影子对照。")
        monitor = {"policy":"tech_core_v1", "limits": LIMITS, "aggregate_limit":.40, "usage_cny":sleeve_usage(current_store,paper_account.id,{}), "checks":[], "intraday":{}, "news":{}}
        with current_store._connect() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_entry_checks'").fetchone():
                monitor["checks"]=[dict(row) for row in db.execute("SELECT * FROM paper_entry_checks WHERE account_id=? ORDER BY observed_at DESC LIMIT 30",(paper_account.id,))]
        for key,filename in [("intraday","cn-intraday-status.json"),("news","cn-news-status.json"),("tushare","cn-tushare-status.json"),("events","cn-event-review-status.json")]:
            try:
                path=current_store.path.parent / filename
                if path.exists() and path.stat().st_size<1500000:
                    value=json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(value,dict):monitor[key]=value
            except (OSError,ValueError):
                monitor[key]={"status":"unavailable"}
        from aquant.order_times import decorate_orders
        with current_store._connect() as db:
            evidence = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_intraday_fill_evidence'").fetchone():
                evidence = {row["order_id"]:dict(row) for row in db.execute("SELECT e.* FROM paper_intraday_fill_evidence e JOIN paper_orders o ON o.id=e.order_id WHERE o.account_id=?",(paper_account.id,))}
        decorate_orders(payload.get("orders",[]),evidence)
        from aquant.cn_portfolio_guard import read_guard
        with current_store._connect() as db:
            monitor["portfolio_guard"] = read_guard(db,paper_account.id)
        monitor["governance_enabled"] = os.getenv("AQUANT_CN_GOVERNANCE","false").lower()=="true"
        from aquant.cn_skill_experiment import ROLES
        from aquant.cn_intraday_signal_research import readiness
        monitor["strategy_roles"] = ROLES
        monitor["intraday_project"] = readiness(monitor.get("tushare",{}))
        with current_store._connect() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_guard_observations'").fetchone():
                row=db.execute("SELECT payload FROM paper_guard_observations WHERE account_id=?",(paper_account.id,)).fetchone()
                monitor["portfolio_guard_observation"] = json.loads(row[0]) if row else None
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_skill_experiments'").fetchone():
                row=db.execute("SELECT payload FROM paper_skill_experiments WHERE account_id=? ORDER BY as_of DESC LIMIT 1",(paper_account.id,)).fetchone()
                monitor["skill_experiment"] = json.loads(row[0]) if row else None

        payload["decision_monitor"]=monitor
    payload["strategy_results"] = strategy_results
    payload["quote_status"] = quote_status
    payload["combined_strategy"] = {
        "score": combined_score,
        "result": combined_result,
        "trade_date": latest_candidate_date or None,
        "voting_strategy_count": len(enabled_scores),
    }
    try:
        from .github_skills.adapter import skill_status
        payload["github_skills"] = skill_status(current_store.path, paper_account.id, os.getenv("AQUANT_GITHUB_SKILLS_MODE", "off"))
    except Exception:
        payload["github_skills"] = {"mode": "unavailable", "engine": "deterministic_rules", "sources": [], "latest": None, "review": {"summary": {"total_trades": 0, "total_pnl": 0, "win_rate": 0}, "fees": 0}}
    payload["account_kind"] = "target_scenario" if is_scenario else "active_target_paper" if target_active else "continuous_paper"
    if target_active:
        payload["account_description"] = "原目标情景账本保留；启用日期后的新增记录为持续纸面运行，不将历史情景收益归因于新策略。"
        payload["automation"] = {"enabled": True, "start_date": os.getenv("AQUANT_PAPER_TARGET_START_DATE"), "signal_after": os.getenv("AQUANT_PAPER_RUN_AFTER", "15:10"), "execution": "frozen_daily_intraday_confirmation" if policy_enabled() else "next_available_open"}
    if is_scenario:
        payload["configuration"]["autonomous"] = False
        payload["github_skills"]["mode"] = "historical_scenario"
        payload["account_description"] = "原站默认目标情景账户；历史情景、事后筛选，不代表持续运行账户的收益。"
    # Display-only identities: local complete directory includes risk/ST names
    # excluded from the trading universe. Fresh daily directory labels take priority.
    from pathlib import Path
    from .stock_identity import attach_stock_names
    metadata = []
    try:
        directory = Path(os.getenv("AQUANT_STOCK_UNIVERSE_PATH", "data/stock_universe_ths.json"))
        if directory.exists() and directory.stat().st_size < 8_000_000:
            raw = json.loads(directory.read_text(encoding="utf-8"))
            metadata = raw if isinstance(raw, list) else raw.get("item", []) if isinstance(raw, dict) else []
    except (OSError, ValueError):
        metadata = []
    if paper_account is not None:
        with current_store._connect() as db:
            metadata += [dict(row) for row in db.execute("SELECT symbol,name FROM paper_universe_rows WHERE account_id=? AND trade_date=(SELECT MAX(trade_date) FROM paper_universe_rows WHERE account_id=?)", (paper_account.id, paper_account.id))]
    attach_stock_names(payload, metadata)
    return payload


def paper_strategy_summary_payload(store_: PaperTradingStore | None = None) -> dict[str, object]:
    target_enabled = os.getenv("AQUANT_PAPER_TARGET_ENABLED", "false").lower() in {"true","1","yes"}
    summary_account = os.getenv("AQUANT_PAPER_DISPLAY_ACCOUNT", "").strip() if target_enabled else ""
    payload = paper_trading_status_payload(store_, account_name=summary_account or os.getenv("AQUANT_PAPER_ACCOUNT", "system-paper-v1").strip() or "system-paper-v1")
    positions = payload.get("positions", []) if isinstance(payload.get("positions"), list) else []
    return {
        "status": payload.get("status", "ready"),
        "mode": "paper_only",
        "configuration": payload.get("configuration", {}),
        "strategy_results": payload.get("strategy_results", []),
        "combined_strategy": payload.get("combined_strategy", {}),
        "position_overview": [
            {
                "name": item.get("name") or item.get("symbol"),
                "symbol": item.get("symbol"),
                "exchange": item.get("exchange"),
                "strategy_name": item.get("strategy_name"),
            }
            for item in positions
        ],
        "metrics": {"total_return": 0.0, "max_drawdown": 0.0, "sharpe": 0.0},
        "positions": [],
        "candidates": [],
        "orders": [],
        "equity": [],
        "runs": [],
        "universe": None,
        "fill_count": 0,
        "total_fees": 0.0,
    }


def update_paper_strategies_payload(token: str, payload: dict[str, object]) -> dict[str, object]:
    account = account_from_token(token)
    if account.role != "admin":
        raise PermissionError("只有管理员可以修改纸面交易策略。")
    raise ValueError("自动纸面交易由系统自主选择策略；策略组合请在策略中心研究，不会修改自动账户。")


def add_journal_payload(token: str, payload: dict[str, object], *, store: PortfolioStore | None = None) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    entry = current_store.add_journal_entry(
        account.id,
        str(payload.get("symbol") or "").upper(),
        str(payload.get("title") or "浜ゆ槗澶嶇洏"),
        str(payload.get("content") or ""),
    )
    return {"ok": True, "entry": asdict(entry), **journal_payload(token, store=current_store)}


def admin_accounts_payload(token: str, *, store: PortfolioStore | None = None) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    if account.role != "admin":
        raise PermissionError("只有管理员可以查看账号。")
    return {"account": account_payload(account), "items": [account_payload(item) for item in current_store.list_accounts()]}


def create_account_payload(token: str, payload: dict[str, object], *, store: PortfolioStore | None = None) -> dict[str, object]:
    current_store = store or globals()["store"]()
    account = account_from_token(token, store=current_store)
    created = current_store.create_account(
        account.id,
        str(payload.get("username") or "").strip(),
        str(payload.get("password") or "").strip(),
        str(payload.get("role") or "user"),
    )
    return {"ok": True, "created": account_payload(created), **admin_accounts_payload(token, store=current_store)}


def _strategy_by_name(name: str):
    if name in {key for key, _, _ in ADVANCED_STRATEGY_SPECS} or name in ADVANCED_STRATEGY_DISPLAY_NAMES.values():
        return build_advanced_strategy(name)
    if name == "A股趋势动量策略":
        return AShareTrendMomentumStrategy()
    if name == "双均线趋势策略":
        return MovingAverageStrategy()
    if name == "突破策略":
        return BreakoutStrategy()
    if name == "RSI 反转策略":
        return RSIStrategy()
    if name == "放量趋势策略":
        return VolumeTrendStrategy()
    return MovingAverageStrategy()


def _json_response(handler: BaseHTTPRequestHandler, payload: object, status: int = 200, max_age: int = 0) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", f"public, max-age={max_age}" if max_age > 0 else "no-store")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, object]:
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    return json.loads(raw.decode("utf-8"))


class LiveApiHandler(BaseHTTPRequestHandler):
    server_version = "AQuantLiveApi/1.0"

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Cache-Control", "public, max-age=600")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        market = _normalize_market((query.get("market") or ["cn"])[0])
        if path.startswith("/api/cn-strategy-lab/"):
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                actor = account_from_token(token)
            except Exception:
                _json_response(self, {"ok": False, "message": "请先登录"}, status=401)
                return
            try:
                from aquant.cn_strategy_lab import request as lab_request
                if "GET" == "POST" and actor.role != "admin":
                    _json_response(self, {"ok": False, "message": "系统研究任务需要管理员权限"}, status=403)
                    return
                _json_response(self, lab_request("GET",path,None,query))
            except ValueError as exc:
                _json_response(self,{"ok":False,"message":str(exc)},status=400)
            except Exception:
                _json_response(self,{"ok":False,"message":"研究服务暂不可用；不会创建交易订单"},status=503)
            return
        if path.startswith("/api/cn-managers/"):
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                actor = account_from_token(token)
            except Exception:
                _json_response(self, {"ok": False, "message": "请先登录"}, status=401)
                return
            try:
                from aquant.cn_manager_runtime import request as manager_request
                if "GET" == "POST" and actor.role != "admin":
                    _json_response(self, {"ok": False, "message": "系统研究任务需要管理员权限"}, status=403)
                    return
                _json_response(self, manager_request("GET",path,None,query))
            except ValueError as exc:
                _json_response(self,{"ok":False,"message":str(exc)},status=400)
            except Exception:
                _json_response(self,{"ok":False,"message":"研究服务暂不可用；不会创建交易订单"},status=503)
            return
        if path.startswith("/api/us-strategy/"):
            try:
                token=self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
                account=account_from_token(token)
                if not account.is_active:raise PermissionError()
            except Exception:
                _json_response(self,{"ok":False,"message":"请登录后使用美股策略中心"},status=401)
                return
            try:
                if path=="/api/us-strategy/catalog":result=us_center_catalog()
                elif path=="/api/us-strategy/analysis":result=US_STRATEGY_SERVICE.analysis((query.get("symbol") or ["NVDA"])[0])
                elif path=="/api/us-strategy/compare":result=US_STRATEGY_SERVICE.compare((query.get("symbols") or [""])[0],(query.get("strategies") or [""])[0])
                else:
                    _json_response(self,{"ok":False,"message":"美股研究接口不存在"},status=404)
                    return
                _json_response(self,result)
            except ValueError:
                _json_response(self,{"ok":False,"message":"仅支持美股代码、美股策略ID及最多6只股票的比较"},status=400)
            except Exception:
                _json_response(self,{"ok":False,"message":"美股研究数据暂不可用；没有生成替代信号"},status=503)
            return
        if path == "/api/us-paper/auth":
            try:
                token=self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                account=account_from_token(token)
                if not account.is_active:raise PermissionError("inactive")
                _json_response(self,{"ok":True})
            except Exception:
                _json_response(self,{"ok":False,"message":"请登录后使用"},status=401)
            return
        if path == "/api/health":
            _json_response(self, {"ok": True, "service": "aquant_api", "updated_at": int(time.time())})
            return
        if path == "/api/market-overview":
            items = market_overview_items(market=market)
            cache = _US_CACHE if market == "us" else _CACHE
            _json_response(self, {"items": items, "updated_at": int(time.time()), "data_source": cache.get("source", "Unknown"), "is_real": cache.get("source") != "Fallback sample"}, max_age=10)
            return
        if path == "/api/hot-stocks":
            items = hot_stocks_items(market=market)
            cache = _US_HOT_CACHE if market == "us" else _HOT_CACHE
            _json_response(self, {"items": items, "updated_at": int(time.time()), "data_source": cache.get("source", "Unknown"), "is_real": cache.get("source") != "Fallback sample"}, max_age=25)
            return
        if path == "/api/portfolio-summary":
            _json_response(self, portfolio_summary_payload())
            return
        if path == "/api/holdings":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, holdings_payload(token))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/journal":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, journal_payload(token))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/watchlist":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, watchlist_payload(token))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/admin/accounts":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, admin_accounts_payload(token))
            except PermissionError as exc:
                # Authentication failures are 401; a valid non-admin account is
                # authenticated but forbidden from this admin-only resource.
                status = 403 if "管理员" in str(exc) else 401
                _json_response(self, {"ok": False, "message": str(exc)}, status=status)
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/strategies":
            _json_response(self, {"items": strategy_catalog_payload()}, max_age=600)
            return
        if path == "/api/us-quant/spec":
            _json_response(
                self,
                {
                    "status": "ok",
                    "mode": "paper_only",
                    "strategies": us_strategy_catalog(),
                    "testSpec": US_QUANT_TEST_SPEC,
                    "runtime": nautilus_runtime_status(),
                },
                max_age=600,
            )
            return
        if path == "/api/us-quant/board":
            try:
                max_price = float((query.get("max_price") or query.get("maxPrice") or ["100"])[0])
            except (TypeError, ValueError):
                max_price = 100.0
            _json_response(self, us_quant_board_payload(max_price), max_age=20)
            return
        if path == "/api/research/signals":
            symbol = (query.get("symbol") or [""])[0]
            limit = int((query.get("limit") or ["50"])[0])
            _json_response(self, research_signals_payload(symbol, limit), max_age=10)
            return
        if path == "/api/research/model-status":
            _json_response(self, research_model_status_payload(), max_age=30)
            return
        if path == "/api/paper-trading/status":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                account_from_token(token)
                _json_response(self, paper_trading_status_payload())
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/paper-trading/strategy-summary":
            _json_response(self, paper_strategy_summary_payload(), max_age=30)
            return
        if path == "/api/symbol-search":
            keyword = (query.get("q") or [""])[0]
            _json_response(self, {"items": symbol_search_payload(keyword, market=market)}, max_age=300)
            return
        if path == "/api/alerts":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, alerts_payload(token), max_age=10)
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/equity-curve":
            try:
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, equity_curve_payload(token), max_age=30)
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=401)
            return
        if path == "/api/bars":
            try:
                symbol = (query.get("symbol") or ["AAPL" if market == "us" else "000001.SZ"])[0]
                end = (query.get("end") or [date.today().isoformat()])[0]
                start = (query.get("start") or [(date.today() - timedelta(days=180)).isoformat()])[0]
                provider_name = _market_provider_name(market)
                _json_response(self, bars_payload(symbol, start, end, provider_name, market=market), max_age=3300)
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        if path == "/api/intraday-bars":
            symbol = (query.get("symbol") or ["AAPL" if market == "us" else "000001.SZ"])[0]
            frequency = (query.get("frequency") or ["5m"])[0]
            _json_response(self, intraday_bars_payload(symbol, frequency, market=market), max_age=30)
            return
        if path == "/api/fundamentals":
            symbol = (query.get("symbol") or ["600519.SH"])[0]
            _json_response(self, fundamentals_payload(symbol, market=market), max_age=600)
            return
        if path == "/api/sector-analysis":
            keyword = (query.get("query") or [""])[0]
            _json_response(self, sector_payload(keyword, market=market), max_age=600)
            return
        if path == "/api/market-flows":
            kind = (query.get("kind") or ["longhu"])[0]
            _json_response(self, flows_payload(kind, market=market), max_age=120)
            return
        if path == "/api/strategy-analysis":
            try:
                symbol = (query.get("symbol") or ["AAPL" if market == "us" else "000001.SZ"])[0]
                strategy_name = (query.get("strategy") or ["双均线趋势策略"])[0]
                provider_name = _market_provider_name(market)
                _json_response(self, strategy_analysis_payload(symbol, strategy_name, provider_name=provider_name, market=market))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        if path == "/api/strategy-combination":
            try:
                symbols = (query.get("symbols") or [""])[0]
                strategies = (query.get("strategies") or [""])[0]
                provider_name = _market_provider_name(market)
                _json_response(
                    self,
                    strategy_combination_payload(symbols, strategies, provider_name=provider_name, market=market),
                )
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        if path == "/api/consensus":
            try:
                symbol = (query.get("symbol") or ["AAPL"])[0]
                days = int((query.get("days") or ["180"])[0])
                _json_response(self, consensus_payload(symbol, market=market, days=days), max_age=300)
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        if path == "/api/backtest":
            try:
                symbol = (query.get("symbol") or ["AAPL" if market == "us" else "000001.SZ"])[0]
                strategy_name = (query.get("strategy") or ["双均线趋势策略"])[0]
                provider_name = _market_provider_name(market)
                days = int((query.get("days") or ["360"])[0])
                _json_response(self, backtest_payload(symbol, strategy_name, provider_name=provider_name, days=days, market=market))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        if path == "/api/optimizer":
            try:
                symbol = (query.get("symbol") or ["AAPL" if market == "us" else "000001.SZ"])[0]
                provider_name = _market_provider_name(market)
                days = int((query.get("days") or ["540"])[0])
                _json_response(self, optimizer_payload(symbol, provider_name=provider_name, days=days, market=market))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        if path == "/api/screener":
            try:
                symbols = (query.get("symbols") or [""])[0]
                provider_name = _market_provider_name(market)
                _json_response(self, screener_payload(symbols, provider_name=provider_name, market=market))
            except Exception as exc:
                _json_response(self, {"ok": False, "message": str(exc)}, status=500)
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = _read_json_body(self)
            if path.startswith("/api/cn-strategy-lab/"):
                try:
                    token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                    actor = account_from_token(token)
                except Exception:
                    _json_response(self, {"ok": False, "message": "请先登录"}, status=401)
                    return
                try:
                    from aquant.cn_strategy_lab import request as lab_request
                    if "POST" == "POST" and actor.role != "admin":
                        _json_response(self, {"ok": False, "message": "系统研究任务需要管理员权限"}, status=403)
                        return
                    _json_response(self, lab_request("POST",path,body,{}))
                except ValueError as exc:
                    _json_response(self,{"ok":False,"message":str(exc)},status=400)
                except Exception:
                    _json_response(self,{"ok":False,"message":"研究服务暂不可用；不会创建交易订单"},status=503)
                return
            if path.startswith("/api/cn-managers/"):
                try:
                    token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                    actor = account_from_token(token)
                except Exception:
                    _json_response(self, {"ok": False, "message": "请先登录"}, status=401)
                    return
                try:
                    from aquant.cn_manager_runtime import request as manager_request
                    if "POST" == "POST" and actor.role != "admin":
                        _json_response(self, {"ok": False, "message": "系统研究任务需要管理员权限"}, status=403)
                        return
                    _json_response(self, manager_request("POST",path,body,{}))
                except ValueError as exc:
                    _json_response(self,{"ok":False,"message":str(exc)},status=400)
                except Exception:
                    _json_response(self,{"ok":False,"message":"研究服务暂不可用；不会创建交易订单"},status=503)
                return
            if path == "/api/login":
                _json_response(self, authenticate_payload(str(body.get("username") or ""), str(body.get("password") or "")))
                return
            if path == "/api/holdings":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, upsert_holding_payload(token, body))
                return
            if path == "/api/alerts":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, add_alert_payload(token, body))
                return
            if path == "/api/alerts/pause":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, pause_alert_payload(token, int(body.get("id") or 0)))
                return
            if path == "/api/journal":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, add_journal_payload(token, body))
                return
            if path == "/api/watchlist":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, add_watchlist_payload(token, body))
                return
            if path == "/api/admin/accounts":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, create_account_payload(token, body))
                return
            if path == "/api/paper-trading/strategies":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                _json_response(self, update_paper_strategies_payload(token, body))
                return
        except Exception as exc:
            _json_response(self, {"ok": False, "message": str(exc)}, status=400)
            return
        self.send_error(404)

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        query = parse_qs(urlparse(self.path).query)
        try:
            if path == "/api/holdings":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                symbol = (query.get("symbol") or [""])[0]
                _json_response(self, delete_holding_payload(token, symbol))
                return
            if path == "/api/watchlist":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                symbol = (query.get("symbol") or [""])[0]
                _json_response(self, delete_watchlist_payload(token, symbol))
                return
            if path == "/api/alerts":
                token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
                account = account_from_token(token)
                alert_id = int((query.get("id") or ["0"])[0])
                store().delete_alert(account.id, alert_id)
                _json_response(self, alerts_payload(token))
                return
        except Exception as exc:
            _json_response(self, {"ok": False, "message": str(exc)}, status=400)
            return
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    port = int(os.getenv("AQUANT_LIVE_API_PORT", "8502"))
    server = ThreadingHTTPServer(("0.0.0.0", port), LiveApiHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()

