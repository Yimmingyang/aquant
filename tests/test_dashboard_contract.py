from pathlib import Path


def test_dashboard_exposes_public_market_and_login_gated_portfolio_features():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "AQuant 量化辅助系统",
        "黑色模式",
        "白色模式",
        "数据源",
        "公开看盘",
        "登录功能",
        "首页",
        "K线",
        "股票信息",
        "最新交易日",
        "区间高低",
        "策略中心",
        "持仓分析",
        "自选股",
        "交易日记",
        "管理后台",
        "实时大盘",
        "创业板热门涨跌",
        "所有人都能看",
        "这个模块需要登录账号后使用",
        "default_data_source_index",
        "server_tushare_token",
        "server_fuyao_token",
        "手动刷新大盘",
        "手动刷新创业板",
        "实时自动刷新",
        "aq_refresh_interval",
        "render_live_market_cards",
        "/api/market-overview",
        "components.html",
        "THS_INDEX_CODES",
        "ThsFinancialApiProvider",
        "不连接真实交易、不自动下单",
        "账号安全",
        "重置密码",
        "@media (max-width: 760px)",
        "st.query_params",
        "Dashboard",
        "DataProviderName.THS_API.value",
        "DataProviderName.US_STOCK.value",
        "美股",
        "US_STOCK_UNIVERSE",
        "is_us_market",
        "normalize_symbol_for_market",
        "market_overview(fuyao_token or None, is_us_market)",
        "STOCK_UNIVERSE",
        "stock_universe_catalog",
        "stock_search_box",
        "stock_search_candidates",
        "selected_stock_name",
        "未找到匹配股票",
        "候选列表",
        "active_symbol",
        "search-triggered",
        "search-button-spacer",
        "搜索",
        "候选股票 {index + 1}",
        "股票搜索",
        "数据中心",
        "股票筛选器",
        "回测系统",
        "持仓管理",
        "风险控制",
        "观察池",
        "设置中心",
        "账户净值曲线",
        "资产配置",
        "策略收益贡献",
        "风险概览",
    ]

    for text in expected_copy:
        assert text in source

    assert "Trading Mode" not in source
    assert "st.sidebar.radio" not in source
    assert 'value=os.getenv("TUSHARE_TOKEN"' not in source
    assert 'value=os.getenv("FUYAO_TOKEN"' not in source
    assert 'value=os.getenv("FUYAO_API_KEY"' not in source
    assert 'value=os.getenv("API_KEY"' not in source
    assert "Tushare Token" not in source
    assert "custom_tushare_token" not in source
    assert "前端不显示 API Key" not in source
    assert "前端不显示 token" not in source
    assert 'os.getenv("FUYAO_TOKEN", "").strip()' in source
    assert 'os.getenv("FUYAO_API_KEY", "").strip()' in source
    assert 'os.getenv("API_KEY", "").strip()' in source
    assert "hot = US_HOT_STOCKS_FALLBACK.copy() if is_us_market else HOT_STOCKS_FALLBACK.copy()" in source
    assert "overview = market_overview(fuyao_token or None, is_us_market)" in source
    assert 'if st.button("手动刷新大盘")' in source
    assert "is_chinext_symbol" in source
    assert 'if st.button("手动刷新美股" if is_us_market else "手动刷新创业板")' in source
    assert "setInterval(refreshMarketOnly" in source
    assert "window.parent.location.reload()" not in source
    assert "自定义股票" not in source
    assert "候选列表会随搜索关键词变化" not in source
    assert 'pd.DataFrame(candidates).rename(columns={"symbol": "代码", "name": "名称"})' not in source
    assert "为保证首屏速度" not in source
    assert "顶部状态：" not in source
    assert 'st.text_input("扫描股票代码，多个用逗号分隔"' not in source
    assert "raw_symbols" not in source


