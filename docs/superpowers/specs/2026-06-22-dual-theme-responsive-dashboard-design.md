# Dual Theme Responsive Dashboard Design

## Summary

AQuant needs a more polished Chinese web UI for the existing Streamlit dashboard. The user chose visual concept 1 as the dark mode, concept 2 as the light mode, and asked for a mobile-adapted version.

## Chosen Approach

Use a single Streamlit page with a Chinese theme switcher:

- `黑色模式` follows the dark trading cockpit direction: dense market console, high contrast, green/cyan risk-safe accents, and a left control rail.
- `白色模式` follows the clean command-center direction: bright institutional surface, blue/green accents, and calmer panels.
- Mobile uses the same content but CSS media queries collapse KPI cards, tables, tabs, and control panels into a single-column flow.

This keeps the current app simple while making it feel closer to a real A-share quant operations console.

## User-Facing Requirements

- The interface is Chinese-first.
- The default trading mode is paper trading, with live trading visibly locked.
- The main navigation includes `总览`, `回测`, `信号`, `持仓`, `风控`, and `设置`.
- The top of the dashboard shows strategy status, domain/service identity, and risk lock state.
- The dashboard has a theme selector with `黑色模式` and `白色模式`.
- Mobile users can read the core metrics without horizontal scrolling through the main layout.

## Architecture

The change stays focused in `src/aquant/app.py`. Static demo market data remains local to the dashboard because the current product shell has no production data feed attached. Tests in `tests/test_dashboard_contract.py` verify the visible Chinese UI contract and the presence of responsive styling hooks.

## Open Risks

- Streamlit offers limited structural control compared with a custom React frontend, so the first iteration will be polished within Streamlit rather than pixel-perfect against the generated mockups.
- Real authentication is still not implemented; once DNS is public, access protection should be added next.

