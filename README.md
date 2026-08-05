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