def test_dashboard_lists_strategy_details():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_strategies = [
        "双均线趋势策略",
        "突破策略",
        "RSI 反转策略",
        "放量趋势策略",
        "用途",
        "逻辑",
        "风险",
        "参数",
    ]

    for text in expected_strategies:
        assert text in source


def test_dashboard_exposes_stock_selection_backtest_workspace():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "\u80a1\u7968\u7b5b\u9009\u5668",
        "\u8fd0\u884c\u9009\u80a1 + \u56de\u6d4b",
        "\u5019\u9009\u80a1\u8bc4\u5206",
        "Top N \u7b49\u6743\u7ec4\u5408\u56de\u6d4b",
        "rank_stock_candidates",
        "backtest_top_selection",
    ]

    for text in expected_copy:
        assert text in source


def test_dashboard_bootstraps_src_path_for_streamlit_script_run():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    assert "sys.path.insert" in source
    assert "parents[1]" in source


def test_dashboard_keeps_admin_only_account_creation():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    assert "create_account" in source
    assert "个人注册" in source
    assert "管理员后台" in source


def test_dashboard_matches_terminal_prd_visual_modules():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "TradingView + 聚宽 + Bloomberg Terminal",
        "金融终端",
        "交易中",
        "已收盘",
        "沪深300",
        "中证500",
        "中证1000",
        "行业分布",
        "PE分布",
        "PE vs ROE",
        "月度收益热力图",
        "年度收益",
        "风险仪表盘",
        "风险事件时间轴",
        "我的自选",
        "策略候选池",
        "强势股池",
        "低估值池",
        "红利股池",
        "ETF池",
        "黑名单",
    ]

    for text in expected_copy:
        assert text in source


def test_dashboard_select_dropdown_text_remains_readable():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_css = [
        '[role="listbox"]',
        '[role="option"]',
        '[data-testid="stToolbar"]',
        '[data-testid="stSidebarCollapseButton"]',
        '[data-testid="stExpandSidebarButton"]',
        'z-index: 999999',
        '.hero-title',
        'font-size: 1.78rem',
        'color: var(--aq-text) !important',
        'background: var(--aq-surface) !important',
        'background: var(--aq-surface-2) !important',
    ]

    for text in expected_css:
        assert text in source


def test_sidebar_navigation_does_not_force_double_rerun():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")
    nav_start = source.index("for group, pages in NAV_GROUPS.items():")
    nav_end = source.index("workspace = st.session_state.workspace")
    nav_source = source[nav_start:nav_end]

    assert "st.rerun()" not in nav_source
    assert 'label = f"● {page}"' not in nav_source
    assert "on_click=set_workspace" in nav_source
    assert "args=(page,)" in nav_source


def test_dashboard_defers_heavy_charts_for_mobile_first_homepage():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    assert "显示分析图表" in source
    assert "show_dashboard_charts" in source
    assert "手机优先" in source

    dashboard_start = source.index('if workspace in {"Dashboard", "首页"}:')
    dashboard_end = source.index('elif workspace in {"数据中心", "K线"}:')
    dashboard_source = source[dashboard_start:dashboard_end]
    chart_toggle_index = dashboard_source.index("show_dashboard_charts")
    chart_call_index = dashboard_source.index('terminal_line_chart(equity, "trade_date"')

    assert chart_toggle_index < chart_call_index
    assert 'if show_dashboard_charts:' in dashboard_source


def test_strategy_center_has_actionable_strategy_workbench():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "策略应用工作台",
        "运行策略应用",
        "选择要使用的策略",
        "策略信号解释",
        "建议动作",
        "apply_strategy_to_symbol",
        "strategy_factory",
        "strategy_result_frame",
    ]

    for text in expected_copy:
        assert text in source


def test_strategy_no_signal_result_explains_current_state_instead_of_generic_observe():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")
    function_start = source.index("def apply_strategy_to_symbol")
    function_end = source.index("def strategy_result_frame")
    function_source = source[function_start:function_end]

    assert "describe_strategy_state" in function_source
    assert '"建议动作": "继续观察"' not in function_source
    assert "策略状态解读" in source
    assert "未触发原因" in source


