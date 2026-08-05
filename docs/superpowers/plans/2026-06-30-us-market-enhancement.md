# US Market Enhancement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-subagents (recommended) or $superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Make the existing AQuant site support a usable US-stock mode with search suggestions, K-line data, market overview, hot stocks, strategy analysis, and backtest inputs while preserving the current A-share UX.

**Architecture:** Extend the current `us_stock` provider and wire a `market=us` branch through the live API and React app. Reuse the old Streamlit app's US fallback pools and labels so we keep behavior consistent without introducing a second frontend architecture.

**Tech Stack:** Python, pandas, existing HTTP server in `src/aquant/live_api.py`, React + Vite frontend in `web/src/App.tsx`, pytest.

---

### Task 1: Add failing backend tests for US market payloads

**Files:**
- Modify: `tests/test_live_api.py`
- Reference: `src/aquant/live_api.py`

- [ ] **Step 1: Write failing tests for US search, bars, market overview, and hot stocks**

Add tests that call:

```python
live_api.symbol_search_payload("AAPL", market="us")
live_api.symbol_search_payload("NVIDIA", market="us")
live_api.bars_payload("AAPL", "2026-06-01", "2026-06-26", market="us")
live_api.market_overview_items(market="us")
live_api.hot_stocks_items(market="us")
```

and assert:

- search returns `AAPL`
- name search returns `NVDA` or `NVIDIA`
- bars use `us_stock`
- overview contains `S&P 500`
- hot stocks contain `NVDA`

- [ ] **Step 2: Run targeted tests to verify failure**

Run:

```powershell
python -m pytest tests/test_live_api.py -q
```

Expected: FAIL because `live_api` does not yet accept `market="us"` on these payload functions.

- [ ] **Step 3: Commit after green later**

This step will be completed after implementation and green verification.

### Task 2: Implement US market constants and routing in live API

**Files:**
- Modify: `src/aquant/live_api.py`
- Reference: `src/aquant/app.py`

- [ ] **Step 1: Add US fallback constants and symbol pool**

Port the old Streamlit values into `live_api.py`:

- US market overview fallback names
- US hot stock fallback list
- US stock universe list

- [ ] **Step 2: Add market-aware helper functions**

Implement helpers such as:

```python
def _normalize_market_symbol(symbol: str, market: str) -> str: ...
def _default_market_label(market: str) -> str: ...
```

and use them to normalize ticker handling.

- [ ] **Step 3: Extend payload functions with `market`**

Update:

```python
symbol_search_payload(query: str, limit: int = 8, market: str = "cn")
bars_payload(..., market: str = "cn")
market_overview_items(market: str = "cn")
hot_stocks_items(market: str = "cn")
strategy_analysis_payload(..., market: str = "cn")
backtest_payload(..., market: str = "cn")
optimizer_payload(..., market: str = "cn")
```

Rules:

- `market="us"` uses `DataProviderName.US_STOCK.value`
- A-share logic remains unchanged by default
- direct US ticker input is allowed even if not in the universe

- [ ] **Step 4: Verify targeted tests pass**

Run:

```powershell
python -m pytest tests/test_live_api.py -q
```

Expected: PASS for the new US cases and no regression on existing live API tests.

### Task 3: Add frontend failing tests or smoke coverage for market-aware requests

**Files:**
- Modify: `tests/test_fast_react_terminal_copy.py`
- Reference: `web/src/App.tsx`

- [ ] **Step 1: Add assertions for US-mode copy and request shape**

Add tests that inspect the frontend source and assert it includes:

- `market=us` on search path
- `market=us` on bars path when market is US
- visible copy such as `AAPL / NVIDIA`

- [ ] **Step 2: Run the frontend copy/smoke tests**

Run:

```powershell
python -m pytest tests/test_fast_react_terminal_copy.py -q
```

Expected: FAIL until the frontend is updated.

### Task 4: Implement market-aware frontend requests and defaults

**Files:**
- Modify: `web/src/App.tsx`

- [ ] **Step 1: Add a shared market query helper**

Implement a helper like:

```ts
function withMarket(path: string, market: string) {
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}market=${encodeURIComponent(market)}`;
}
```

- [ ] **Step 2: Update search components to pass the active market**

Every stock search component should request:

```ts
withMarket(apiPath("/api/symbol-search"), market)
```

and update placeholder/default symbols:

- A股: `000001.SZ`
- 美股: `AAPL`

- [ ] **Step 3: Update K-line and analysis requests to pass the active market**

Make K-line, strategy analysis, screener, and backtest requests include `market`.

- [ ] **Step 4: Update market-specific labels**

Show US-specific text where appropriate:

- market overview title remains generic
- hot stocks title becomes “美股热门股票” in US mode
- search placeholder shows `AAPL / NVIDIA`

- [ ] **Step 5: Verify frontend smoke tests pass**

Run:

```powershell
python -m pytest tests/test_fast_react_terminal_copy.py -q
```

Expected: PASS

### Task 5: Run focused regression tests

**Files:**
- Modify: none
- Test: `tests/test_live_api.py`, `tests/test_fast_react_terminal_copy.py`

- [ ] **Step 1: Run focused backend and frontend tests**

Run:

```powershell
python -m pytest tests/test_live_api.py tests/test_fast_react_terminal_copy.py -q
```

Expected: PASS

- [ ] **Step 2: Run the broader suite if time permits**

Run:

```powershell
python -m pytest tests -q
```

Expected: PASS or only unrelated pre-existing failures.

### Task 6: Summarize deployment impact

**Files:**
- Modify: none unless deployment docs are needed

- [ ] **Step 1: Build the frontend if code changed**

Run:

```powershell
npm --prefix web run build
```

Expected: Vite build succeeds.

- [ ] **Step 2: Record what must be deployed**

Summarize:

- changed backend Python files
- changed frontend bundle
- whether server env changes are required

## Verification

- `python -m pytest tests/test_live_api.py tests/test_fast_react_terminal_copy.py -q`
- `npm --prefix web run build`

## Next skill

`$superpower-executing-plans`
