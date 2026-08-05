from __future__ import annotations

from dataclasses import dataclass
import os
import time
from typing import Protocol

import pandas as pd

from aquant.config import DataProviderName


class MarketDataProvider(Protocol):
    name: str

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        ...


@dataclass
class FallbackMarketDataProvider:
    sources: list[MarketDataProvider]
    name: str = "fallback"

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        errors: list[str] = []
        for source in self.sources:
            try:
                bars = source.daily_bars(symbol, start, end)
            except Exception as exc:
                errors.append(f"{source.name}: {exc}")
                continue
            if not bars.empty:
                return bars
            errors.append(f"{source.name}: empty result")
        raise RuntimeError("All market data providers failed: " + " | ".join(errors))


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


def strip_exchange_suffix(symbol: str) -> str:
    return symbol.split(".", maxsplit=1)[0]


def compact_date(value: str) -> str:
    return pd.Timestamp(value).strftime("%Y%m%d")


def timestamp_ms(value: str) -> int:
    return int(pd.Timestamp(value).timestamp() * 1000)


def infer_exchange_suffix(symbol: str) -> str:
    if "." in symbol:
        return "." + symbol.rsplit(".", maxsplit=1)[1].upper()
    if symbol.startswith(("5", "6", "9")):
        return ".SH"
    return ".SZ"


def akshare_daily_symbol(symbol: str) -> str:
    code = strip_exchange_suffix(symbol).zfill(6)
    prefix = "sh" if infer_exchange_suffix(symbol) == ".SH" else "sz"
    return f"{prefix}{code}"


def normalize_akshare_daily_bars(raw: pd.DataFrame, requested_symbol: str) -> pd.DataFrame:
    column_map = {
        "股票代码": "code",
        "日期": "date",
        "开盘": "open_price",
        "最高": "high_price",
        "最低": "low_price",
        "收盘": "close_price",
        "成交量": "volume",
        "成交额": "amount",
        "date": "date",
        "open": "open_price",
        "high": "high_price",
        "low": "low_price",
        "close": "close_price",
        "volume": "volume",
        "amount": "amount",
    }
    suffix = infer_exchange_suffix(requested_symbol)
    normalized = raw.rename(columns=column_map).copy()
    if "code" not in normalized.columns:
        normalized["code"] = strip_exchange_suffix(requested_symbol)
    return normalize_daily_bars(normalized, suffix=suffix)


@dataclass
class AkshareProvider:
    client: object | None = None
    name: str = "akshare"
    adjust: str = "qfq"

    def _client(self) -> object:
        if self.client is not None:
            return self.client
        try:
            import akshare as ak  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "akshare is not installed. Install the data extras with `pip install .[data]`."
            ) from exc
        return ak

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        client = self._client()
        try:
            raw = client.stock_zh_a_hist(
                symbol=strip_exchange_suffix(symbol),
                period="daily",
                start_date=compact_date(start),
                end_date=compact_date(end),
                adjust=self.adjust,
            )
        except Exception:
            raw = client.stock_zh_a_daily(
                symbol=akshare_daily_symbol(symbol),
                start_date=compact_date(start),
                end_date=compact_date(end),
                adjust=self.adjust,
            )
        return normalize_akshare_daily_bars(raw, requested_symbol=symbol)


def normalize_tushare_daily_bars(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.rename(
        columns={
            "ts_code": "symbol",
            "trade_date": "trade_date",
            "open": "open",
            "high": "high",
            "low": "low",
            "close": "close",
            "vol": "volume",
            "amount": "amount",
        }
    ).copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df["volume"] = df["volume"] * 1000
    df["amount"] = df["amount"] * 1000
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
class TushareProvider:
    client: object | None = None
    token: str | None = None
    name: str = "tushare"

    def _client(self) -> object:
        if self.client is not None:
            return self.client
        if not self.token:
            raise RuntimeError("Tushare token is required. Set it in the UI or AppConfig.tushare_token.")
        try:
            import tushare as ts  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "tushare is not installed. Install the data extras with `pip install .[data]`."
            ) from exc
        ts.set_token(self.token)
        return ts.pro_api()

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        raw = self._client().daily(
            ts_code=symbol,
            start_date=compact_date(start),
            end_date=compact_date(end),
        )
        return normalize_tushare_daily_bars(raw)


