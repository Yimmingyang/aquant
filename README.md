# AQuant

[English](#overview) · [中文](#中文介绍)

## Overview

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

## 中文介绍

AQuant 是面向 A 股市场的本地量化研究系统，涵盖数据管理、策略研究、历史回测、风险检查、信号生成与模拟交易。默认使用模拟交易模式。

### 系统架构

```mermaid
flowchart LR
    A[市场数据] --> B[策略研究]
    B --> C[历史回测]
    C --> D[风险检查]
    D --> E[模拟交易]
    E --> F[绩效报告]
```

### 使用说明

安装、测试和启动面板的命令见上文。请勿提交真实账户凭据、交易密钥或私人市场数据。研究结果不代表未来收益。

## Contributing and security

Report reproducible bugs through [Issues](https://github.com/Yimmingyang/aquant/issues). Never include credentials or private account data in an issue. See [SECURITY.md](SECURITY.md).