def test_holding_management_uses_auto_stock_match_and_chinese_table():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "stock_auto_match_box",
        "输入代码或者名字，自动匹配名字或代码",
        "holding-stock",
        "holding_summary_display",
        "股票代码",
        "股票名称",
        "持仓股数",
        "浮动盈亏",
        "盈亏比例",
        "仓位占比",
        "持仓现价优先使用同花顺实时 snapshot",
    ]

    for text in expected_copy:
        assert text in source

    holding_start = source.index('st.subheader("录入或更新持仓")')
    holding_end = source.index('st.subheader("止盈止损提醒")')
    holding_source = source[holding_start:holding_end]

    assert 'normalize_stock_symbol(col1.text_input("股票代码"' not in holding_source
    assert 'name = col2.text_input("股票名称"' not in holding_source
    assert "holding_symbol" in holding_source
    assert "holding_name" in holding_source


def test_holding_page_renders_account_strategy_advice():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    assert "holding_strategy_advice" in source
    assert 'st.subheader("持仓策略分析")' in source
    assert "holding_strategy_advice(summary)" in source


def test_holding_latest_price_prefers_realtime_snapshot():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    latest_start = source.index("def latest_prices(")
    latest_end = source.index("def holding_summary_display")
    latest_source = source[latest_start:latest_end]

    assert '"/api/a-share/prices/snapshot"' in latest_source
    assert '"thscodes": ",".join(normalized_symbols)' in latest_source
    assert "last_price" in latest_source
    assert "if symbol in prices:" in latest_source


def test_holding_entry_uses_share_quantity_not_lots():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")
    holding_start = source.index('st.subheader("录入或更新持仓")')
    holding_end = source.index('st.subheader("止盈止损提醒")')
    holding_source = source[holding_start:holding_end]

    assert 'number_input("股数"' in holding_source
    assert "quantity=share_quantity" in holding_source
    assert 'number_input("手数"' not in holding_source
    assert "lots=lots" not in holding_source


def test_holding_save_does_not_force_second_full_rerun():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")
    holding_start = source.index('with st.form("holding_form"):')
    holding_end = source.index("        with right:", holding_start)
    holding_source = source[holding_start:holding_end]

    assert "st.rerun()" not in holding_source


def test_dashboard_account_metrics_use_realtime_holdings_when_logged_in():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "dashboard_account_metrics",
        "实时持仓市值",
        "现金录入暂未启用",
        "portfolio_summary",
        "latest_prices",
    ]
    for text in expected_copy:
        assert text in source

    dashboard_start = source.index('if workspace in {"Dashboard", "首页"}:')
    dashboard_end = source.index('elif workspace in {"数据中心", "K线"}:')
    dashboard_source = source[dashboard_start:dashboard_end]

    assert 'ACCOUNT_METRICS["总资产"]' not in dashboard_source
    assert 'ACCOUNT_METRICS["持仓数量"]' not in dashboard_source
    assert "dashboard_metrics" in dashboard_source


def test_strategy_scan_outputs_chinese_realtime_results():
    source = Path("src/aquant/app.py").read_text(encoding="utf-8")

    expected_copy = [
        "scan_results_frame",
        "真实日K数据",
        "策略信号",
        "策略说明",
        "建议动作",
        "目标仓位",
        "数据源失败",
    ]
    for text in expected_copy:
        assert text in source

    scan_start = source.index('st.subheader("策略扫描")')
    scan_end = source.index('elif workspace in {"股票筛选器", "选股回测"}:')
    scan_source = source[scan_start:scan_end]

    assert "pd.DataFrame([item.__dict__ for item in results])" not in scan_source
    assert "scan_results_frame(results)" in scan_source
