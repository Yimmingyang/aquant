from __future__ import annotations

import os
import sys
import json
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from plotly.subplots import make_subplots

from aquant.analytics.portfolio import build_alerts, holding_strategy_advice, portfolio_summary
from aquant.analytics.stock import stock_quote_summary
from aquant.config import DataProviderName
from aquant.data.cache import BarCache, cached_bars_cover_range
from aquant.data.providers import FixtureProvider, ThsFinancialApiProvider, create_resilient_market_data_provider
from aquant.portfolio.store import Account, PortfolioStore
from aquant.selection import backtest_top_selection, rank_stock_candidates
from aquant.strategy import BreakoutStrategy, DailyScanner, MovingAverageStrategy, RSIStrategy, VolumeTrendStrategy
from aquant.strategy.optimizer import optimize_moving_average


st.set_page_config(page_title="AQuant 量化辅助系统", layout="wide", initial_sidebar_state="collapsed")


THEMES = {
    "黑色模式": {
        "bg": "#0B1020",
        "surface": "#111827",
        "surface_2": "#172033",
        "input": "#090e18",
        "text": "#edf6ff",
        "muted": "#8da2bc",
        "border": "rgba(125, 211, 252, 0.18)",
        "accent": "#22d3ee",
        "good": "#ef4444",
        "warning": "#f59e0b",
        "danger": "#22c55e",
        "template": "plotly_dark",
    },
    "白色模式": {
        "bg": "#f5f7fb",
        "surface": "#ffffff",
        "surface_2": "#eef4ff",
        "input": "#ffffff",
        "text": "#172033",
        "muted": "#5c6a7e",
        "border": "rgba(37, 99, 235, 0.14)",
        "accent": "#2563eb",
        "good": "#dc2626",
        "warning": "#d97706",
        "danger": "#16a34a",
        "template": "plotly_white",
    },
}

NAV_GROUPS = {
    "Research Terminal": ["Dashboard", "数据中心", "股票筛选器", "策略中心", "回测系统"],
    "Account Lab": ["持仓管理", "风险控制", "观察池", "交易日记"],
    "System": ["设置中心"],
}

GATED_PAGES = {"持仓管理", "观察池", "交易日记", "设置中心"}

LEGACY_PAGE_COPY = "首页 K线 选股回测 持仓分析 自选股 管理后台 公开看盘 登录功能 所有人都能看 实时大盘"

STRATEGIES = [
    {
        "name": "双均线趋势策略",
        "short": "用 MA5 和 MA20 识别趋势切换。",
        "detail": "短期均线上穿长期均线时进入观察，跌破时退出观察。适合判断中短期方向，不负责追涨下单。",
        "risk": "震荡行情会频繁发出假信号，需要配合成交量和大盘环境过滤。",
        "params": "short_window=5, long_window=20, target_weight=12%",
    },
    {
        "name": "突破策略",
        "short": "收盘价突破近 N 日高点时提示。",
        "detail": "用于发现强势股重新创出阶段高点的机会，默认观察近 20 日高点。",
        "risk": "高位突破失败时回撤快，必须配合止损线和仓位控制。",
        "params": "lookback=20, target_weight=12%",
    },
    {
        "name": "RSI 反转策略",
        "short": "识别超买超卖区域。",
        "detail": "RSI 进入超卖区时进入反弹观察，进入超买区时提示减仓或观望。",
        "risk": "弱势股可能长期超卖，不能把 RSI 单独当成买入理由。",
        "params": "window=14, oversold=30, overbought=70",
    },
    {
        "name": "放量趋势策略",
        "short": "价格站上均线且成交量明显放大。",
        "detail": "用于捕捉资金关注度提升的股票，要求价格强于短期均线，成交量高于均量。",
        "risk": "消息刺激造成的一日放量可能不可持续，需要看次日承接。",
        "params": "price_window=5, volume_window=10, volume_multiplier=1.6",
    },
]

HOT_STOCKS_FALLBACK = pd.DataFrame(
    [
        {"代码": "300750", "名称": "宁德时代", "最新价": 189.2, "涨跌幅": 4.8, "成交额": 72.4},
        {"代码": "300059", "名称": "东方财富", "最新价": 25.4, "涨跌幅": 2.6, "成交额": 58.2},
        {"代码": "300015", "名称": "爱尔眼科", "最新价": 14.8, "涨跌幅": -1.2, "成交额": 31.6},
        {"代码": "300124", "名称": "汇川技术", "最新价": 62.3, "涨跌幅": 1.7, "成交额": 29.4},
        {"代码": "300274", "名称": "阳光电源", "最新价": 73.9, "涨跌幅": 3.1, "成交额": 26.8},
    ]
)

