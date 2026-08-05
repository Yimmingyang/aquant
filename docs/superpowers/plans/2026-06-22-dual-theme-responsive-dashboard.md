# Dual Theme Responsive Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-tdd to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Ship a Chinese AQuant dashboard with dark mode, light mode, and mobile-responsive layout.

**Architecture:** Keep the implementation in the existing Streamlit app and protect the user-facing contract with source-level dashboard tests. Styling is injected with CSS variables keyed by the selected theme.

**Tech Stack:** Python 3.11, Streamlit, Pandas, Plotly, Pytest.

---

## File Structure

- Modify `tests/test_dashboard_contract.py` to assert the new Chinese UI contract, theme choices, safety copy, and responsive CSS.
- Modify `src/aquant/app.py` to render the redesigned dashboard with Chinese labels, dark/light theme CSS, and mobile-friendly sections.
- Add `design-qa.md` after visual QA with source/implementation evidence.

## Task 1: Dashboard Contract Test

**Files:**
- Modify: `tests/test_dashboard_contract.py`
- Test: `tests/test_dashboard_contract.py`

- [ ] **Step 1: Write the failing test**

Add assertions for these strings in `src/aquant/app.py`:

```python
expected_copy = [
    "AQuant 量化驾驶舱",
    "黑色模式",
    "白色模式",
    "纸面交易",
    "实盘提交已锁定",
    "总览",
    "回测",
    "信号",
    "持仓",
    "风控",
    "设置",
    "总资产",
    "今日收益",
    "最大回撤",
    "风控状态",
    "@media (max-width: 760px)",
]
```

- [ ] **Step 2: Run the test to verify it fails**

Run:

```powershell
python -m pytest tests/test_dashboard_contract.py -q --basetemp=tmp_pytest/pytest -p no:cacheprovider
```

Expected: fail because the current dashboard still uses English labels and no responsive CSS.

## Task 2: Streamlit Dashboard Redesign

**Files:**
- Modify: `src/aquant/app.py`
- Test: `tests/test_dashboard_contract.py`

- [ ] **Step 1: Implement the minimal UI to pass the contract**

Replace the English page with a Chinese dashboard:

- sidebar theme selector: `黑色模式`, `白色模式`
- sidebar navigation: `总览`, `回测`, `信号`, `持仓`, `风控`, `设置`
- header: `AQuant 量化驾驶舱`
- safety chip: `实盘提交已锁定`
- KPI cards: `总资产`, `今日收益`, `最大回撤`, `风控状态`
- responsive CSS including `@media (max-width: 760px)`

- [ ] **Step 2: Run focused dashboard tests**

Run:

```powershell
python -m pytest tests/test_dashboard_contract.py -q --basetemp=tmp_pytest/pytest -p no:cacheprovider
```

Expected: pass.

- [ ] **Step 3: Run the full suite**

Run:

```powershell
python -m pytest tests -q --basetemp=tmp_pytest/pytest -p no:cacheprovider
```

Expected: all tests pass.

## Task 3: Visual QA And Deployment

**Files:**
- Add: `design-qa.md`

- [ ] **Step 1: Preview locally**

Run the Streamlit server or use the current server at `http://localhost:8501`.

- [ ] **Step 2: Capture desktop and mobile states**

Verify dark mode, light mode, and a mobile-width layout.

- [ ] **Step 3: Save QA result**

Write `design-qa.md` with `final result: passed` if no P0/P1/P2 layout issues remain.

- [ ] **Step 4: Commit and deploy**

Commit the changed files, upload the current archive to `/home/ubuntu/aquant`, rebuild Docker Compose, and verify `http://127.0.0.1:8501` on the server.