@dataclass
class YahooUsStockProvider:
    session: object | None = None
    name: str = "us_stock"
    timeout: int = 20

    def _session(self) -> object:
        if self.session is not None:
            return self.session
        try:
            import requests
        except ImportError as exc:
            raise RuntimeError("requests is required for us_stock data.") from exc
        self.session = requests.Session()
        return self.session

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        ticker = symbol.strip().upper()
        period1 = int(pd.Timestamp(start).timestamp())
        period2 = int((pd.Timestamp(end) + pd.Timedelta(days=1)).timestamp())
        try:
            response = self._session().get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
                params={
                    "period1": period1,
                    "period2": period2,
                    "interval": "1d",
                    "events": "history",
                    "includeAdjustedClose": "true",
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return self._fallback_daily_bars(ticker, start, end)
        result = ((payload.get("chart") or {}).get("result") or [None])[0]
        if not result:
            return self._empty_bars()
        timestamps = result.get("timestamp") or []
        quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
        rows = []
        for index, timestamp in enumerate(timestamps):
            close = _list_value(quote.get("close"), index)
            if close is None:
                continue
            volume = float(_list_value(quote.get("volume"), index) or 0)
            rows.append(
                {
                    "symbol": ticker,
                    "trade_date": pd.to_datetime(timestamp, unit="s").date(),
                    "open": float(_list_value(quote.get("open"), index) or close),
                    "high": float(_list_value(quote.get("high"), index) or close),
                    "low": float(_list_value(quote.get("low"), index) or close),
                    "close": float(close),
                    "volume": volume,
                    "amount": float(close) * volume,
                    "adj_factor": None,
                    "is_suspended": False,
                    "limit_up": None,
                    "limit_down": None,
                }
            )
        return pd.DataFrame(rows).sort_values("trade_date").reset_index(drop=True)

    def quote(self, symbol: str) -> dict[str, float | str] | None:
        ticker = symbol.strip().upper()
        response = self._session().get(
            "https://query1.finance.yahoo.com/v7/finance/spark",
            params={"symbols": ticker, "range": "1d", "interval": "1m"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        result = ((payload.get("spark") or {}).get("result") or [None])[0]
        response_rows = (result or {}).get("response") or []
        meta = (response_rows[0] or {}).get("meta") if response_rows else {}
        if not isinstance(meta, dict):
            return None
        latest = _first_float(meta, ["regularMarketPrice"])
        previous = _first_float(meta, ["previousClose", "chartPreviousClose"])
        if latest is None:
            return None
        change = (latest - previous) if previous else 0.0
        change_pct = (change / previous) if previous else 0.0
        return {
            "latestClose": round(latest, 4),
            "previousClose": round(previous or 0.0, 4),
            "change": round(change, 4),
            "changePct": round(change_pct, 6),
            "high": round(_first_float(meta, ["regularMarketDayHigh"]) or latest, 4),
            "low": round(_first_float(meta, ["regularMarketDayLow"]) or latest, 4),
            "volume": float(_first_float(meta, ["regularMarketVolume"]) or 0.0),
            "amount": round(latest * float(_first_float(meta, ["regularMarketVolume"]) or 0.0), 2),
            "name": str(meta.get("longName") or meta.get("shortName") or ticker),
            "currency": str(meta.get("currency") or "USD"),
        }

    def _stooq_daily_bars(self, ticker: str, start: str, end: str) -> pd.DataFrame:
        response = self._session().get(
            "https://stooq.com/q/d/l/",
            params={"s": f"{ticker.lower()}.us", "d1": compact_date(start), "d2": compact_date(end), "i": "d"},
            timeout=self.timeout,
        )
        response.raise_for_status()
        from io import StringIO

        raw = pd.read_csv(StringIO(response.text))
        if raw.empty or "Date" not in raw.columns:
            return self._empty_bars()
        df = raw.rename(
            columns={
                "Date": "trade_date",
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Volume": "volume",
            }
        ).copy()
        df["symbol"] = ticker
        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        df["amount"] = pd.to_numeric(df["close"], errors="coerce") * pd.to_numeric(df["volume"], errors="coerce").fillna(0)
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
        ].sort_values("trade_date").reset_index(drop=True)

    def _fallback_daily_bars(self, ticker: str, start: str, end: str) -> pd.DataFrame:
        try:
            bars = self._stooq_daily_bars(ticker, start, end)
            if not bars.empty:
                return bars
        except Exception:
            pass
        return self._akshare_daily_bars(ticker, start, end)

    def _akshare_daily_bars(self, ticker: str, start: str, end: str) -> pd.DataFrame:
        try:
            import akshare as ak  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("All US stock data providers failed and akshare is not installed.") from exc
        raw = ak.stock_us_daily(symbol=ticker, adjust="")
        if raw.empty:
            return self._empty_bars()
        column_map = {
            "date": "trade_date",
            "日期": "trade_date",
            "open": "open",
            "开盘": "open",
            "high": "high",
            "最高": "high",
            "low": "low",
            "最低": "low",
            "close": "close",
            "收盘": "close",
            "volume": "volume",
            "成交量": "volume",
        }
        df = raw.rename(columns=column_map).copy()
        if "trade_date" not in df.columns:
            return self._empty_bars()
        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        start_date = pd.Timestamp(start).date()
        end_date = pd.Timestamp(end).date()
        df = df[(df["trade_date"] >= start_date) & (df["trade_date"] <= end_date)].copy()
        if df.empty:
            return self._empty_bars()
        df["symbol"] = ticker
        df["volume"] = pd.to_numeric(df.get("volume", 0), errors="coerce").fillna(0)
        for col in ["open", "high", "low", "close"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["amount"] = df["close"] * df["volume"]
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
        ].dropna(subset=["close"]).sort_values("trade_date").reset_index(drop=True)

    @staticmethod
    def _empty_bars() -> pd.DataFrame:
        return pd.DataFrame(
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
            ]
        )


@dataclass
class GlobalStockDataProvider:
    session: object | None = None
    yahoo_provider: MarketDataProvider | None = None
    name: str = "global_stock"
    timeout: int = 20

    def _session(self) -> object:
        if self.session is not None:
            return self.session
        try:
            import requests
        except ImportError as exc:
            raise RuntimeError("requests is required for global_stock data.") from exc
        self.session = requests.Session()
        return self.session

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        ticker = symbol.strip().upper().replace(" ", "")
        try:
            bars = self._sina_daily_bars(ticker, start, end)
            if not bars.empty:
                return bars
        except Exception:
            pass
        fallback = self.yahoo_provider or YahooUsStockProvider(session=self.session, timeout=self.timeout)
        return fallback.daily_bars(ticker, start, end)

    def quote(self, symbol: str) -> dict[str, float | str] | None:
        fallback = self.yahoo_provider or YahooUsStockProvider(session=self.session, timeout=self.timeout)
        quote = getattr(fallback, "quote", None)
        ticker = symbol.strip().upper().replace(" ", "")
        if callable(quote):
            try:
                return quote(ticker)
            except Exception:
                pass
        return self._eastmoney_quote(ticker)

    def _eastmoney_quote(self, ticker: str) -> dict[str, float | str] | None:
        matches = self.search(ticker, limit=8)
        secid = next((item.get("secid") for item in matches if item.get("symbol") == ticker), None)
        if not secid:
            secid = f"105.{ticker}"
        response = self._session().get(
            "https://push2.eastmoney.com/api/qt/stock/get",
            params={"secid": secid, "fields": "f43,f44,f45,f47,f48,f58,f59,f60,f169,f170"},
            timeout=self.timeout,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
        )
        response.raise_for_status()
        data = (response.json().get("data") or {})
        scale = 10 ** int(_safe_vendor_float(data.get("f59")) or 3)
        latest = _safe_vendor_float(data.get("f43")) / scale
        previous = _safe_vendor_float(data.get("f60")) / scale
        if latest <= 0:
            return None
        change = _safe_vendor_float(data.get("f169")) / scale
        change_pct = _safe_vendor_float(data.get("f170")) / 10000
        if change == 0 and previous:
            change = latest - previous
        if change_pct == 0 and previous:
            change_pct = change / previous
        return {
            "latestClose": round(latest, 4),
            "previousClose": round(previous, 4),
            "change": round(change, 4),
            "changePct": round(change_pct, 6),
            "high": round(_safe_vendor_float(data.get("f44")) / scale, 4),
            "low": round(_safe_vendor_float(data.get("f45")) / scale, 4),
            "volume": float(_safe_vendor_float(data.get("f47"))),
            "amount": float(_safe_vendor_float(data.get("f48"))),
            "name": str(data.get("f58") or ticker),
            "currency": "USD",
        }

    def _sina_daily_bars(self, ticker: str, start: str, end: str) -> pd.DataFrame:
        response = self._session().get(
            f"https://finance.sina.com.cn/staticdata/us/{ticker}",
            params=None,
            timeout=self.timeout,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        if not isinstance(rows, list) or not rows:
            return YahooUsStockProvider._empty_bars()
        start_date = pd.Timestamp(start).date()
        end_date = pd.Timestamp(end).date()
        normalized_rows = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            raw_date = item.get("d") or item.get("date") or item.get("day") or item.get("trade_date")
            if not raw_date:
                continue
            trade_date = pd.Timestamp(raw_date).date()
            if trade_date < start_date or trade_date > end_date:
                continue
            close = _first_float(item, ["c", "close", "close_price"])
            if close is None:
                continue
            volume = _first_float(item, ["v", "volume"]) or 0.0
            normalized_rows.append(
                {
                    "symbol": ticker,
                    "trade_date": trade_date,
                    "open": _first_float(item, ["o", "open", "open_price"]) or close,
                    "high": _first_float(item, ["h", "high", "high_price"]) or close,
                    "low": _first_float(item, ["l", "low", "low_price"]) or close,
                    "close": close,
                    "volume": volume,
                    "amount": close * volume,
                    "adj_factor": None,
                    "is_suspended": False,
                    "limit_up": None,
                    "limit_down": None,
                }
            )
        if not normalized_rows:
            return YahooUsStockProvider._empty_bars()
        return pd.DataFrame(normalized_rows).sort_values("trade_date").reset_index(drop=True)

    def search(self, keyword: str, limit: int = 10) -> list[dict[str, str]]:
        query = keyword.strip()
        if not query:
            return []
        response = self._session().get(
            "https://searchapi.eastmoney.com/api/suggest/get",
            params={"input": query, "type": 14, "token": "D43BF722C8E33E88A16EBF643B49C8BA", "count": limit},
            timeout=self.timeout,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        payload = response.json()
        table = payload.get("QuotationCodeTable") or {}
        rows = table.get("Data") or payload.get("data") or []
        results: list[dict[str, str]] = []
        for row in rows:
            symbol = str(row.get("Code") or row.get("code") or row.get("SECURITY_CODE") or "").strip().upper()
            if not symbol:
                continue
            market_name = str(row.get("SecurityTypeName") or row.get("securityTypeName") or "美股")
            if "美" not in market_name and "ETF" not in market_name.upper() and "." in symbol:
                continue
            mkt_num = str(row.get("MktNum") or row.get("mktNum") or "105")
            results.append(
                {
                    "symbol": symbol,
                    "name": str(row.get("Name") or row.get("name") or symbol),
                    "market": "美股",
                    "secid": f"{mkt_num}.{symbol}",
                }
            )
            if len(results) >= limit:
                break
        return results

    def market_stock_list(self, market: str = "us", sort_field: str = "f3", limit: int = 20) -> list[dict[str, float | str]]:
        fs = "m:105,m:106,m:107" if market.startswith("us") else "m:116"
        response = self._session().get(
            "https://push2.eastmoney.com/api/qt/clist/get",
            params={
                "pn": 1,
                "pz": limit,
                "po": 1,
                "np": 1,
                "fltt": 2,
                "invt": 2,
                "fid": sort_field,
                "fs": fs,
                "fields": "f12,f14,f2,f3,f5,f6",
            },
            timeout=self.timeout,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        payload = response.json()
        diff = ((payload.get("data") or {}).get("diff")) or []
        if isinstance(diff, dict):
            rows = list(diff.values())
        else:
            rows = diff
        items: list[dict[str, float | str]] = []
        for row in rows:
            symbol = str(row.get("f12") or "").strip().upper()
            if not symbol:
                continue
            items.append(
                {
                    "symbol": symbol,
                    "name": str(row.get("f14") or symbol),
                    "price": _safe_vendor_float(row.get("f2")),
                    "pct": _safe_vendor_float(row.get("f3")) / 100,
                    "volume": _safe_vendor_float(row.get("f5")),
                    "amount": _safe_vendor_float(row.get("f6")),
                }
            )
        return items


def _list_value(values: list | None, index: int) -> object | None:
    if not values or index >= len(values):
        return None
    return values[index]


def _safe_vendor_float(value: object) -> float:
    try:
        if value in {None, "-", ""}:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _first_float(row: dict, keys: list[str]) -> float | None:
    for key in keys:
        if key in row:
            try:
                return float(row[key])
            except (TypeError, ValueError):
                continue
    return None


def normalize_ths_financial_api_daily_bars(raw: list[dict], requested_symbol: str) -> pd.DataFrame:
    if not raw:
        return pd.DataFrame(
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
            ]
        )

    df = pd.DataFrame(raw).rename(
        columns={
            "thscode": "symbol",
            "date": "trade_date",
            "open_price": "open",
            "high_price": "high",
            "low_price": "low",
            "close_price": "close",
            "turnover": "amount",
        }
    )
    if "symbol" not in df.columns:
        df["symbol"] = requested_symbol
    if "trade_date" not in df.columns and "date_ms" in df.columns:
        df["trade_date"] = pd.to_datetime(df["date_ms"], unit="ms").dt.date
    else:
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
    ].sort_values("trade_date")


def normalize_ths_index_snapshot(raw: list[dict], index_codes: dict[str, str]) -> pd.DataFrame:
    rows = []
    name_by_code = {code: name for name, code in index_codes.items()}
    for item in raw:
        code = str(item.get("thscode", ""))
        name = name_by_code.get(code)
        if not name:
            continue
        rows.append(
            {
                "名称": name,
                "最新价": float(item.get("last_price") or 0),
                "涨跌幅": float(item.get("price_change_ratio_pct") or 0),
                "成交额": float(item.get("turnover") or item.get("amount") or 0) / 100_000_000,
            }
        )
    order = {name: index for index, name in enumerate(index_codes)}
    return pd.DataFrame(rows).sort_values("名称", key=lambda series: series.map(order)).reset_index(drop=True)


@dataclass
class ThsFinancialApiProvider:
    token: str | None = None
    session: object | None = None
    name: str = "ths_api"
    base_url: str = "https://fuyao.aicubes.cn"
    timeout: int = 30
    adjust: str = "forward"

    def _token(self) -> str:
        token = self.token or os.getenv("FUYAO_TOKEN") or os.getenv("FUYAO_API_KEY") or os.getenv("API_KEY")
        if not token:
            raise RuntimeError("FUYAO_TOKEN, FUYAO_API_KEY, or API_KEY is required for ths_api.")
        return token

    def _session(self) -> object:
        if self.session is not None:
            return self.session
        try:
            import requests
        except ImportError as exc:
            raise RuntimeError("requests is required for ths_api. Install project data dependencies.") from exc
        self.session = requests.Session()
        return self.session

    def _get(self, path: str, params: dict) -> dict:
        url = f"{self.base_url}{path}"
        clean_params = {key: value for key, value in params.items() if value is not None}
        headers = {"X-api-key": self._token()}
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                response = self._session().get(url, params=clean_params, headers=headers, timeout=self.timeout)
                response.raise_for_status()
                payload = response.json()
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise
            code = payload.get("code", -1)
            if code == 0:
                return payload.get("data") or {}
            if code in {4001, 5001, 5002, 5003} and attempt < 2:
                time.sleep(0.5 * (2**attempt))
                continue
            raise RuntimeError(
                f"Fuyao API error code={code} message={payload.get('message', '')} request_id={payload.get('request_id')}"
            )
        if last_exc:
            raise last_exc
        raise RuntimeError("Fuyao API request failed")

    def daily_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        data = self._get(
            "/api/a-share/prices/historical",
            {
                "thscode": symbol,
                "interval": "1d",
                "start": timestamp_ms(start),
                "end": timestamp_ms(end),
                "adjust": self.adjust,
            },
        )
        return normalize_ths_financial_api_daily_bars(data.get("item", []), requested_symbol=symbol)

    def index_snapshot(self, index_codes: dict[str, str]) -> pd.DataFrame:
        data = self._get(
            "/api/a-share/prices/snapshot",
            {"thscodes": ",".join(index_codes.values())},
        )
        return normalize_ths_index_snapshot(data.get("item", []), index_codes)

    def tickers_list(self, limit: int = 10000, offset: int = 0) -> list[dict]:
        data = self._get(
            "/api/meta/tickers/list",
            {"exchange": "SH,SZ,BJ", "asset_type": "a-share", "limit": limit, "offset": offset},
        )
        return data.get("item", [])

    def all_tickers(self, page_size: int = 1000, max_pages: int = 20) -> list[dict]:
        rows: list[dict] = []
        for page in range(max_pages):
            chunk = self.tickers_list(limit=page_size, offset=page * page_size)
            if not chunk:
                break
            rows.extend(chunk)
            if len(chunk) < page_size:
                break
        return rows

    def tickers_search(self, query: str, limit: int = 20) -> list[dict]:
        data = self._get(
            "/api/meta/tickers/search",
            {"q": query, "asset_type": "a-share", "limit": limit},
        )
        return data.get("item", [])

    def market_snapshot_page(self, limit: int = 100, offset: int = 0) -> list[dict]:
        data = self._get(
            "/api/a-share/prices/snapshot",
            {"limit": limit, "offset": offset},
        )
        return data.get("item", [])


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


def create_market_data_provider(
    name: DataProviderName | str,
    tushare_token: str | None = None,
    fuyao_token: str | None = None,
) -> MarketDataProvider:
    provider_name = DataProviderName(name)
    if provider_name == DataProviderName.FIXTURE:
        return FixtureProvider()
    if provider_name == DataProviderName.THS_API:
        return ThsFinancialApiProvider(token=fuyao_token)
    if provider_name == DataProviderName.AKSHARE:
        return AkshareProvider()
    if provider_name == DataProviderName.TUSHARE:
        return TushareProvider(token=tushare_token)
    if provider_name == DataProviderName.GLOBAL_STOCK:
        return GlobalStockDataProvider()
    if provider_name == DataProviderName.US_STOCK:
        return YahooUsStockProvider()
    raise ValueError(f"Unsupported data provider: {name}")


def create_resilient_market_data_provider(
    name: DataProviderName | str,
    tushare_token: str | None = None,
    fuyao_token: str | None = None,
    include_fixture: bool = False,
) -> MarketDataProvider:
    provider_name = DataProviderName(name)
    primary = create_market_data_provider(provider_name, tushare_token=tushare_token, fuyao_token=fuyao_token)
    sources: list[MarketDataProvider] = [primary]
    if provider_name != DataProviderName.THS_API and fuyao_token:
        sources.append(ThsFinancialApiProvider(token=fuyao_token))
    if provider_name != DataProviderName.TUSHARE and tushare_token:
        sources.append(TushareProvider(token=tushare_token))
    if provider_name != DataProviderName.AKSHARE:
        sources.append(AkshareProvider())
    if provider_name in {DataProviderName.US_STOCK, DataProviderName.GLOBAL_STOCK}:
        sources = [primary]
    if include_fixture and provider_name != DataProviderName.FIXTURE:
        sources.append(FixtureProvider())
    if len(sources) == 1:
        return primary
    return FallbackMarketDataProvider(sources)
