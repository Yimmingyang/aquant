from pathlib import Path


def test_fast_terminal_uses_a_share_branding_and_clean_risk_copy():
    app_source = Path("web/src/App.tsx").read_text(encoding="utf-8")
    html_source = Path("web/index.html").read_text(encoding="utf-8")

    assert "\u6781\u901f\u7814\u7a76\u7ec8\u7aef" not in app_source
    assert "AQuant \u6781\u901f\u7ec8\u7aef" not in html_source
    assert "\u0041\u80a1" in app_source
    assert "\u0041\u80a1" in html_source
    assert 'reasons.join("?")' not in app_source


def test_fast_terminal_intro_modal_copy_and_storage_key():
    app_source = Path("web/src/App.tsx").read_text(encoding="utf-8")

    assert "\u4f7f\u7528\u8bf4\u660e" in app_source
    assert "\u6211\u5df2\u9605\u8bfb\u5e76\u540c\u610f" in app_source
    assert "aquant_intro_accepted" in app_source


def test_fast_terminal_us_market_copy_and_market_aware_requests():
    app_source = Path("web/src/App.tsx").read_text(encoding="utf-8")

    assert "AAPL / NVIDIA" in app_source
    assert "market=us" in app_source


def test_portfolio_and_risk_copy_is_plain_chinese_not_escaped():
    app_source = Path("web/src/App.tsx").read_text(encoding="utf-8")
    portfolio_section = app_source.split("function Portfolio", maxsplit=1)[1].split("function Watchlist", maxsplit=1)[0]

    assert "\\u80a1\\u7968" not in portfolio_section
    assert "\\u98ce\\u9669" not in portfolio_section
    assert "持仓管理" in portfolio_section
    assert "风险提示" in portfolio_section
    assert "股票代码" in portfolio_section
    assert "未设置止损" in portfolio_section