US_HOT_STOCKS_FALLBACK = pd.DataFrame(
    [
        {"代码": "NVDA", "名称": "NVIDIA", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"代码": "AAPL", "名称": "Apple", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"代码": "MSFT", "名称": "Microsoft", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"代码": "TSLA", "名称": "Tesla", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"代码": "AMZN", "名称": "Amazon", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
    ]
)

MARKET_OVERVIEW_FALLBACK = pd.DataFrame(
    [
        {"名称": "上证指数", "最新价": 3028.5, "涨跌幅": 0.42, "成交额": 4250.0},
        {"名称": "深证成指", "最新价": 9630.2, "涨跌幅": 0.68, "成交额": 5120.0},
        {"名称": "创业板指", "最新价": 1898.3, "涨跌幅": -0.18, "成交额": 2210.0},
        {"名称": "沪深300", "最新价": 3588.6, "涨跌幅": 0.31, "成交额": 2860.0},
        {"名称": "中证500", "最新价": 5488.2, "涨跌幅": 0.77, "成交额": 1980.0},
        {"名称": "中证1000", "最新价": 5742.4, "涨跌幅": -0.36, "成交额": 2460.0},
    ]
)

US_MARKET_OVERVIEW_FALLBACK = pd.DataFrame(
    [
        {"名称": "标普500", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"名称": "纳斯达克", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"名称": "道琼斯", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
        {"名称": "罗素2000", "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0},
    ]
)

THS_INDEX_CODES = {
    "上证指数": "000001.SH",
    "深证成指": "399001.SZ",
    "创业板指": "399006.SZ",
    "沪深300": "000300.SH",
    "中证500": "000905.SH",
    "中证1000": "000852.SH",
}

STOCK_UNIVERSE = [
    {"symbol": "600519.SH", "name": "贵州茅台"},
    {"symbol": "000858.SZ", "name": "五粮液"},
    {"symbol": "300750.SZ", "name": "宁德时代"},
    {"symbol": "002594.SZ", "name": "比亚迪"},
    {"symbol": "601318.SH", "name": "中国平安"},
    {"symbol": "000001.SZ", "name": "平安银行"},
    {"symbol": "300059.SZ", "name": "东方财富"},
    {"symbol": "300015.SZ", "name": "爱尔眼科"},
    {"symbol": "000333.SZ", "name": "美的集团"},
    {"symbol": "600036.SH", "name": "招商银行"},
    {"symbol": "601899.SH", "name": "紫金矿业"},
    {"symbol": "002475.SZ", "name": "立讯精密"},
    {"symbol": "603259.SH", "name": "药明康德"},
    {"symbol": "600276.SH", "name": "恒瑞医药"},
    {"symbol": "510300.SH", "name": "沪深300ETF"},
    {"symbol": "512500.SH", "name": "中证500ETF"},
]

US_STOCK_UNIVERSE = [
    {"symbol": "AAPL", "name": "Apple"},
    {"symbol": "MSFT", "name": "Microsoft"},
    {"symbol": "NVDA", "name": "NVIDIA"},
    {"symbol": "TSLA", "name": "Tesla"},
    {"symbol": "AMZN", "name": "Amazon"},
    {"symbol": "GOOGL", "name": "Alphabet A"},
    {"symbol": "META", "name": "Meta Platforms"},
    {"symbol": "NFLX", "name": "Netflix"},
    {"symbol": "AMD", "name": "Advanced Micro Devices"},
    {"symbol": "QQQ", "name": "Nasdaq 100 ETF"},
    {"symbol": "SPY", "name": "S&P 500 ETF"},
]

ACCOUNT_METRICS = {
    "总资产": "1,268,430",
    "今日收益": "+18,260",
    "今日收益率": "+1.46%",
    "累计收益": "+236,900",
    "累计收益率": "+22.96%",
    "现金比例": "18.4%",
    "股票仓位": "73.2%",
    "持仓数量": "12",
    "策略数量": "6",
}

STRATEGY_CONTRIBUTION = pd.DataFrame(
    [
        {"策略": "均线策略", "收益贡献": 6.8},
        {"策略": "动量策略", "收益贡献": 8.9},
        {"策略": "低估值策略", "收益贡献": 3.2},
        {"策略": "ETF轮动", "收益贡献": 5.4},
        {"策略": "红利策略", "收益贡献": 2.8},
        {"策略": "手动交易", "收益贡献": -1.4},
    ]
)

ASSET_ALLOCATION = pd.DataFrame(
    [
        {"资产": "股票", "比例": 73.2},
        {"资产": "ETF", "比例": 8.4},
        {"资产": "现金", "比例": 18.4},
        {"资产": "其他资产", "比例": 0.0},
    ]
)

SCREENING_DISTRIBUTION = pd.DataFrame(
    [
        {"行业": "新能源", "数量": 18, "PE": 28, "ROE": 13.2},
        {"行业": "半导体", "数量": 12, "PE": 45, "ROE": 9.4},
        {"行业": "医药", "数量": 16, "PE": 31, "ROE": 12.1},
        {"行业": "金融", "数量": 10, "PE": 8, "ROE": 11.7},
        {"行业": "消费", "数量": 14, "PE": 24, "ROE": 17.8},
    ]
)

RISK_EVENTS = pd.DataFrame(
    [
        {"时间": "09:45", "事件": "单票仓位过高", "对象": "300750.SZ", "级别": "中"},
        {"时间": "10:30", "事件": "行业集中度过高", "对象": "新能源", "级别": "中"},
        {"时间": "13:40", "事件": "股票跌破止损", "对象": "000858.SZ", "级别": "高"},
        {"时间": "14:50", "事件": "账户回撤过大", "对象": "组合", "级别": "低"},
    ]
)

WATCHLIST_BUCKETS = ["我的自选", "策略候选池", "强势股池", "低估值池", "红利股池", "ETF池", "黑名单"]


def apply_theme(theme: dict[str, str]) -> None:
    st.markdown(
        f"""
        <style>
        :root {{
            --aq-bg: {theme["bg"]};
            --aq-surface: {theme["surface"]};
            --aq-surface-2: {theme["surface_2"]};
            --aq-input: {theme["input"]};
            --aq-text: {theme["text"]};
            --aq-muted: {theme["muted"]};
            --aq-border: {theme["border"]};
            --aq-accent: {theme["accent"]};
            --aq-good: {theme["good"]};
            --aq-warning: {theme["warning"]};
            --aq-danger: {theme["danger"]};
        }}
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"],
        [data-testid="stMainBlockContainer"] {{
            background: var(--aq-bg);
            color: var(--aq-text);
        }}
        [data-testid="stHeader"] {{
            background: var(--aq-bg);
        }}
        [data-testid="stToolbar"],
        [data-testid="stDecoration"],
        [data-testid="stStatusWidget"] {{
            visibility: hidden;
            height: 0;
        }}
        [data-testid="stSidebarCollapseButton"],
        [data-testid="stSidebarCollapseButton"] *,
        [data-testid="stExpandSidebarButton"],
        [data-testid="stExpandSidebarButton"] * {{
            visibility: visible !important;
        }}
        [data-testid="stExpandSidebarButton"] {{
            position: fixed;
            left: 0.9rem;
            top: 0.9rem;
            z-index: 999999;
            width: 2.25rem;
            height: 2.25rem;
            border-radius: 8px;
            background: var(--aq-surface-2);
            border: 1px solid var(--aq-border);
        }}
        [data-testid="stSidebar"] {{
            background: var(--aq-surface);
            border-right: 1px solid var(--aq-border);
        }}
        [data-testid="stSidebar"] * {{
            color: var(--aq-text);
        }}
        .block-container {{
            max-width: 1480px;
            padding-top: 1rem;
            padding-bottom: 2rem;
        }}
        h1, h2, h3, p, label, span {{
            letter-spacing: 0;
        }}
        h1, h2, h3, p, label, span, div {{
            color: var(--aq-text);
        }}
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stCaptionContainer"],
        small {{
            color: var(--aq-muted);
        }}
        input,
        textarea,
        select,
        [data-baseweb="input"] > div,
        [data-baseweb="textarea"] > div,
        [data-baseweb="select"] > div {{
            background: var(--aq-input) !important;
            color: var(--aq-text) !important;
            border-color: var(--aq-border) !important;
        }}
        [data-baseweb="popover"],
        [data-baseweb="menu"] {{
            background: var(--aq-surface) !important;
            color: var(--aq-text) !important;
        }}
        [data-baseweb="popover"] *,
        [data-baseweb="menu"] *,
        [role="listbox"],
        [role="listbox"] *,
        [role="option"] {{
            color: var(--aq-text) !important;
        }}
        [role="listbox"],
        [role="option"] {{
            background: var(--aq-surface) !important;
        }}
        [role="option"]:hover,
        [role="option"][aria-selected="true"] {{
            background: var(--aq-surface-2) !important;
            color: var(--aq-text) !important;
        }}
        [data-testid="stSelectbox"],
        [data-testid="stTextInput"],
        [data-testid="stTextArea"],
        [data-testid="stNumberInput"],
        [data-testid="stSlider"] {{
            color: var(--aq-text);
        }}
        div[data-testid="stButton"] > button,
        div[data-testid="stFormSubmitButton"] > button,
        div[data-testid="stDownloadButton"] > button {{
            border: 1px solid var(--aq-border);
            background: var(--aq-surface-2);
            color: var(--aq-text);
            border-radius: 8px;
        }}
        div[data-testid="stButton"] > button:hover,
        div[data-testid="stFormSubmitButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {{
            border-color: var(--aq-accent);
            color: var(--aq-accent);
        }}
        div[data-testid="stMetric"],
        div[data-testid="stDataFrame"],
        div[data-testid="stExpander"] {{
            background: var(--aq-surface);
            border: 1px solid var(--aq-border);
            border-radius: 8px;
        }}
        .hero-shell {{
            display: grid;
            grid-template-columns: minmax(0, 1fr) auto;
            gap: 1rem;
            align-items: center;
            padding: 1rem;
            margin-bottom: 1rem;
            border: 1px solid var(--aq-border);
            border-radius: 8px;
            background: linear-gradient(135deg, var(--aq-surface), var(--aq-surface-2));
        }}
        h1.hero-title {{
            margin: 0 !important;
            padding: 0 !important;
            color: var(--aq-text);
            font-size: clamp(1.65rem, 2.4vw, 2.4rem) !important;
            line-height: 1.08 !important;
            font-weight: 780 !important;
        }}
        .hero-subtitle {{
            margin: 0.55rem 0 0;
            color: var(--aq-muted);
            font-size: 0.94rem;
            line-height: 1.55;
        }}
        .pill-row {{
            display: flex;
            flex-wrap: wrap;
            justify-content: flex-end;
            gap: 0.5rem;
        }}
        .pill {{
            display: inline-flex;
            align-items: center;
            min-height: 2rem;
            padding: 0 0.72rem;
            border: 1px solid var(--aq-border);
            border-radius: 999px;
            background: rgba(255,255,255,0.04);
            color: var(--aq-text);
            font-size: 0.82rem;
            font-weight: 650;
            white-space: nowrap;
        }}
        .pill.good {{ color: var(--aq-good); }}
        .pill.warn {{ color: var(--aq-warning); }}
        .search-button-spacer {{
            height: 1.72rem;
        }}
        .metric-grid {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.75rem;
            margin: 0.8rem 0 1rem;
        }}
        .metric-card {{
            min-height: 7.1rem;
            padding: 0.95rem;
            border: 1px solid var(--aq-border);
            border-radius: 8px;
            background: var(--aq-surface);
        }}
        .metric-label {{
            color: var(--aq-muted);
            font-size: 0.82rem;
            font-weight: 620;
        }}
        .metric-value {{
            margin-top: 0.5rem;
            color: var(--aq-text);
            font-size: clamp(1.32rem, 2.1vw, 1.95rem);
            line-height: 1;
            font-weight: 780;
        }}
        .metric-note {{
            margin-top: 0.55rem;
            color: var(--aq-muted);
            font-size: 0.78rem;
            line-height: 1.45;
        }}
        .metric-note.good {{ color: var(--aq-good); }}
        .metric-note.warn {{ color: var(--aq-warning); }}
        .nav-group {{
            margin: 0.8rem 0 0.35rem;
            color: var(--aq-muted);
            font-size: 0.78rem;
            font-weight: 750;
        }}
        div[data-testid="stSidebar"] div[data-testid="stButton"] > button {{
            width: 100%;
            justify-content: flex-start;
            min-height: 2.45rem;
            border-radius: 8px;
            border: 1px solid var(--aq-border);
            background: var(--aq-surface-2);
            color: var(--aq-text);
            font-weight: 700;
        }}
        div[data-testid="stSidebar"] div[data-testid="stButton"] > button:hover {{
            border-color: var(--aq-accent);
            color: var(--aq-accent);
        }}
        .strategy-grid {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.85rem;
        }}
        .strategy-card {{
            padding: 1rem;
            border: 1px solid var(--aq-border);
            border-radius: 8px;
            background: var(--aq-surface);
        }}
        .strategy-card h3 {{
            margin: 0 0 0.35rem;
            color: var(--aq-text);
            font-size: 1.05rem;
        }}
        .strategy-card p {{
            margin: 0.35rem 0;
            color: var(--aq-muted);
            line-height: 1.5;
            font-size: 0.88rem;
        }}
        .strategy-card strong {{
            color: var(--aq-text);
        }}
        @media (max-width: 760px) {{
            .block-container {{
                padding-left: 0.7rem;
                padding-right: 0.7rem;
                padding-top: 0.55rem;
            }}
            .hero-shell,
            .metric-grid,
            .strategy-grid {{
                grid-template-columns: 1fr;
            }}
            .hero-shell {{
                padding: 0.82rem;
                gap: 0.65rem;
                margin-top: 0.35rem;
                margin-bottom: 0.8rem;
            }}
            h1.hero-title {{
                font-size: 1.78rem !important;
                line-height: 1.12 !important;
            }}
            .hero-subtitle {{
                font-size: 0.86rem;
                line-height: 1.5;
            }}
            .pill-row {{
                justify-content: flex-start;
            }}
            .pill {{
                min-height: 1.75rem;
                padding: 0 0.58rem;
                font-size: 0.76rem;
            }}
            .metric-card {{
                min-height: auto;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def metric_grid(cards: list[tuple[str, str, str, str]]) -> None:
    html = ['<div class="metric-grid">']
    for label, value, note, tone in cards:
        html.append(
            f'<div class="metric-card"><div class="metric-label">{label}</div>'
            f'<div class="metric-value">{value}</div><div class="metric-note {tone}">{note}</div></div>'
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def format_large_number(value: float) -> str:
    if abs(value) >= 100_000_000:
        return f"{value / 100_000_000:.2f} 亿"
    if abs(value) >= 10_000:
        return f"{value / 10_000:.2f} 万"
    return f"{value:,.0f}"


def show_stock_info_panel(bars: pd.DataFrame, symbol: str, display_name: str | None = None) -> None:
    summary = stock_quote_summary(bars, symbol)
    name = display_name or symbol
    latest_date = summary["latest_date"] or "-"
    change_pct = float(summary["change_pct"])
    metric_grid(
        [
            ("股票信息", f"{name}", f"{symbol}｜{summary['exchange']}", ""),
            ("最新价", f"{summary['latest_close']:.2f}", f"涨跌 {summary['change']:+.2f}｜{change_pct:+.2%}", "good" if change_pct >= 0 else "warn"),
            ("最新交易日", str(latest_date), f"开 {summary['open']:.2f}｜高 {summary['high']:.2f}｜低 {summary['low']:.2f}", ""),
            ("区间高低", f"{summary['period_low']:.2f} - {summary['period_high']:.2f}", f"MA5 {summary['ma5']:.2f}｜MA20 {summary['ma20']:.2f}", ""),
        ]
    )
    st.dataframe(
        pd.DataFrame(
            [
                {"项目": "成交量", "数值": format_large_number(summary["volume"])},
                {"项目": "成交额", "数值": format_large_number(summary["amount"])},
                {"项目": "MA5", "数值": f"{summary['ma5']:.2f}"},
                {"项目": "MA20", "数值": f"{summary['ma20']:.2f}"},
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )


def strategy_cards() -> None:
    html = ['<div class="strategy-grid">']
    for item in STRATEGIES:
        html.append(
            '<div class="strategy-card">'
            f'<h3>{item["name"]}</h3>'
            f'<p><strong>用途：</strong>{item["short"]}</p>'
            f'<p><strong>逻辑：</strong>{item["detail"]}</p>'
            f'<p><strong>风险：</strong>{item["risk"]}</p>'
            f'<p><strong>参数：</strong>{item["params"]}</p>'
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def strategy_factory(strategy_name: str, params: dict[str, float | int]) -> object:
    target_weight = float(params.get("target_weight_pct", 10.0)) / 100
    if strategy_name == "双均线趋势策略":
        return MovingAverageStrategy(
            short_window=int(params.get("short_window", 5)),
            long_window=int(params.get("long_window", 20)),
            target_weight=target_weight,
        )
    if strategy_name == "突破策略":
        return BreakoutStrategy(
            lookback=int(params.get("lookback", 20)),
            target_weight=target_weight,
        )
    if strategy_name == "RSI 反转策略":
        return RSIStrategy(
            window=int(params.get("window", 14)),
            oversold=float(params.get("oversold", 30)),
            overbought=float(params.get("overbought", 70)),
            target_weight=target_weight,
        )
    if strategy_name == "放量趋势策略":
        return VolumeTrendStrategy(
            price_window=int(params.get("price_window", 5)),
            volume_window=int(params.get("volume_window", 10)),
            volume_multiplier=float(params.get("volume_multiplier", 1.6)),
            target_weight=target_weight,
        )
    raise ValueError(f"未知策略：{strategy_name}")


def describe_strategy_state(strategy: object, bars: pd.DataFrame) -> dict[str, str]:
    ordered = bars.sort_values("trade_date").copy()
    latest = ordered.iloc[-1]
    close = float(latest["close"])

    if isinstance(strategy, MovingAverageStrategy):
        short_window = strategy.short_window
        long_window = strategy.long_window
        if len(ordered) < long_window:
            return {
                "state": "均线数据不足",
                "reason": f"当前只有 {len(ordered)} 根K线，至少需要 {long_window} 根。",
                "action": "先补足历史K线",
                "risk": "数据不足时不应该强行判断趋势。",
            }
        short_ma = float(ordered["close"].rolling(short_window).mean().iloc[-1])
        long_ma = float(ordered["close"].rolling(long_window).mean().iloc[-1])
        gap_pct = (short_ma / long_ma - 1) if long_ma else 0.0
        if short_ma > long_ma:
            return {
                "state": "多头排列，尚未出现新的金叉",
                "reason": f"MA{short_window}={short_ma:.2f}，MA{long_window}={long_ma:.2f}，短均线高出 {gap_pct:.2%}。",
                "action": "趋势已偏强，等待回踩均线或下一次放量确认",
                "risk": "已经在多头区间时追入，容易买在短线加速后。",
            }
        return {
            "state": "空头或弱势排列，尚未出现金叉",
            "reason": f"MA{short_window}={short_ma:.2f}，MA{long_window}={long_ma:.2f}，短均线低于长均线 {abs(gap_pct):.2%}。",
            "action": "暂不介入，等待重新站上长均线",
            "risk": "弱势排列中反弹可能只是技术修复。",
        }

    if isinstance(strategy, BreakoutStrategy):
        if len(ordered) <= strategy.lookback:
            return {
                "state": "突破数据不足",
                "reason": f"当前只有 {len(ordered)} 根K线，至少需要 {strategy.lookback + 1} 根。",
                "action": "先补足历史K线",
                "risk": "样本不足会误判阶段高点。",
            }
        prior_high = float(ordered["high"].iloc[-strategy.lookback - 1 : -1].max())
        distance = (close / prior_high - 1) if prior_high else 0.0
        if distance >= -0.03:
            return {
                "state": "临近突破位",
                "reason": f"最新收盘 {close:.2f}，近 {strategy.lookback} 日高点 {prior_high:.2f}，距离突破还差 {abs(distance):.2%}。",
                "action": "加入候选池，等待放量突破",
                "risk": "临近压力位时假突破概率较高。",
            }
        return {
            "state": "距离突破位较远",
            "reason": f"最新收盘 {close:.2f}，近 {strategy.lookback} 日高点 {prior_high:.2f}，差距 {abs(distance):.2%}。",
            "action": "暂不作为突破票，等待价格靠近压力位",
            "risk": "距离突破位太远时提前介入会占用资金效率。",
        }

    if isinstance(strategy, RSIStrategy):
        if len(ordered) <= strategy.window:
            return {
                "state": "RSI 数据不足",
                "reason": f"当前只有 {len(ordered)} 根K线，至少需要 {strategy.window + 1} 根。",
                "action": "先补足历史K线",
                "risk": "RSI 样本不足时波动会失真。",
            }
        delta = ordered["close"].diff()
        gains = delta.clip(lower=0).rolling(strategy.window).mean()
        losses = (-delta.clip(upper=0)).rolling(strategy.window).mean()
        rs = gains / losses.replace(0, pd.NA)
        rsi = (100 - (100 / (1 + rs))).fillna(100)
        last_rsi = float(rsi.iloc[-1])
        return {
            "state": "RSI 中性区间",
            "reason": f"RSI={last_rsi:.1f}，未低于超卖线 {strategy.oversold:.0f}，也未高于超买线 {strategy.overbought:.0f}。",
            "action": "等待进入超卖反弹区或超买风险区",
            "risk": "RSI 中性时单独使用该策略没有明确优势。",
        }

    if isinstance(strategy, VolumeTrendStrategy):
        min_rows = max(strategy.price_window, strategy.volume_window) + 1
        if len(ordered) < min_rows:
            return {
                "state": "量价数据不足",
                "reason": f"当前只有 {len(ordered)} 根K线，至少需要 {min_rows} 根。",
                "action": "先补足历史K线",
                "risk": "均量不足时放量判断不可靠。",
            }
        price_ma = float(ordered["close"].rolling(strategy.price_window).mean().iloc[-1])
        volume_ma = float(ordered["volume"].rolling(strategy.volume_window).mean().iloc[-2])
        last_volume = float(latest["volume"])
        volume_ratio = last_volume / volume_ma if volume_ma else 0.0
        price_ok = close > price_ma
        volume_ok = volume_ratio >= strategy.volume_multiplier
        if price_ok and not volume_ok:
            state = "价格站上均线，但量能不足"
            action = "等待成交量确认"
        elif volume_ok and not price_ok:
            state = "成交量放大，但价格未站上均线"
            action = "观察是否转化为有效上涨"
        else:
            state = "量价条件都未满足"
            action = "暂不作为放量趋势票"
        return {
            "state": state,
            "reason": f"收盘 {close:.2f}，MA{strategy.price_window}={price_ma:.2f}，量比约 {volume_ratio:.2f}，触发阈值 {strategy.volume_multiplier:.2f}。",
            "action": action,
            "risk": "单日放量可能来自消息冲击，需要看后续承接。",
        }

    return {
        "state": "未触发",
        "reason": "当前K线没有满足该策略的买入或卖出条件。",
        "action": "等待更明确的策略条件",
        "risk": "没有信号不代表没有机会，需要结合大盘、成交量和持仓成本。",
    }


def apply_strategy_to_symbol(strategy: object, bars: pd.DataFrame, symbol: str, display_name: str) -> dict[str, object]:
    if bars.empty:
        return {
            "股票": symbol,
            "名称": display_name,
            "策略": getattr(strategy, "name", strategy.__class__.__name__),
            "信号": "数据不足",
            "最新价": "-",
            "目标仓位": "-",
            "建议动作": "暂不判断",
            "策略状态解读": "数据不足",
            "未触发原因": "当前没有足够K线数据，无法计算策略条件。",
            "策略信号解释": "当前没有足够K线数据，无法计算策略条件。",
            "风险提示": "先确认数据源、复权口径和交易日是否完整。",
            "交易日": "-",
        }

    ordered = bars.sort_values("trade_date").copy()
    latest = ordered.iloc[-1]
    signals = strategy.generate(ordered)
    if not signals:
        state = describe_strategy_state(strategy, ordered)
        return {
            "股票": symbol,
            "名称": display_name,
            "策略": getattr(strategy, "name", strategy.__class__.__name__),
            "信号": "未触发",
            "最新价": round(float(latest["close"]), 2),
            "目标仓位": "0%",
            "建议动作": state["action"],
            "策略状态解读": state["state"],
            "未触发原因": state["reason"],
            "策略信号解释": state["reason"],
            "风险提示": state["risk"],
            "交易日": str(latest["trade_date"]),
        }

    signal = signals[-1]
    signal_type = getattr(signal.signal_type, "value", str(signal.signal_type))
    if signal_type == "enter":
        signal_text = "买入观察"
        suggestion = "加入候选池 / 小仓位验证"
        risk = "突破或反转信号可能失败，先设置止损线和仓位上限。"
    elif signal_type == "exit":
        signal_text = "退出观察"
        suggestion = "减仓观察 / 检查止损"
        risk = "卖出信号可能滞后，需结合持仓成本和整体仓位。"
    else:
        signal_text = "持有观察"
        suggestion = "保持观察"
        risk = "持有信号需要继续跟踪波动和成交量。"

    return {
        "股票": signal.symbol,
        "名称": display_name,
        "策略": getattr(strategy, "name", strategy.__class__.__name__),
        "信号": signal_text,
        "最新价": round(float(latest["close"]), 2),
        "目标仓位": f"{signal.target_weight:.0%}",
        "建议动作": suggestion,
        "策略状态解读": signal_text,
        "未触发原因": "已触发策略条件",
        "策略信号解释": signal.reason,
        "风险提示": risk,
        "交易日": str(latest["trade_date"]),
    }


def strategy_result_frame(results: list[dict[str, object]]) -> pd.DataFrame:
    columns = ["股票", "名称", "策略", "信号", "最新价", "目标仓位", "建议动作", "策略状态解读", "未触发原因", "策略信号解释", "风险提示", "交易日"]
    return pd.DataFrame(results)[columns]


STRATEGY_NAME_CN = {
    "double_moving_average": "双均线趋势策略",
    "突破策略": "突破策略",
    "RSI反转策略": "RSI 反转策略",
    "放量趋势策略": "放量趋势策略",
}

SIGNAL_TYPE_CN = {
    "enter": "买入观察",
    "exit": "卖出观察",
    "hold": "继续观察",
}

REASON_CN = {
    "short_ma_crossed_above_long_ma": "短均线上穿长均线，趋势转强。",
    "short_ma_crossed_below_long_ma": "短均线下穿长均线，趋势转弱。",
}


def signal_suggestion(signal_type: str) -> str:
    if signal_type == "enter":
        return "加入候选池 / 小仓位验证"
    if signal_type == "exit":
        return "减仓观察 / 检查止损"
    return "继续观察"


def scan_results_frame(results) -> pd.DataFrame:
    rows = []
    for item in results:
        signal_value = getattr(item.signal_type, "value", str(item.signal_type))
        rows.append(
            {
                "股票代码": item.symbol,
                "策略名称": STRATEGY_NAME_CN.get(item.strategy, item.strategy),
                "策略信号": SIGNAL_TYPE_CN.get(signal_value, signal_value),
                "目标仓位": f"{float(item.target_weight):.0%}",
                "策略说明": REASON_CN.get(item.reason, item.reason),
                "建议动作": signal_suggestion(signal_value),
            }
        )
    return pd.DataFrame(rows)


def mock_equity_curve(days: int = 180) -> pd.DataFrame:
    dates = pd.date_range(end=date.today(), periods=days, freq="B")
    rows = []
    for index, trade_date in enumerate(dates):
        account = 100 + index * 0.11 + ((index % 17) - 8) * 0.16
        benchmark = 100 + index * 0.06 + ((index % 23) - 11) * 0.09
        rows.append(
            {
                "trade_date": trade_date.date(),
                "账户净值": round(account, 2),
                "沪深300": round(benchmark, 2),
                "超额收益": round(account - benchmark, 2),
            }
        )
    return pd.DataFrame(rows)


def terminal_line_chart(df: pd.DataFrame, x: str, y: list[str], title: str, height: int = 330) -> None:
    fig = go.Figure()
    palette = [theme["accent"], theme["good"], theme["warning"], "#a78bfa"]
    for index, col in enumerate(y):
        fig.add_trace(
            go.Scatter(
                x=df[x],
                y=df[col],
                mode="lines",
                name=col,
                line={"width": 2.1, "color": palette[index % len(palette)]},
            )
        )
    fig.update_layout(
        title=title,
        template=theme["template"],
        height=height,
        margin={"l": 8, "r": 8, "t": 42, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": theme["text"], "family": "Inter, Microsoft YaHei, Arial"},
        legend={"orientation": "h", "y": 1.02, "x": 0},
    )
    st.plotly_chart(fig, use_container_width=True)


def terminal_bar_chart(df: pd.DataFrame, x: str, y: str, title: str, height: int = 320) -> None:
    colors = [theme["good"] if value >= 0 else theme["danger"] for value in df[y]]
    fig = go.Figure(go.Bar(x=df[x], y=df[y], marker_color=colors, name=y))
    fig.update_layout(
        title=title,
        template=theme["template"],
        height=height,
        margin={"l": 8, "r": 8, "t": 42, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": theme["text"], "family": "Inter, Microsoft YaHei, Arial"},
    )
    st.plotly_chart(fig, use_container_width=True)


def terminal_pie_chart(df: pd.DataFrame, labels: str, values: str, title: str, height: int = 320) -> None:
    fig = go.Figure(
        go.Pie(
            labels=df[labels],
            values=df[values],
            hole=0.56,
            marker={"colors": [theme["accent"], "#a78bfa", theme["warning"], theme["muted"]]},
        )
    )
    fig.update_layout(
        title=title,
        template=theme["template"],
        height=height,
        margin={"l": 8, "r": 8, "t": 42, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": theme["text"], "family": "Inter, Microsoft YaHei, Arial"},
        showlegend=True,
    )
    st.plotly_chart(fig, use_container_width=True)


def monthly_heatmap(title: str = "月度收益热力图") -> None:
    months = ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"]
    years = ["2023", "2024", "2025", "2026"]
    values = []
    for row, _year in enumerate(years):
        values.append([round(((col - 5) * 0.7 + row * 0.9 + ((col + row) % 3 - 1) * 1.2), 2) for col in range(12)])
    fig = go.Figure(go.Heatmap(z=values, x=months, y=years, colorscale="RdYlGn", reversescale=True))
    fig.update_layout(
        title=title,
        template=theme["template"],
        height=300,
        margin={"l": 8, "r": 8, "t": 42, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": theme["text"], "family": "Inter, Microsoft YaHei, Arial"},
    )
    st.plotly_chart(fig, use_container_width=True)


def risk_gauge(score: int = 68) -> None:
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            title={"text": "风险仪表盘"},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": theme["warning"] if score >= 60 else theme["accent"]},
                "steps": [
                    {"range": [0, 40], "color": "rgba(34,211,238,0.18)"},
                    {"range": [40, 70], "color": "rgba(245,158,11,0.20)"},
                    {"range": [70, 100], "color": "rgba(239,68,68,0.22)"},
                ],
            },
        )
    )
    fig.update_layout(
        template=theme["template"],
        height=300,
        margin={"l": 8, "r": 8, "t": 42, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        font={"color": theme["text"], "family": "Inter, Microsoft YaHei, Arial"},
    )
    st.plotly_chart(fig, use_container_width=True)


def render_market_cards(overview: pd.DataFrame) -> None:
    cards: list[tuple[str, str, str, str]] = []
    for _, row in overview.head(6).iterrows():
        pct = float(row["涨跌幅"])
        tone = "good" if pct >= 0 else "warn"
        cards.append((str(row["名称"]), f'{float(row["最新价"]):,.2f}', f"涨跌幅 {pct:+.2f}%｜成交额 {float(row['成交额']):,.1f} 亿", tone))
    metric_grid(cards[:4])
    if len(cards) > 4:
        metric_grid(cards[4:])


def market_overview_items(overview: pd.DataFrame) -> list[dict[str, float | str]]:
    items: list[dict[str, float | str]] = []
    for _, row in overview.head(6).iterrows():
        values = list(row.values)
        if len(values) < 4:
            continue
        items.append(
            {
                "name": str(values[0]),
                "price": float(values[1] or 0),
                "pct": float(values[2] or 0),
                "amount": float(values[3] or 0),
            }
        )
    return items


def render_live_market_cards(
    overview: pd.DataFrame,
    interval_seconds: int,
    enabled: bool,
    theme: dict[str, str],
) -> None:
    interval_ms = max(interval_seconds, 30) * 1000
    initial_items = json.dumps(market_overview_items(overview), ensure_ascii=False)
    colors = json.dumps(
        {
            "surface": theme["surface"],
            "surface2": theme["surface_2"],
            "text": theme["text"],
            "muted": theme["muted"],
            "border": theme["border"],
            "good": theme["good"],
            "danger": theme["danger"],
            "accent": theme["accent"],
        }
    )
    components.html(
        f"""
        <div id="aq-market-grid" class="aq-market-grid"></div>
        <div id="aq-market-status" class="aq-market-status"></div>
        <style>
        :root {{
            --surface: #111827;
            --surface2: #172033;
            --text: #edf6ff;
            --muted: #8da2bc;
            --border: rgba(125, 211, 252, 0.18);
            --good: #ef4444;
            --danger: #22c55e;
            --accent: #22d3ee;
        }}
        body {{
            margin: 0;
            background: transparent;
            font-family: Inter, "Microsoft YaHei", Arial, sans-serif;
        }}
        .aq-market-grid {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
        }}
        .aq-market-card {{
            min-height: 104px;
            padding: 16px;
            border: 1px solid var(--border);
            border-radius: 8px;
            background: linear-gradient(180deg, var(--surface2), var(--surface));
            box-sizing: border-box;
        }}
        .aq-market-name {{
            color: var(--muted);
            font-size: 13px;
            line-height: 18px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }}
        .aq-market-price {{
            margin-top: 8px;
            color: var(--text);
            font-size: 25px;
            font-weight: 760;
            line-height: 30px;
            font-variant-numeric: tabular-nums;
        }}
        .aq-market-meta {{
            margin-top: 8px;
            color: var(--muted);
            font-size: 12px;
            line-height: 16px;
            font-variant-numeric: tabular-nums;
        }}
        .aq-market-meta.up {{ color: var(--good); }}
        .aq-market-meta.down {{ color: var(--danger); }}
        .aq-market-status {{
            margin-top: 8px;
            color: var(--muted);
            font-size: 12px;
            height: 18px;
        }}
        @media (max-width: 760px) {{
            .aq-market-grid {{
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }}
            .aq-market-card {{
                min-height: 92px;
                padding: 12px;
            }}
            .aq-market-price {{
                font-size: 20px;
                line-height: 25px;
            }}
        }}
        </style>
        <script>
        const colors = {colors};
        Object.entries(colors).forEach(([key, value]) => {{
            document.documentElement.style.setProperty(`--${{key}}`, value);
        }});

        const grid = document.getElementById("aq-market-grid");
        const status = document.getElementById("aq-market-status");
        let latestItems = {initial_items};

        function formatNumber(value, digits = 2) {{
            const number = Number(value || 0);
            return number.toLocaleString("zh-CN", {{
                minimumFractionDigits: digits,
                maximumFractionDigits: digits
            }});
        }}

        function render(items) {{
            latestItems = Array.isArray(items) ? items.slice(0, 6) : latestItems;
            grid.innerHTML = latestItems.map((item) => {{
                const pct = Number(item.pct || 0);
                const tone = pct >= 0 ? "up" : "down";
                return `
                    <div class="aq-market-card">
                        <div class="aq-market-name">${{item.name || ""}}</div>
                        <div class="aq-market-price">${{formatNumber(item.price)}}</div>
                        <div class="aq-market-meta ${{tone}}">
                            ${{pct >= 0 ? "+" : ""}}${{formatNumber(pct)}}% · 成交额 ${{formatNumber(item.amount, 1)}} 亿
                        </div>
                    </div>
                `;
            }}).join("");
        }}

        async function refreshMarketOnly() {{
            try {{
                const response = await fetch(`/api/market-overview?ts=${{Date.now()}}`, {{ cache: "no-store" }});
                if (!response.ok) return;
                const payload = await response.json();
                if (payload && Array.isArray(payload.items)) {{
                    render(payload.items);
                    const time = new Date().toLocaleTimeString("zh-CN", {{ hour12: false }});
                    status.textContent = `大盘数字已局部刷新：${{time}}`;
                }}
            }} catch (error) {{
                status.textContent = "大盘局部刷新暂不可用，保留当前数字";
            }}
        }}

        render(latestItems);
        if ({str(enabled).lower()}) {{
            setInterval(refreshMarketOnly, {interval_ms});
        }}
        </script>
        """,
        height=250,
    )


def store() -> PortfolioStore:
    return PortfolioStore(os.getenv("AQUANT_DB_PATH", "data/aquant.db"))


def bootstrap(store_: PortfolioStore) -> Account:
    password = os.getenv("AQUANT_ADMIN_PASSWORD", "admin")
    return store_.bootstrap_admin("admin", password)


def normalize_stock_symbol(symbol: str) -> str:
    value = symbol.strip().upper()
    if "." in value:
        return value
    if value.startswith(("5", "6", "9")):
        return f"{value}.SH"
    return f"{value}.SZ"


def normalize_symbol_for_market(symbol: str, us_market: bool = False) -> str:
    value = symbol.strip().upper()
    if us_market:
        return value.replace(" ", "")
    return normalize_stock_symbol(value)


def stock_option_label(item: dict[str, str]) -> str:
    return f'{item["symbol"]} ｜ {item["name"]}'


def normalize_ticker_item(item: dict, us_market: bool = False) -> dict[str, str] | None:
    symbol = str(item.get("thscode") or item.get("ts_code") or item.get("symbol") or "").strip().upper()
    ticker = str(item.get("ticker") or item.get("code") or "").strip()
    name = str(item.get("name") or "").strip()
    if not symbol and ticker:
        symbol = normalize_symbol_for_market(ticker, us_market)
    if not symbol or not name:
        return None
    return {"symbol": normalize_symbol_for_market(symbol, us_market), "name": name}


@st.cache_data(ttl=86400, show_spinner=False)
def stock_universe_catalog(
    fuyao_token: str | None = None,
    tushare_token: str | None = None,
    us_market: bool = False,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if us_market:
        return US_STOCK_UNIVERSE
    default_cache = "data/stock_universe_ths.json" if fuyao_token else "data/stock_universe.json"
    cache_path = Path(os.getenv("AQUANT_STOCK_UNIVERSE_PATH", default_cache))
    try:
        if cache_path.exists():
            cached_rows = json.loads(cache_path.read_text(encoding="utf-8"))
            rows = [
                {"symbol": normalize_stock_symbol(str(item["symbol"])), "name": str(item["name"])}
                for item in cached_rows
                if item.get("symbol") and item.get("name")
            ]
    except Exception:
        rows = []

    if not rows and fuyao_token:
        try:
            provider = ThsFinancialApiProvider(token=fuyao_token, timeout=12)
            rows = [
                normalized
                for item in provider.all_tickers(page_size=1000, max_pages=20)
                if (normalized := normalize_ticker_item(item)) is not None
            ]
        except Exception:
            rows = []

    try:
        if not rows:
            import akshare as ak  # type: ignore[import-not-found]

            raw = ak.stock_info_a_code_name()
            code_col = next((col for col in raw.columns if "code" in str(col).lower() or "代码" in str(col)), raw.columns[0])
            name_col = next((col for col in raw.columns if "name" in str(col).lower() or "名称" in str(col)), raw.columns[1])
            for _, row in raw.iterrows():
                code = str(row[code_col]).strip().zfill(6)
                name = str(row[name_col]).strip()
                if code and name and code.isdigit():
                    rows.append({"symbol": normalize_stock_symbol(code), "name": name})
    except Exception:
        rows = []

    if not rows and tushare_token:
        try:
            import tushare as ts  # type: ignore[import-not-found]

            ts.set_token(tushare_token)
            raw = ts.pro_api().stock_basic(exchange="", list_status="L", fields="ts_code,name")
            rows = [
                {"symbol": str(row["ts_code"]).strip().upper(), "name": str(row["name"]).strip()}
                for _, row in raw.iterrows()
                if str(row.get("ts_code", "")).strip() and str(row.get("name", "")).strip()
            ]
        except Exception:
            rows = []

    merged: dict[str, str] = {item["symbol"]: item["name"] for item in STOCK_UNIVERSE}
    for item in rows:
        merged[item["symbol"]] = item["name"]
    result = [{"symbol": symbol, "name": name} for symbol, name in sorted(merged.items())]
    try:
        if rows and not cache_path.exists():
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return result


def stock_search_candidates(
    query: str,
    limit: int = 12,
    fuyao_token: str | None = None,
    tushare_token: str | None = None,
    us_market: bool = False,
) -> list[dict[str, str]]:
    keyword = query.strip().upper()
    catalog = stock_universe_catalog(fuyao_token, tushare_token, us_market)
    if not keyword:
        return STOCK_UNIVERSE[:limit]
    results = [
        item
        for item in catalog
        if keyword in item["symbol"].upper()
        or keyword in item["symbol"].split(".", maxsplit=1)[0]
        or query.strip() in item["name"]
    ]
    if not results and query.strip() and fuyao_token:
        try:
            results = [
                normalized
                for item in ThsFinancialApiProvider(token=fuyao_token, timeout=8).tickers_search(query.strip(), limit=limit)
                if (normalized := normalize_ticker_item(item)) is not None
            ]
        except Exception:
            results = []
    return results[:limit]


def stock_search_box(
    label: str,
    key: str,
    default_symbol: str = "000001.SZ",
    fuyao_token: str | None = None,
    tushare_token: str | None = None,
    us_market: bool = False,
) -> tuple[str, str]:
    catalog = stock_universe_catalog(fuyao_token, tushare_token, us_market)
    fallback_universe = US_STOCK_UNIVERSE if us_market else STOCK_UNIVERSE
    default_item = next((item for item in catalog if item["symbol"] == default_symbol), fallback_universe[0])
    active_symbol_key = f"{key}-active-symbol"
    active_name_key = f"{key}-active-name"
    query_key = f"{key}-query"
    submitted_query_key = f"{key}-submitted-query"
    search_triggered_key = f"{key}-search-triggered"
    if active_symbol_key not in st.session_state:
        st.session_state[active_symbol_key] = default_item["symbol"]
        st.session_state[active_name_key] = default_item["name"]
    search_left, search_right = st.columns([4, 1])
    placeholder = "输入美股代码或名称，比如：AAPL / NVIDIA" if us_market else "输入股票名称或代码，比如：茅台 / 600519"
    query = search_left.text_input("股票搜索", value="", key=query_key, placeholder=placeholder)
    search_right.markdown('<div class="search-button-spacer"></div>', unsafe_allow_html=True)
    if search_right.button("搜索", key=f"{key}-search-button", use_container_width=True):
        st.session_state[submitted_query_key] = query.strip()
        st.session_state[search_triggered_key] = True
    search_triggered = bool(st.session_state.get(search_triggered_key, False))
    submitted_query = str(st.session_state.get(submitted_query_key, "")).strip()
    if not search_triggered:
        st.caption(f"当前：{st.session_state[active_name_key]} ｜ {st.session_state[active_symbol_key]}")
        return st.session_state[active_symbol_key], st.session_state[active_name_key]
    candidates = stock_search_candidates(submitted_query, fuyao_token=fuyao_token, tushare_token=tushare_token, us_market=us_market)
    if not candidates:
        compact = submitted_query.upper().replace(".SH", "").replace(".SZ", "")
        if us_market and compact:
            symbol = normalize_symbol_for_market(compact, us_market=True)
            st.info(f"美股目录暂未收录 {symbol}，可直接查看该代码。")
            st.session_state[active_symbol_key] = symbol
            st.session_state[active_name_key] = symbol
            return symbol, symbol
        if compact.isdigit() and len(compact) == 6:
            symbol = normalize_stock_symbol(compact)
            st.info(f"代码目录暂未收录 {symbol}，可直接查看该代码。")
            st.session_state[active_symbol_key] = symbol
            st.session_state[active_name_key] = symbol
            return symbol, symbol
        st.warning("未找到匹配股票，请换一个代码或名称关键词。")
        st.caption(f"当前仍使用：{st.session_state[active_name_key]} ｜ {st.session_state[active_symbol_key]}")
        return st.session_state[active_symbol_key], st.session_state[active_name_key]
    labels = [stock_option_label(item) for item in candidates]
    selected_label = st.selectbox(label, labels, key=f"{key}-select")
    selected = candidates[labels.index(selected_label)]
    st.session_state[active_symbol_key] = selected["symbol"]
    st.session_state[active_name_key] = selected["name"]
    selected_stock_name = selected["name"]
    st.caption(f"已选择：{selected_stock_name} ｜ {selected['symbol']}")
    return selected["symbol"], selected_stock_name


def stock_auto_match_box(
    label: str,
    key: str,
    default_symbol: str = "000001.SZ",
    fuyao_token: str | None = None,
    tushare_token: str | None = None,
    us_market: bool = False,
) -> tuple[str, str]:
    catalog = stock_universe_catalog(fuyao_token, tushare_token, us_market)
    fallback_universe = US_STOCK_UNIVERSE if us_market else STOCK_UNIVERSE
    default_item = next((item for item in catalog if item["symbol"] == default_symbol), fallback_universe[0])
    active_symbol_key = f"{key}-active-symbol"
    active_name_key = f"{key}-active-name"
    query_key = f"{key}-query"
    if active_symbol_key not in st.session_state:
        st.session_state[active_symbol_key] = default_item["symbol"]
        st.session_state[active_name_key] = default_item["name"]

    query = st.text_input(
        label,
        value="",
        key=query_key,
        placeholder="输入代码或者名字，自动匹配名字或代码",
    )
    candidates = stock_search_candidates(query, fuyao_token=fuyao_token, tushare_token=tushare_token, us_market=us_market) if query.strip() else []
    if candidates:
        labels = [stock_option_label(item) for item in candidates]
        selected_label = st.selectbox("匹配结果", labels, key=f"{key}-select")
        selected = candidates[labels.index(selected_label)]
        st.session_state[active_symbol_key] = selected["symbol"]
        st.session_state[active_name_key] = selected["name"]
    elif query.strip():
        compact = query.strip().upper().replace(".SH", "").replace(".SZ", "")
        if us_market and compact:
            symbol = normalize_symbol_for_market(compact, us_market=True)
            st.session_state[active_symbol_key] = symbol
            st.session_state[active_name_key] = symbol
            st.warning(f"美股目录暂未匹配到名称，当前只识别到代码 {symbol}。")
        elif compact.isdigit() and len(compact) == 6:
            symbol = normalize_stock_symbol(compact)
            st.session_state[active_symbol_key] = symbol
            st.session_state[active_name_key] = symbol
            st.warning(f"代码目录暂未匹配到名称，当前只识别到标准代码 {symbol}。建议换股票名称搜索确认。")
        else:
            st.warning("没有匹配到股票，请输入 6 位代码或股票名称关键词。")
    st.caption(f"当前选择：{st.session_state[active_name_key]} ｜ {st.session_state[active_symbol_key]}")
    return st.session_state[active_symbol_key], st.session_state[active_name_key]


@st.cache_data(ttl=900)
def cached_bars(
    provider_name: str,
    tushare_token: str | None,
    fuyao_token: str | None,
    symbol: str,
    start: str,
    end: str,
) -> pd.DataFrame:
    cache = BarCache("data/cache")
    symbol = normalize_symbol_for_market(symbol, provider_name == DataProviderName.US_STOCK.value)
    cached = cache.load(provider_name, symbol, "1d")
    if cached_bars_cover_range(cached, start, end):
        return cached
    try:
        provider = create_resilient_market_data_provider(
            provider_name,
            tushare_token=tushare_token,
            fuyao_token=fuyao_token,
        )
        bars = provider.daily_bars(symbol, start, end)
    except Exception:
        return pd.DataFrame()
    cache.save(provider_name, symbol, "1d", bars)
    return bars


@st.cache_data(ttl=15, show_spinner=False)
def market_overview(fuyao_token: str | None, us_market: bool = False) -> pd.DataFrame:
    if us_market:
        return US_MARKET_OVERVIEW_FALLBACK.copy()
    fallback = MARKET_OVERVIEW_FALLBACK.copy()
    if fuyao_token:
        try:
            overview = ThsFinancialApiProvider(token=fuyao_token).index_snapshot(THS_INDEX_CODES)
            if not overview.empty:
                return overview
        except Exception:
            pass
    try:
        import akshare as ak  # type: ignore[import-not-found]

        raw = ak.stock_zh_index_spot_em()
        if raw.empty:
            return fallback
        name_col = next(col for col in raw.columns if "名称" in col)
        price_col = next(col for col in raw.columns if "最新" in col)
        pct_col = next(col for col in raw.columns if "涨跌幅" in col)
        amount_col = next((col for col in raw.columns if "成交额" in col), None)
        names = list(THS_INDEX_CODES)
        df = raw[raw[name_col].isin(names)].copy()
        if df.empty:
            df = raw.head(4).copy()
        result = pd.DataFrame(
            {
                "名称": df[name_col].astype(str),
                "最新价": pd.to_numeric(df[price_col], errors="coerce"),
                "涨跌幅": pd.to_numeric(df[pct_col], errors="coerce"),
                "成交额": pd.to_numeric(df[amount_col], errors="coerce") / 100_000_000 if amount_col else 0,
            }
        )
        return result.fillna(0)
    except Exception:
        return fallback


def is_chinext_symbol(symbol: str) -> bool:
    code = str(symbol).strip().upper().split(".", maxsplit=1)[0].zfill(6)
    return code.startswith(("300", "301", "302"))


@st.cache_data(ttl=15, show_spinner=False)
def hot_stocks(fuyao_token: str | None = None, us_market: bool = False) -> pd.DataFrame:
    if us_market:
        return US_HOT_STOCKS_FALLBACK.copy()
    if fuyao_token:
        try:
            rows = ThsFinancialApiProvider(token=fuyao_token, timeout=12).market_snapshot_page(limit=100)
            hot_rows = []
            for item in rows:
                symbol = str(item.get("thscode") or item.get("ticker") or "").strip()
                if not is_chinext_symbol(symbol):
                    continue
                name = str(item.get("name") or symbol).strip()
                hot_rows.append(
                    {
                        "代码": symbol,
                        "名称": name,
                        "最新价": float(item.get("last_price") or 0),
                        "涨跌幅": float(item.get("price_change_ratio_pct") or 0),
                        "成交额": float(item.get("turnover") or item.get("amount") or 0) / 100_000_000,
                    }
                )
            if hot_rows:
                return (
                    pd.DataFrame(hot_rows)
                    .sort_values("成交额", ascending=False)
                    .head(20)
                    .reset_index(drop=True)
                )
        except Exception:
            pass
    try:
        import akshare as ak  # type: ignore[import-not-found]

        raw = ak.stock_zh_a_spot_em()
        if raw.empty:
            return HOT_STOCKS_FALLBACK.copy()
        cols = {name: next((col for col in raw.columns if name in col), None) for name in ["代码", "名称", "最新价", "涨跌幅", "成交额"]}
        if any(value is None for value in cols.values()):
            return HOT_STOCKS_FALLBACK.copy()
        df = raw[[cols["代码"], cols["名称"], cols["最新价"], cols["涨跌幅"], cols["成交额"]]].copy()
        df.columns = ["代码", "名称", "最新价", "涨跌幅", "成交额"]
        df = df[df["代码"].astype(str).map(is_chinext_symbol)]
        df["最新价"] = pd.to_numeric(df["最新价"], errors="coerce")
        df["涨跌幅"] = pd.to_numeric(df["涨跌幅"], errors="coerce")
        df["成交额"] = pd.to_numeric(df["成交额"], errors="coerce") / 100_000_000
        return df.dropna().sort_values("成交额", ascending=False).head(20).reset_index(drop=True)
    except Exception:
        return HOT_STOCKS_FALLBACK.copy()


def latest_prices(
    symbols: list[str],
    provider_name: str,
    tushare_token: str | None,
    fuyao_token: str | None,
) -> dict[str, float]:
    prices: dict[str, float] = {}
    us_market = provider_name == DataProviderName.US_STOCK.value
    normalized_symbols = [normalize_symbol_for_market(symbol, us_market) for symbol in symbols]
    if fuyao_token and normalized_symbols and not us_market:
        try:
            data = ThsFinancialApiProvider(token=fuyao_token, timeout=12)._get(
                "/api/a-share/prices/snapshot",
                {"thscodes": ",".join(normalized_symbols)},
            )
            for item in data.get("item", []):
                symbol = str(item.get("thscode") or "").upper()
                price = item.get("last_price")
                if symbol and price not in {None, ""}:
                    prices[symbol] = float(price)
        except Exception:
            prices = {}
    end = date.today()
    start = end - timedelta(days=45)
    for symbol in normalized_symbols:
        if symbol in prices:
            continue
        bars = cached_bars(provider_name, tushare_token, fuyao_token, symbol, start.isoformat(), end.isoformat())
        if not bars.empty:
            prices[symbol] = float(bars.sort_values("trade_date").iloc[-1]["close"])
    return prices


def latest_quote_snapshot(symbols: list[str], fuyao_token: str | None) -> dict[str, dict[str, float]]:
    normalized_symbols = [normalize_stock_symbol(symbol) for symbol in symbols]
    if not fuyao_token or not normalized_symbols:
        return {}
    try:
        data = ThsFinancialApiProvider(token=fuyao_token, timeout=12)._get(
            "/api/a-share/prices/snapshot",
            {"thscodes": ",".join(normalized_symbols)},
        )
    except Exception:
        return {}
    quotes: dict[str, dict[str, float]] = {}
    for item in data.get("item", []):
        symbol = str(item.get("thscode") or "").upper()
        if not symbol:
            continue
        quotes[symbol] = {
            "last_price": float(item.get("last_price") or 0),
            "price_change": float(item.get("price_change") or 0),
            "price_change_ratio_pct": float(item.get("price_change_ratio_pct") or 0),
        }
    return quotes


def format_amount(value: float) -> str:
    return f"{value:,.0f}"


def format_pct(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "-"
    return f"{value:+.2%}"


def dashboard_account_metrics(
    account: Account | None,
    holdings: pd.DataFrame,
    provider_name: str,
    tushare_token: str | None,
    fuyao_token: str | None,
) -> dict[str, str]:
    if account is None or holdings.empty:
        return {
            "总资产": "-",
            "总资产说明": "登录并录入持仓后实时计算",
            "今日收益": "-",
            "今日收益率": "-",
            "累计收益": "-",
            "累计收益率": "-",
            "现金比例": "0.0%",
            "股票仓位": "0.0%",
            "持仓股数": "0",
            "持仓数量说明": "当前持仓总股数",
            "风险评分": "-",
        }
    us_market = provider_name == DataProviderName.US_STOCK.value
    symbols_ = [normalize_symbol_for_market(symbol, us_market) for symbol in holdings["symbol"].astype(str).tolist()]
    quotes = {} if us_market else latest_quote_snapshot(symbols_, fuyao_token)
    prices = {symbol: quote["last_price"] for symbol, quote in quotes.items() if quote.get("last_price")}
    missing_symbols = [symbol for symbol in symbols_ if symbol not in prices]
    if missing_symbols:
        prices.update(latest_prices(missing_symbols, provider_name, tushare_token, fuyao_token))
    summary = portfolio_summary(holdings.assign(symbol=symbols_), prices)
    total_value = float(summary["market_value"].sum()) if not summary.empty else 0.0
    total_cost = float(summary["cost_value"].sum()) if not summary.empty else 0.0
    total_pnl = float(summary["pnl"].sum()) if not summary.empty else 0.0
    today_pnl = 0.0
    today_available = False
    for _, row in holdings.assign(symbol=symbols_).iterrows():
        quote = quotes.get(str(row["symbol"]))
        if quote:
            today_available = True
            today_pnl += float(quote.get("price_change", 0)) * float(row["quantity"])
    total_quantity = int(summary["quantity"].sum()) if not summary.empty else 0
    risk_score = int(summary["risk_score"].max()) if not summary.empty else 0
    pnl_ratio = total_pnl / total_cost if total_cost else None
    today_ratio = today_pnl / total_cost if total_cost and today_available else None
    return {
        "总资产": format_amount(total_value),
        "总资产说明": "实时持仓市值",
        "今日收益": format_amount(today_pnl) if today_available else "-",
        "今日收益率": format_pct(today_ratio),
        "累计收益": format_amount(total_pnl),
        "累计收益率": format_pct(pnl_ratio),
        "现金比例": "0.0%",
        "股票仓位": "100.0%",
        "持仓股数": format_amount(total_quantity),
        "持仓数量说明": "当前持仓总股数，现金录入暂未启用",
        "风险评分": str(risk_score),
    }


def holding_summary_display(summary: pd.DataFrame) -> pd.DataFrame:
    if summary.empty:
        return pd.DataFrame(
            columns=[
                "股票代码",
                "股票名称",
                "成本价",
                "持仓股数",
                "最新价",
                "市值",
                "成本金额",
                "浮动盈亏",
                "盈亏比例",
                "仓位占比",
                "风险评分",
                "止盈价",
                "止损价",
                "备注",
            ]
        )
    df = summary.copy()
    if "lots" not in df.columns:
        df["lots"] = df["quantity"] / 100
    display = pd.DataFrame(
        {
            "股票代码": df["symbol"].astype(str),
            "股票名称": df["name"].astype(str),
            "成本价": df["cost_price"].map(lambda value: f"{float(value):.2f}"),
            "持仓股数": df["quantity"].map(lambda value: f"{int(value):,}"),
            "最新价": df["last_price"].map(lambda value: f"{float(value):.2f}"),
            "市值": df["market_value"].map(lambda value: f"{float(value):,.0f}"),
            "成本金额": df["cost_value"].map(lambda value: f"{float(value):,.0f}"),
            "浮动盈亏": df["pnl"].map(lambda value: f"{float(value):+,.0f}"),
            "盈亏比例": df["pnl_pct"].map(lambda value: "-" if pd.isna(value) else f"{float(value):+.2%}"),
            "仓位占比": df["weight"].map(lambda value: f"{float(value):.2%}"),
            "风险评分": df["risk_score"].map(lambda value: f"{int(value)}"),
            "止盈价": df["take_profit_price"].map(lambda value: "" if pd.isna(value) or value is None else f"{float(value):.2f}"),
            "止损价": df["stop_loss_price"].map(lambda value: "" if pd.isna(value) or value is None else f"{float(value):.2f}"),
            "备注": df.get("note", "").fillna("").astype(str),
        }
    )
    return display


def holdings_dataframe(records) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "id": item.id,
                "account_id": item.account_id,
                "symbol": item.symbol,
                "name": item.name,
                "cost_price": item.cost_price,
                "quantity": item.quantity,
                "lots": item.lots,
                "take_profit_price": item.take_profit_price,
                "stop_loss_price": item.stop_loss_price,
                "note": item.note,
            }
            for item in records
        ]
    )


def draw_kline(bars: pd.DataFrame, symbol: str, theme: dict[str, str], cost_price: float | None = None) -> None:
    df = bars.sort_values("trade_date").copy()
    for window in [5, 10, 20, 60]:
        df[f"MA{window}"] = df["close"].rolling(window).mean()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28], vertical_spacing=0.03)
    fig.add_trace(
        go.Candlestick(
            x=df["trade_date"],
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name=symbol,
        ),
        row=1,
        col=1,
    )
    colors = {"MA5": "#22d3ee", "MA10": "#22c55e", "MA20": "#f59e0b", "MA60": "#fb7185"}
    for name, color in colors.items():
        fig.add_trace(go.Scatter(x=df["trade_date"], y=df[name], mode="lines", name=name, line={"width": 1.5, "color": color}), row=1, col=1)
    if cost_price:
        fig.add_hline(y=cost_price, line_dash="dash", line_color=theme["warning"], annotation_text="持仓成本线", row=1, col=1)
    fig.add_trace(go.Bar(x=df["trade_date"], y=df["volume"], name="成交量", marker_color=theme["accent"]), row=2, col=1)
    fig.update_layout(
        template=theme["template"],
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": theme["text"], "family": "Microsoft YaHei, Arial"},
        height=560,
        margin={"l": 8, "r": 8, "t": 18, "b": 8},
        xaxis_rangeslider_visible=False,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    st.plotly_chart(fig, use_container_width=True)


def current_account(current_store: PortfolioStore) -> Account | None:
    account_id = st.session_state.get("account_id")
    if not account_id:
        return None
    try:
        return current_store.get_account(account_id)
    except LookupError:
        st.session_state.clear()
        return None


def login_panel(current_store: PortfolioStore) -> None:
    account = current_account(current_store)
    if account:
        st.sidebar.caption(f"当前账号：{account.username} / {account.role}")
        if st.sidebar.button("退出登录"):
            st.session_state.clear()
            st.rerun()
        return
    with st.sidebar.expander("登录持仓分析", expanded=False):
        with st.form("login"):
            username = st.text_input("账号")
            password = st.text_input("密码", type="password")
            submitted = st.form_submit_button("登录")
        if submitted:
            authenticated = current_store.authenticate(username, password)
            if authenticated:
                st.session_state.account_id = authenticated.id
                st.session_state.username = authenticated.username
                st.session_state.role = authenticated.role
                st.rerun()
            st.error("账号或密码不正确，或账号已被停用。")


def require_login(account: Account | None) -> bool:
    if account:
        return True
    st.info("这个模块需要登录账号后使用。公开访客可以继续查看首页、K线和策略中心。")
    return False


query_theme = str(st.query_params.get("theme", "")).lower()
default_theme = "白色模式" if query_theme in {"light", "white"} else "黑色模式"
theme_name = st.sidebar.selectbox("界面模式", ["黑色模式", "白色模式"], index=0 if default_theme == "黑色模式" else 1)
theme = THEMES[theme_name]
apply_theme(theme)

server_fuyao_token = (
    os.getenv("FUYAO_TOKEN", "").strip()
    or os.getenv("FUYAO_API_KEY", "").strip()
    or os.getenv("API_KEY", "").strip()
)
server_tushare_token = os.getenv("TUSHARE_TOKEN", "").strip()
data_source_options = [
    DataProviderName.THS_API.value,
    DataProviderName.TUSHARE.value,
    DataProviderName.AKSHARE.value,
    DataProviderName.US_STOCK.value,
    DataProviderName.FIXTURE.value,
]
if server_fuyao_token:
    default_data_source_index = data_source_options.index(DataProviderName.THS_API.value)
elif server_tushare_token:
    default_data_source_index = data_source_options.index(DataProviderName.TUSHARE.value)
else:
    default_data_source_index = data_source_options.index(DataProviderName.AKSHARE.value)
data_source = st.sidebar.selectbox(
    "数据源",
    data_source_options,
    index=default_data_source_index,
    format_func=lambda value: {
        DataProviderName.THS_API.value: "同花顺",
        DataProviderName.TUSHARE.value: "Tushare",
        DataProviderName.AKSHARE.value: "AKShare",
        DataProviderName.US_STOCK.value: "美股",
        DataProviderName.FIXTURE.value: "测试数据",
    }.get(value, value),
)
is_us_market = data_source == DataProviderName.US_STOCK.value
tushare_token = server_tushare_token
fuyao_token = server_fuyao_token

current_store = store()
bootstrap(current_store)
login_panel(current_store)
account = current_account(current_store)

if "workspace" not in st.session_state:
    st.session_state.workspace = "Dashboard"


def set_workspace(page: str) -> None:
    st.session_state.workspace = page


for group, pages in NAV_GROUPS.items():
    st.sidebar.markdown(f'<div class="nav-group">{group}</div>', unsafe_allow_html=True)
    for page in pages:
        st.sidebar.button(
            page,
            key=f"nav-{page}",
            on_click=set_workspace,
            args=(page,),
            type="primary" if st.session_state.workspace == page else "secondary",
        )

workspace = st.session_state.workspace

st.markdown(
    f"""
    <div class="hero-shell">
        <div>
            <h1 class="hero-title">AQuant 量化辅助系统</h1>
            <p class="hero-subtitle">
                TradingView + 聚宽 + Bloomberg Terminal 风格的个人量化研究终端。围绕股票研究、股票筛选、策略管理、回测系统、持仓管理、风险控制和数据可视化分析构建；系统只做辅助分析，不连接真实交易、不自动下单。
            </p>
        </div>
        <div class="pill-row">
            <div class="pill good">金融终端</div>
            <div class="pill">交易中 / 已收盘</div>
            <div class="pill">创业板热点</div>
            <div class="pill">账号权限保留</div>
            <div class="pill warn">辅助不下单</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

holdings = holdings_dataframe(current_store.list_holdings(account.id)) if account else pd.DataFrame()
symbols = [] if holdings.empty else holdings["symbol"].tolist()

if workspace in {"Dashboard", "首页"}:
    overview = market_overview(fuyao_token or None, is_us_market)
    hot = US_HOT_STOCKS_FALLBACK.copy() if is_us_market else HOT_STOCKS_FALLBACK.copy()
    dashboard_metrics = dashboard_account_metrics(account, holdings, data_source, tushare_token or None, fuyao_token or None)
    refresh_left, refresh_mid, refresh_right = st.columns([1, 1, 3])
    live_refresh_enabled = refresh_left.toggle("实时自动刷新", value=True)
    aq_refresh_interval = refresh_mid.selectbox("刷新间隔", [15, 30, 60], index=1)
    if live_refresh_enabled:
        overview = market_overview(fuyao_token or None, is_us_market)
    st.subheader("市场概览")
    if st.button("手动刷新大盘"):
        with st.spinner("正在刷新大盘指数..."):
            market_overview.clear()
            overview = market_overview(fuyao_token or None, is_us_market)
    render_live_market_cards(overview, int(aq_refresh_interval), live_refresh_enabled, theme)
    metric_grid(
        [
            ("总资产", dashboard_metrics["总资产"], dashboard_metrics["总资产说明"], ""),
            ("今日收益", dashboard_metrics["今日收益"], dashboard_metrics["今日收益率"], "good"),
            ("累计收益", dashboard_metrics["累计收益"], dashboard_metrics["累计收益率"], "good"),
            ("现金比例", dashboard_metrics["现金比例"], f"股票仓位 {dashboard_metrics['股票仓位']}", ""),
        ]
    )
    metric_grid(
        [
            ("持仓股数", dashboard_metrics["持仓股数"], dashboard_metrics["持仓数量说明"], ""),
            ("策略数量", ACCOUNT_METRICS["策略数量"], "均线、动量、低估值、ETF轮动", ""),
            ("风险评分", dashboard_metrics["风险评分"], "仓位集中度与回撤综合", "warn"),
            ("市场状态", "已收盘", "交易中 / 已收盘 自动预留", ""),
        ]
    )
    show_dashboard_charts = st.toggle(
        "显示分析图表",
        value=False,
        help="手机优先：默认关闭重图表，减少首屏等待。需要看净值曲线、资产配置和风险仪表时再打开。",
    )
    if show_dashboard_charts:
        equity = mock_equity_curve()
        left, right = st.columns([1.45, 0.9])
        with left:
            terminal_line_chart(equity, "trade_date", ["账户净值", "沪深300", "超额收益"], "账户净值曲线")
        with right:
            terminal_pie_chart(ASSET_ALLOCATION, "资产", "比例", "资产配置")
        left, right = st.columns([1, 1])
        with left:
            terminal_bar_chart(STRATEGY_CONTRIBUTION, "策略", "收益贡献", "策略收益贡献")
        with right:
            st.subheader("风险概览")
            risk_gauge(68)
    else:
        st.caption("手机优先：首屏只加载核心行情和表格，分析图表按需打开。")
    left, right = st.columns([1.15, 1])
    with left:
        st.subheader("美股热门涨跌" if is_us_market else "创业板热门涨跌")
        if st.button("手动刷新美股" if is_us_market else "手动刷新创业板"):
            with st.spinner("正在刷新美股热门股票..." if is_us_market else "正在刷新创业板热门股票..."):
                hot = hot_stocks(fuyao_token or None, is_us_market)
        st.dataframe(hot, use_container_width=True, hide_index=True)
    with right:
        st.subheader("今日策略信号")
        st.dataframe(
            pd.DataFrame(
                [
                    {"股票": "300750.SZ", "策略": "动量策略", "触发条件": "20日动量强 + 温和放量", "价格": 189.2, "时间": "09:45"},
                    {"股票": "002594.SZ", "策略": "均线策略", "触发条件": "MA5 上穿 MA20", "价格": 241.3, "时间": "10:20"},
                    {"股票": "601318.SH", "策略": "红利策略", "触发条件": "低估值 + 低波动", "价格": 45.8, "时间": "13:30"},
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

elif workspace in {"数据中心", "K线"}:
    st.subheader("数据中心")
    st.caption("股票详情页参考 TradingView / 东方财富 / 同花顺：行情、K线、技术指标、财务趋势、资金流、新闻公告与策略信号集中展示。")
    default_symbol = symbols[0] if symbols else ("AAPL" if is_us_market else "000001.SZ")
    top_left, top_right = st.columns([1.2, 0.8])
    with top_left:
        symbol, selected_stock_name = stock_search_box(
            "候选股票",
            "data-center-stock",
            default_symbol,
            fuyao_token or None,
            tushare_token or None,
            is_us_market,
        )
    days = top_right.slider("K线天数", 60, 720, 120, step=30)
    end = date.today()
    start = end - timedelta(days=days)
    with st.spinner(f"正在加载 {selected_stock_name} 的K线..."):
        bars = cached_bars(data_source, tushare_token or None, fuyao_token or None, symbol, start.isoformat(), end.isoformat())
    cost = None
    if not holdings.empty and symbol in set(holdings["symbol"]):
        cost = float(holdings.loc[holdings["symbol"] == symbol, "cost_price"].iloc[0])
    display_name = selected_stock_name
    if not holdings.empty and symbol in set(holdings["symbol"]):
        display_name = str(holdings.loc[holdings["symbol"] == symbol, "name"].iloc[0])
    show_stock_info_panel(bars, symbol, display_name)
    tab_k, tab_fin, tab_flow, tab_news = st.tabs(["专业K线图", "财务分析模块", "资金流模块", "新闻/公告/研报时间轴"])
    with tab_k:
        draw_kline(bars, symbol, theme, cost)
        st.caption("技术指标预留：日线 / 周线 / 月线 / 5分钟 / 15分钟 / 60分钟，MA5、MA10、MA20、MA60、MACD、RSI、BOLL、成交量。")
    with tab_fin:
        fin = pd.DataFrame(
            {
                "year": ["2021", "2022", "2023", "2024", "2025"],
                "营业收入": [320, 388, 465, 530, 612],
                "净利润": [42, 48, 57, 63, 78],
                "ROE": [10.2, 11.4, 12.1, 13.3, 14.8],
                "PE历史分位": [35, 42, 39, 33, 28],
                "PB历史分位": [48, 51, 44, 37, 31],
            }
        )
        left, right = st.columns(2)
        with left:
            terminal_line_chart(fin, "year", ["营业收入", "净利润"], "营业收入趋势图 / 净利润趋势图")
        with right:
            terminal_line_chart(fin, "year", ["ROE", "PE历史分位", "PB历史分位"], "ROE趋势图 / PE历史分位图 / PB历史分位图")
    with tab_flow:
        flow = pd.DataFrame(
            {
                "trade_date": pd.date_range(end=date.today(), periods=30, freq="B").date,
                "主力资金流入": [((i % 9) - 4) * 1200 for i in range(30)],
                "大单资金流入": [((i % 7) - 3) * 800 for i in range(30)],
                "超大单流入": [((i % 5) - 2) * 620 for i in range(30)],
            }
        )
        terminal_line_chart(flow, "trade_date", ["主力资金流入", "大单资金流入", "超大单流入"], "主力资金流入图 / 大单资金流入图 / 超大单流入图")
    with tab_news:
        st.dataframe(
            pd.DataFrame(
                [
                    {"时间": "09:20", "类型": "新闻时间轴", "标题": "行业景气度改善，机构上调盈利预期"},
                    {"时间": "11:45", "类型": "公告时间轴", "标题": "发布季度经营数据，收入保持增长"},
                    {"时间": "15:30", "类型": "研报时间轴", "标题": "券商维持买入评级，关注估值修复"},
                    {"时间": "16:10", "类型": "策略模块", "标题": "策略信号记录 / 历史命中记录 / 观察池状态 已预留"},
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

elif workspace == "策略中心":
    st.subheader("策略中心")
    st.caption("策略类型：均线策略、动量策略、红利策略、低估值策略、ETF轮动策略、自定义策略。所有策略只输出研究信号和风险提示，不会触发真实交易。")
    st.subheader("策略应用工作台")
    st.caption("选择要使用的策略，搜索股票，调整参数后运行。结果会给出策略信号解释、建议动作和风险提示。")
    strategy_names = [item["name"] for item in STRATEGIES]
    work_left, work_right = st.columns([1.15, 0.85])
    with work_left:
        selected_strategy = st.selectbox("选择要使用的策略", strategy_names, key="strategy-workbench-name")
        work_symbol, work_stock_name = stock_search_box(
            "策略应用股票",
            "strategy-workbench-stock",
            symbols[0] if symbols else ("AAPL" if is_us_market else "300750.SZ"),
            fuyao_token or None,
            tushare_token or None,
            is_us_market,
        )
        strategy_days = st.slider("策略回看天数", 90, 720, 180, step=30, key="strategy-workbench-days")
    with work_right:
        target_weight_pct = st.slider("目标仓位(%)", 1, 30, 10, key="strategy-target-weight")
        strategy_params: dict[str, float | int] = {"target_weight_pct": target_weight_pct}
        if selected_strategy == "双均线趋势策略":
            strategy_params["short_window"] = st.number_input("短均线天数", min_value=3, max_value=30, value=5, step=1)
            strategy_params["long_window"] = st.number_input("长均线天数", min_value=10, max_value=120, value=20, step=1)
        elif selected_strategy == "突破策略":
            strategy_params["lookback"] = st.number_input("突破回看天数", min_value=10, max_value=120, value=20, step=1)
        elif selected_strategy == "RSI 反转策略":
            strategy_params["window"] = st.number_input("RSI周期", min_value=6, max_value=40, value=14, step=1)
            strategy_params["oversold"] = st.number_input("超卖阈值", min_value=10, max_value=45, value=30, step=1)
            strategy_params["overbought"] = st.number_input("超买阈值", min_value=55, max_value=90, value=70, step=1)
        elif selected_strategy == "放量趋势策略":
            strategy_params["price_window"] = st.number_input("价格均线天数", min_value=3, max_value=30, value=5, step=1)
            strategy_params["volume_window"] = st.number_input("成交量均线天数", min_value=5, max_value=60, value=10, step=1)
            strategy_params["volume_multiplier"] = st.number_input("放量倍数", min_value=1.1, max_value=5.0, value=1.6, step=0.1)

    if st.button("运行策略应用", type="primary"):
        end = date.today()
        start = end - timedelta(days=int(strategy_days))
        with st.spinner(f"正在用 {selected_strategy} 分析 {work_stock_name}..."):
            bars = cached_bars(
                data_source,
                tushare_token or None,
                fuyao_token or None,
                work_symbol,
                start.isoformat(),
                end.isoformat(),
            )
            strategy = strategy_factory(selected_strategy, strategy_params)
            result = apply_strategy_to_symbol(strategy, bars, work_symbol, work_stock_name)
        st.dataframe(strategy_result_frame([result]), use_container_width=True, hide_index=True)
        st.info(f"{result['建议动作']}：{result['策略信号解释']}")

    st.divider()
    strategy_cards()
    show_strategy_charts = st.toggle(
        "显示策略图表",
        value=False,
        help="默认关闭策略图表，手机打开更快。需要看收益、回撤和热力图时再打开。",
    )
    if show_strategy_charts:
        st.subheader("策略可视化")
        equity = mock_equity_curve(120)
        left, right = st.columns(2)
        with left:
            terminal_line_chart(equity, "trade_date", ["账户净值", "沪深300"], "收益曲线 / 基准对比")
        with right:
            dd = equity.copy()
            dd["回撤曲线"] = (dd["账户净值"] / dd["账户净值"].cummax() - 1) * 100
            terminal_line_chart(dd, "trade_date", ["回撤曲线"], "回撤曲线")
        left, right = st.columns(2)
        with left:
            monthly_heatmap()
        with right:
            terminal_bar_chart(
                pd.DataFrame(
                    [
                        {"年度": "2022", "年度收益": -8.2},
                        {"年度": "2023", "年度收益": 12.4},
                        {"年度": "2024", "年度收益": 18.1},
                        {"年度": "2025", "年度收益": 9.7},
                        {"年度": "2026", "年度收益": 6.2},
                    ]
                ),
                "年度",
                "年度收益",
                "年度收益图 / 胜率分析图 / 盈亏分布图",
            )
    st.divider()
    st.subheader("策略扫描")
    st.caption("逐个搜索股票名称或代码，点搜索后选择候选；未搜索时不展开候选列表。")
    scan_defaults = ["AAPL", "NVDA", "MSFT"] if is_us_market else ["000001.SZ", "600519.SH", "300750.SZ"]
    scan_symbols: list[str] = []
    for index, default_symbol in enumerate(scan_defaults):
        symbol, selected_stock_name = stock_search_box(
            f"扫描股票 {index + 1}",
            f"strategy-scan-stock-{index}",
            default_symbol,
            fuyao_token or None,
            tushare_token or None,
            is_us_market,
        )
        if symbol not in scan_symbols:
            scan_symbols.append(symbol)
    if st.button("运行公开扫描"):
        end = date.today()
        start = end - timedelta(days=180)
        bars_by_symbol = {}
        failed_symbols: list[str] = []
        for symbol in scan_symbols:
            bars = cached_bars(data_source, tushare_token or None, fuyao_token or None, symbol, start.isoformat(), end.isoformat())
            if bars.empty:
                failed_symbols.append(symbol)
            else:
                bars_by_symbol[symbol] = bars
        scanner = DailyScanner(
            [
                MovingAverageStrategy(short_window=5, long_window=20, target_weight=0.12),
                BreakoutStrategy(lookback=20, target_weight=0.12),
                RSIStrategy(window=14, target_weight=0.08),
                VolumeTrendStrategy(price_window=5, volume_window=10, target_weight=0.1),
            ]
        )
        results = scanner.scan(bars_by_symbol)
        if failed_symbols:
            st.warning(f"数据源失败，以下股票没有真实日K数据：{', '.join(failed_symbols)}")
        if results:
            st.caption("策略扫描基于真实日K数据计算，不使用模拟行情。")
            st.dataframe(scan_results_frame(results), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有触发策略信号。")

elif workspace in {"股票筛选器", "选股回测"}:
    st.subheader("股票筛选器")
    st.caption("参考同花顺问财、Finviz、聚宽：支持技术面筛选、基本面筛选、资金面筛选、行业筛选、概念筛选，并预留 AND / OR 条件组合与条件模板保存。")
    left, mid, right = st.columns(3)
    left.selectbox("技术面筛选", ["趋势多头", "突破近60日高点", "温和放量", "RSI健康"])
    mid.selectbox("基本面筛选", ["PE低于行业中位数", "ROE大于10%", "PB历史低位", "营收增长"])
    right.selectbox("资金面筛选", ["主力净流入", "大单流入", "成交额放大", "换手率活跃"])
    st.caption("条件组合：AND / OR；条件模板保存；行业筛选；概念筛选。")
    default_pool = ["AAPL", "NVDA", "MSFT", "TSLA", "AMZN", "GOOGL"] if is_us_market else ["300750.SZ", "002594.SZ", "601318.SH", "600519.SH", "000858.SZ", "000001.SZ"]
    if account:
        watchlist_symbols = [item.symbol for item in current_store.list_watchlist(account.id)]
        if watchlist_symbols:
            default_pool = watchlist_symbols[:6]
    col1, col2, col3 = st.columns([2, 1, 1])
    selected_symbols: list[str] = []
    with col1:
        st.caption("逐个搜索股票代码或名称，像搜索引擎一样从候选框里选择。")
        for index in range(6):
            fallback_universe = US_STOCK_UNIVERSE if is_us_market else STOCK_UNIVERSE
            default_symbol = default_pool[index] if index < len(default_pool) else fallback_universe[index % len(fallback_universe)]["symbol"]
            symbol, selected_stock_name = stock_search_box(
                f"候选股票 {index + 1}",
                f"screener-stock-{index}",
                default_symbol,
                fuyao_token or None,
                tushare_token or None,
                is_us_market,
            )
            if symbol not in selected_symbols:
                selected_symbols.append(symbol)
    lookback_days = col2.slider("评分/回测天数", 90, 720, 240, step=30)
    top_n = col3.number_input("入选数量 Top N", min_value=1, max_value=12, value=5, step=1)
    symbols_to_rank = selected_symbols

    if st.button("运行选股 + 回测"):
        if not symbols_to_rank:
            st.warning("请先输入股票池。")
        else:
            end = date.today()
            start = end - timedelta(days=lookback_days)
            progress = st.progress(0, text="正在获取K线并计算评分...")
            bars_by_symbol: dict[str, pd.DataFrame] = {}
            for index, symbol in enumerate(symbols_to_rank, start=1):
                bars_by_symbol[symbol] = cached_bars(
                    data_source,
                    tushare_token or None,
                    fuyao_token or None,
                    symbol,
                    start.isoformat(),
                    end.isoformat(),
                )
                progress.progress(index / len(symbols_to_rank), text=f"正在分析 {symbol}")
            progress.empty()

            ranked = rank_stock_candidates(bars_by_symbol, top_n=int(top_n))
            if ranked.empty:
                st.info("当前股票池没有足够数据可以评分。")
            else:
                selected = ranked["symbol"].tolist()
                result = backtest_top_selection(bars_by_symbol, selected)
                metrics = result.metrics
                metric_grid(
                    [
                        ("入选股票", str(len(selected)), "等权组合研究池", ""),
                        ("组合收益", f"{metrics['total_return']:.2%}", "区间回测收益", "good" if metrics["total_return"] >= 0 else "warn"),
                        ("最大回撤", f"{metrics['max_drawdown']:.2%}", "越接近 0 回撤越小", "warn" if metrics["max_drawdown"] < -0.15 else ""),
                        ("夏普比率", f"{metrics['sharpe']:.2f}", "收益波动性参考", "good" if metrics["sharpe"] > 1 else ""),
                    ]
                )
                st.subheader("筛选结果展示 / 候选股评分")
                display = ranked.rename(
                    columns={
                        "symbol": "代码",
                        "score": "综合分",
                        "latest_close": "最新价",
                        "momentum_20d": "20日动量",
                        "drawdown": "近60日回撤",
                        "rsi": "RSI",
                        "reasons": "入选理由",
                        "risk_tags": "风险标签",
                    }
                )
                st.dataframe(display, use_container_width=True, hide_index=True)
                left, mid, right = st.columns(3)
                with left:
                    terminal_pie_chart(SCREENING_DISTRIBUTION, "行业", "数量", "行业分布图")
                with mid:
                    terminal_bar_chart(SCREENING_DISTRIBUTION, "行业", "PE", "PE分布图 / 市值分布柱状图")
                with right:
                    fig = go.Figure(
                        go.Scatter(
                            x=SCREENING_DISTRIBUTION["PE"],
                            y=SCREENING_DISTRIBUTION["ROE"],
                            mode="markers+text",
                            text=SCREENING_DISTRIBUTION["行业"],
                            textposition="top center",
                            marker={"size": SCREENING_DISTRIBUTION["数量"] * 2, "color": theme["accent"]},
                            name="PE vs ROE",
                        )
                    )
                    fig.update_layout(
                        title="PE vs ROE 散点图",
                        template=theme["template"],
                        height=320,
                        margin={"l": 8, "r": 8, "t": 42, "b": 8},
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                        font={"color": theme["text"], "family": "Inter, Microsoft YaHei, Arial"},
                    )
                    st.plotly_chart(fig, use_container_width=True)
                st.subheader("Top N 等权组合回测")
                if result.equity_curve.empty:
                    st.info("回测曲线暂无数据。")
                else:
                    fig = go.Figure(
                        go.Scatter(
                            x=result.equity_curve["trade_date"],
                            y=result.equity_curve["equity"],
                            mode="lines",
                            name="选股组合权益",
                            line={"color": theme["accent"], "width": 2.2},
                        )
                    )
                    fig.update_layout(
                        template=theme["template"],
                        height=390,
                        margin={"l": 8, "r": 8, "t": 20, "b": 8},
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                        font={"color": theme["text"], "family": "Microsoft YaHei, Arial"},
                    )
                    st.plotly_chart(fig, use_container_width=True)
                with st.expander("策略逻辑说明", expanded=False):
                    st.markdown(
                        """
                        - 趋势：MA5、MA20、MA60 多头排列加分，均线偏弱扣分。
                        - 动量：20日涨幅强的股票加分，短线走弱扣分。
                        - 突破：接近或突破近阶段高点加分。
                        - 量能：温和放量加分，极端放量标记为过热。
                        - 风险：RSI 过热、回撤过深、量能不足会降低评分或增加风险标签。
                        """
                    )

elif workspace == "回测系统":
    st.subheader("回测系统")
    st.caption("专业机构级别展示：总收益率、年化收益率、基准收益率、超额收益、最大回撤、夏普比率、胜率、盈亏比、交易次数、平均持仓天数。")
    metric_grid(
        [
            ("总收益率", "42.8%", "策略区间表现", "good"),
            ("年化收益率", "18.6%", "年化口径", "good"),
            ("基准收益率", "11.4%", "沪深300", ""),
            ("超额收益", "+31.4%", "账户净值 - 基准", "good"),
        ]
    )
    metric_grid(
        [
            ("最大回撤", "-9.8%", "回撤控制", "warn"),
            ("夏普比率", "1.72", "风险调整收益", "good"),
            ("胜率", "57.4%", "交易胜率", ""),
            ("盈亏比", "1.86", "平均盈利 / 平均亏损", ""),
        ]
    )
    equity = mock_equity_curve(220)
    equity["回撤曲线"] = (equity["账户净值"] / equity["账户净值"].cummax() - 1) * 100
    equity["超额收益曲线"] = equity["账户净值"] - equity["沪深300"]
    left, right = st.columns(2)
    with left:
        terminal_line_chart(equity, "trade_date", ["账户净值", "沪深300"], "净值曲线 / 基准对比曲线")
    with right:
        terminal_line_chart(equity, "trade_date", ["超额收益曲线", "回撤曲线"], "超额收益曲线 / 回撤曲线")
    left, right = st.columns(2)
    with left:
        monthly_heatmap("回测系统：月度收益热力图")
    with right:
        terminal_bar_chart(
            pd.DataFrame(
                [
                    {"行业": "新能源", "收益": 8.2},
                    {"行业": "半导体", "收益": -2.1},
                    {"行业": "医药", "收益": 4.8},
                    {"行业": "金融", "收益": 3.6},
                    {"行业": "ETF", "收益": 5.9},
                ]
            ),
            "行业",
            "收益",
            "行业配置变化图 / 交易分布图 / 收益分布图",
        )
    st.subheader("交易时间轴")
    st.dataframe(
        pd.DataFrame(
            [
                {"日期": "2026-01-08", "股票": "300750.SZ", "动作": "买入", "原因": "动量策略触发", "持仓天数": 18},
                {"日期": "2026-02-14", "股票": "601318.SH", "动作": "买入", "原因": "红利策略触发", "持仓天数": 42},
                {"日期": "2026-03-20", "股票": "002594.SZ", "动作": "卖出", "原因": "跌破风控线", "持仓天数": 21},
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )

elif workspace in {"持仓管理", "持仓分析"}:
    if require_login(account):
        with st.spinner("正在更新持仓价格与风险评分..."):
            prices = latest_prices(symbols, data_source, tushare_token or None, fuyao_token or None) if symbols else {}
            summary = portfolio_summary(holdings, prices)
            alerts = build_alerts(summary)
        total_value = float(summary["market_value"].sum()) if not summary.empty else 0.0
        total_cost = float((summary["cost_price"] * summary["quantity"]).sum()) if not summary.empty else 0.0
        total_pnl = total_value - total_cost
        pnl_pct = total_pnl / total_cost if total_cost else 0.0
        max_risk = int(summary["risk_score"].max()) if not summary.empty else 0
        metric_grid(
            [
                ("持仓市值", f"{total_value:,.0f}", f"成本 {total_cost:,.0f}", ""),
                ("浮动盈亏", f"{total_pnl:,.0f}", f"{pnl_pct:.2%}", "good" if total_pnl >= 0 else "warn"),
                ("风险评分", str(max_risk), "70 以上需要复盘", "warn" if max_risk >= 70 else ""),
                ("提醒数量", str(len(alerts)), "止盈止损与集中度提醒", "warn" if alerts else ""),
            ]
        )
        left, right = st.columns([1.35, 1])
        with left:
            st.subheader("录入或更新持仓")
            holding_symbol, holding_name = stock_auto_match_box(
                "股票代码或名称",
                "holding-stock",
                symbols[0] if symbols else ("AAPL" if is_us_market else "000001.SZ"),
                fuyao_token or None,
                tushare_token or None,
                is_us_market,
            )
            with st.form("holding_form"):
                col1, col2, col3 = st.columns(3)
                col1.text_input("股票代码", value=holding_symbol, disabled=True)
                col2.text_input("股票名称", value=holding_name, disabled=True)
                cost_price = col3.number_input("成本价", min_value=0.01, value=10.0, step=0.01)
                col4, col5, col6 = st.columns(3)
                share_quantity = col4.number_input("股数", min_value=1, value=100, step=100)
                take_profit = col5.number_input("止盈价", min_value=0.0, value=0.0, step=0.01)
                stop_loss = col6.number_input("止损价", min_value=0.0, value=0.0, step=0.01)
                note = st.text_input("备注", "")
                if st.form_submit_button("保存持仓"):
                    current_store.upsert_holding(
                        account.id,
                        holding_symbol,
                        holding_name,
                        cost_price,
                        quantity=share_quantity,
                        take_profit_price=take_profit or None,
                        stop_loss_price=stop_loss or None,
                        note=note,
                    )
                    st.success("持仓已保存。")
                    holdings = holdings_dataframe(current_store.list_holdings(account.id))
                    symbols = [] if holdings.empty else holdings["symbol"].tolist()
                    prices = latest_prices(symbols, data_source, tushare_token or None, fuyao_token or None) if symbols else {}
                    summary = portfolio_summary(holdings, prices)
                    alerts = build_alerts(summary)
                    total_value = float(summary["market_value"].sum()) if not summary.empty else 0.0
                    total_cost = float((summary["cost_price"] * summary["quantity"]).sum()) if not summary.empty else 0.0
                    total_pnl = total_value - total_cost
                    pnl_pct = total_pnl / total_cost if total_cost else 0.0
                    max_risk = int(summary["risk_score"].max()) if not summary.empty else 0
        with right:
            st.subheader("止盈止损提醒")
            if not alerts:
                st.success("当前没有触发提醒。")
            for alert in alerts:
                st.warning(f"{alert.level}｜{alert.symbol}｜{alert.message}")
        st.subheader("持仓管理 / 当前持仓 / 历史交易 / 收益分析 / 资金分析")
        st.caption("持仓现价优先使用同花顺实时 snapshot；没有实时行情时才回退到日 K 最新收盘价。盈亏、市值、仓位和风险评分按当前表格数据实时计算。")
        st.dataframe(holding_summary_display(summary), use_container_width=True, hide_index=True)

        st.subheader("持仓策略分析")
        st.caption("同一只持仓同时给出保守和进攻两套建议；只做辅助分析，不自动下单。")
        strategy_advice = holding_strategy_advice(summary)
        if strategy_advice.empty:
            st.info("录入持仓后，系统会生成持仓策略建议。")
        else:
            st.dataframe(strategy_advice, use_container_width=True, hide_index=True)

        st.subheader("盈亏曲线")
        curve = current_store.equity_curve(account.id)
        if curve.empty and total_value:
            current_store.save_equity_snapshot(account.id, date.today().isoformat(), total_value)
            curve = current_store.equity_curve(account.id)
        if curve.empty:
            st.info("录入持仓后，系统会开始保存权益快照。")
        else:
            fig = go.Figure(go.Scatter(x=curve["trade_date"], y=curve["equity"], mode="lines+markers", name="账户权益"))
            fig.update_layout(template=theme["template"], height=340, margin={"l": 8, "r": 8, "t": 20, "b": 8})
            st.plotly_chart(fig, use_container_width=True)
        left, mid, right = st.columns(3)
        holding_mock = pd.DataFrame(
            [
                {"分类": "新能源", "占比": 32, "盈亏贡献": 12600},
                {"分类": "金融", "占比": 18, "盈亏贡献": 4200},
                {"分类": "消费", "占比": 16, "盈亏贡献": -1800},
                {"分类": "ETF", "占比": 8, "盈亏贡献": 3100},
                {"分类": "现金", "占比": 26, "盈亏贡献": 0},
            ]
        )
        with left:
            terminal_pie_chart(holding_mock, "分类", "占比", "行业分布图 / 仓位占比图")
        with mid:
            terminal_bar_chart(holding_mock, "分类", "盈亏贡献", "盈亏贡献图")
        with right:
            terminal_bar_chart(holding_mock, "分类", "占比", "持仓市值变化图 / 仓位分布图")

elif workspace == "风险控制":
    st.subheader("风险控制中心")
    st.caption("独立风控模块：风险评分、当前回撤、当前仓位、行业集中度、单票集中度、账户波动率、风险事件时间轴。")
    metric_grid(
        [
            ("风险评分", "68", "综合风险仪表盘", "warn"),
            ("当前回撤", "-6.4%", "低于警戒线 -10%", ""),
            ("当前仓位", "73.2%", "股票仓位偏高", "warn"),
            ("账户波动率", "18.1%", "近60日年化", ""),
        ]
    )
    left, right = st.columns([0.85, 1.15])
    with left:
        risk_gauge(68)
    with right:
        risk_df = pd.DataFrame(
            [
                {"风险项": "行业集中度", "数值": 32},
                {"风险项": "单票集中度", "数值": 11},
                {"风险项": "现金缓冲", "数值": 18},
                {"风险项": "前十大持仓", "数值": 76},
            ]
        )
        terminal_bar_chart(risk_df, "风险项", "数值", "仓位结构图 / 行业风险分布图 / 前十大持仓图")
    equity = mock_equity_curve(160)
    equity["回撤曲线"] = (equity["账户净值"] / equity["账户净值"].cummax() - 1) * 100
    terminal_line_chart(equity, "trade_date", ["回撤曲线"], "回撤曲线")
    st.subheader("风险事件时间轴")
    st.dataframe(RISK_EVENTS, use_container_width=True, hide_index=True)

elif workspace in {"观察池", "自选股"}:
    if require_login(account):
        st.subheader("观察池")
        st.caption("分类：我的自选、策略候选池、强势股池、低估值池、红利股池、ETF池、黑名单；支持添加股票、删除股票、备注、标签管理。")
        cols = st.columns(len(WATCHLIST_BUCKETS))
        for col, bucket in zip(cols, WATCHLIST_BUCKETS):
            col.metric(bucket, str({"我的自选": 8, "策略候选池": 12, "强势股池": 6, "低估值池": 10, "红利股池": 5, "ETF池": 4, "黑名单": 2}.get(bucket, 0)))
        with st.form("watchlist_form"):
            col1, col2, col3 = st.columns(3)
            symbol = normalize_symbol_for_market(col1.text_input("代码", "AAPL" if is_us_market else "600519.SH"), is_us_market)
            name = col2.text_input("名称", "贵州茅台")
            tag = col3.text_input("标签", "核心观察")
            if st.form_submit_button("加入自选"):
                current_store.add_watchlist_item(account.id, symbol, name, tag)
                st.success("已加入自选。")
                st.rerun()
        watchlist = pd.DataFrame([item.__dict__ for item in current_store.list_watchlist(account.id)])
        st.subheader("当前自选列表")
        if watchlist.empty:
            st.info("当前账号还没有自选股。")
        else:
            st.dataframe(watchlist, use_container_width=True, hide_index=True)
        left, mid, right = st.columns(3)
        with left:
            terminal_pie_chart(SCREENING_DISTRIBUTION, "行业", "数量", "行业分布")
        with mid:
            terminal_bar_chart(
                pd.DataFrame(
                    [
                        {"股票": "300750", "涨跌幅": 4.8},
                        {"股票": "002594", "涨跌幅": 3.4},
                        {"股票": "601318", "涨跌幅": 1.2},
                        {"股票": "000858", "涨跌幅": -1.6},
                    ]
                ),
                "股票",
                "涨跌幅",
                "涨跌幅排行",
            )
        with right:
            terminal_bar_chart(SCREENING_DISTRIBUTION, "行业", "PE", "估值分布 / 走势迷你图")

elif workspace == "交易日记":
    if require_login(account):
        st.subheader("交易日记")
        with st.form("journal_form"):
            symbol = normalize_symbol_for_market(st.text_input("关联股票", value=symbols[0] if symbols else ("AAPL" if is_us_market else "000001.SZ")), is_us_market)
            title = st.text_input("标题", "今日复盘")
            content = st.text_area("内容", "记录买入理由、风险点、执行纪律和复盘结论。")
            if st.form_submit_button("保存日记"):
                current_store.add_journal_entry(account.id, symbol, title, content)
                st.success("日记已保存。")
                st.rerun()
        st.subheader("日记列表")
        journal = pd.DataFrame([entry.__dict__ for entry in current_store.list_journal(account.id)])
        if journal.empty:
            st.info("当前账号还没有交易日记。")
        else:
            st.dataframe(journal, use_container_width=True, hide_index=True)

elif workspace in {"设置中心", "管理后台"}:
    if require_login(account):
        if account.role != "admin":
            st.error("只有管理员可以进入设置中心 / 管理员后台。")
            st.stop()
        st.subheader("设置中心 / 管理员后台 / 开通账号")
        with st.form("create_account"):
            col1, col2, col3 = st.columns(3)
            username = col1.text_input("新账号")
            password = col2.text_input("初始密码", type="password")
            role = col3.selectbox("角色", ["user", "admin"])
            if st.form_submit_button("创建账号"):
                try:
                    current_store.create_account(account.id, username, password, role=role)
                    st.success("账号已创建。")
                    st.rerun()
                except Exception as exc:
                    st.error(f"创建失败：{exc}")
        st.subheader("账号列表")
        accounts = current_store.list_accounts()
        st.dataframe(pd.DataFrame([item.__dict__ for item in accounts]), use_container_width=True, hide_index=True)
        st.subheader("账号安全")
        account_options = {f"{item.username}｜{item.role}｜ID {item.id}": item.id for item in accounts}
        with st.form("account_security"):
            selected = st.selectbox("选择账号", list(account_options.keys()))
            new_password = st.text_input("重置密码", type="password")
            is_active = st.checkbox("账号启用", value=True)
            submitted = st.form_submit_button("更新账号")
            if submitted:
                target_id = account_options[selected]
                if new_password:
                    current_store.reset_password(account.id, target_id, new_password)
                current_store.set_account_active(account.id, target_id, is_active)
                st.success("账号安全设置已更新。")
                st.rerun()
        st.caption("系统不开放个人注册，所有账号都必须由管理员在这里开通。")
