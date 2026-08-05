# Fuyao Financial API Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-subagents (recommended) or $superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Add HiThink/Fuyao Financial-API as a first-class A-share market data provider without storing the API key in source code.

**Architecture:** Extend the existing `MarketDataProvider` abstraction with a `ThsFinancialApiProvider` that calls Fuyao REST endpoints. The app reads `FUYAO_TOKEN`, `FUYAO_API_KEY`, or `API_KEY` from server environment variables and uses Fuyao first when configured, falling back to Tushare, AKShare, then fixtures.

**Tech Stack:** Python, pandas, requests, Streamlit, pytest.

---

### Task 1: Add Provider Contract Tests

**Files:**
- Modify: `tests/test_data.py`

- [ ] **Step 1: Write failing tests**

Add tests proving that Fuyao historical bars are requested with the official endpoint, `X-api-key`, millisecond timestamps, and normalized to the app's bar schema.

- [ ] **Step 2: Run test to verify RED**

Run: `python -m pytest tests/test_data.py -q -p no:cacheprovider`

Expected: FAIL because `ThsFinancialApiProvider` and `DataProviderName.THS_API` do not exist.

### Task 2: Implement Provider and Fallback Chain

**Files:**
- Modify: `src/aquant/config.py`
- Modify: `src/aquant/data/providers.py`

- [ ] **Step 1: Add enum value**

Add `THS_API = "ths_api"` to `DataProviderName`.

- [ ] **Step 2: Add provider**

Implement `ThsFinancialApiProvider` with:
- endpoint `/api/a-share/prices/historical`
- header `X-api-key`
- env fallback `FUYAO_TOKEN`, `FUYAO_API_KEY`, `API_KEY`
- adjust mapping `qfq -> forward`
- normalized output columns matching existing providers

- [ ] **Step 3: Add factory support**

`create_market_data_provider` accepts `fuyao_token`; `create_resilient_market_data_provider` builds fallback order `ths_api -> tushare -> akshare -> fixture`.

### Task 3: Wire Streamlit App

**Files:**
- Modify: `src/aquant/app.py`
- Modify: `docker-compose.yml`
- Modify: `tests/test_dashboard_contract.py`

- [ ] **Step 1: Add app contract tests**

Dashboard source must include `FUYAO_TOKEN`, `FUYAO_API_KEY`, `API_KEY`, and `DataProviderName.THS_API.value`.

- [ ] **Step 2: Wire sidebar data source**

Read Fuyao token from env only. Add `ths_api` to the data source list. Default to `ths_api` when a Fuyao token exists.

- [ ] **Step 3: Pass token to cached data calls**

Update `cached_bars`, `latest_prices`, strategy scan, selection, and holdings calls to pass Fuyao token through the provider factory.

- [ ] **Step 4: Pass env var to Docker**

Expose `FUYAO_TOKEN`, `FUYAO_API_KEY`, and `API_KEY` into the `aquant` container.

### Task 4: Verify and Deploy

**Files:**
- No source files beyond previous tasks.

- [ ] **Step 1: Run local tests**

Run:
- `python -m pytest tests/test_data.py tests/test_dashboard_contract.py -q -p no:cacheprovider`
- `python -m pytest tests -q -p no:cacheprovider`
- `python -m py_compile src/aquant/app.py src/aquant/data/providers.py src/aquant/config.py`

- [ ] **Step 2: Deploy**

Upload changed files to `/home/ubuntu/aquant`, update server `.env` with `FUYAO_TOKEN`, rebuild and restart `aquant`.

- [ ] **Step 3: Verify production**

Check:
- app container compiles
- `https://quant.iwanttoken.online` returns 200
- container logs do not contain token or crashes
