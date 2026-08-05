# Holding Strategy Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Add account-specific holding strategy analysis that gives both conservative and aggressive advice for every current position.

**Architecture:** Keep the decision logic in `src/aquant/analytics/portfolio.py` beside existing portfolio risk functions. The Streamlit app will only call the new function and render the returned DataFrame, so thresholds remain testable and UI-independent.

**Tech Stack:** Python, pandas, Streamlit, pytest.

---

### Task 1: Portfolio Strategy Logic

**Files:**
- Modify: `tests/test_assistant_features.py`
- Modify: `src/aquant/analytics/portfolio.py`

- [ ] **Step 1: Write failing tests**

Add tests that build a `portfolio_summary` DataFrame and assert `holding_strategy_advice(summary)` returns Chinese conservative and aggressive advice. Use one heavy-loss position and one lower-risk recovering position.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_assistant_features.py::test_holding_strategy_advice_outputs_conservative_and_aggressive_actions -q`

Expected: FAIL because `holding_strategy_advice` is not defined.

- [ ] **Step 3: Implement minimal logic**

Add `holding_strategy_advice(summary: pd.DataFrame) -> pd.DataFrame`. For each row, calculate trend from optional `ma5`, `ma20`, `rsi`, `volume_ratio`, plus existing `pnl_pct`, `weight`, `risk_score`, `take_profit_price`, and `stop_loss_price`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_assistant_features.py::test_holding_strategy_advice_outputs_conservative_and_aggressive_actions -q`

Expected: PASS.

### Task 2: Streamlit Holding Page

**Files:**
- Modify: `tests/test_dashboard_contract.py`
- Modify: `src/aquant/app.py`

- [ ] **Step 1: Write failing contract test**

Assert the app imports `holding_strategy_advice`, renders a `持仓策略分析` subheader, and displays the returned advice table.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_contract.py::test_holding_page_renders_account_strategy_advice -q`

Expected: FAIL because the page does not render the module yet.

- [ ] **Step 3: Render table**

Import `holding_strategy_advice` in `app.py`; after the current holding table, call it with `summary` and display the returned DataFrame.

- [ ] **Step 4: Run test and full suite**

Run:
`python -m pytest tests/test_dashboard_contract.py::test_holding_page_renders_account_strategy_advice -q`
`python -m pytest tests -q`

Expected: all tests pass.

### Task 3: Deployment

**Files:**
- Upload: `src/aquant/app.py`
- Upload: `src/aquant/analytics/portfolio.py`
- Upload: updated tests

- [ ] **Step 1: Deploy**

Upload changed files to `/home/ubuntu/aquant` and run:
`cd /home/ubuntu/aquant && sudo -S docker compose -f docker-compose.yml up -d --build`

- [ ] **Step 2: Verify**

Use the server container to compute holding strategy advice for admin holdings, confirming conservative and aggressive advice are present.
