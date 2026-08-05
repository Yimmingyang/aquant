# AKShare Data Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-tdd to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Add an AKShare-backed A-share daily bar provider while preserving the current provider abstraction.

**Architecture:** Extend `src/aquant/data/providers.py` with an `AkshareProvider`, symbol/date helpers, and a provider factory. Tests use monkeypatched fake AKShare clients so the suite remains offline and deterministic.

**Tech Stack:** Python 3.11, Pandas, Pytest, optional AKShare dependency.

---

## File Structure

- Modify `src/aquant/data/providers.py`: add AKShare provider, helpers, and factory.
- Modify `tests/test_data.py`: add focused tests for AKShare request formatting, Chinese column normalization, missing dependency error, and factory resolution.

## Task 1: AKShare Provider Contract

- [ ] Write failing tests for:
  - `AkshareProvider.daily_bars("000001.SZ", "2024-01-02", "2024-01-05")` calls the client with symbol `000001`, start `20240102`, end `20240105`, period `daily`, adjust `qfq`.
  - Chinese AKShare columns are normalized to AQuant's internal schema.
  - missing AKShare import raises a clear `RuntimeError`.
  - `create_market_data_provider(DataProviderName.AKSHARE)` returns an AKShare provider.

- [ ] Run the tests and verify they fail because the provider does not exist yet.

## Task 2: Minimal Implementation

- [ ] Implement `strip_exchange_suffix`, `compact_date`, `normalize_akshare_daily_bars`, `AkshareProvider`, and `create_market_data_provider`.
- [ ] Keep `FixtureProvider` behavior unchanged.
- [ ] Raise `NotImplementedError` for Tushare until that provider is implemented.

## Task 3: Verification

- [ ] Run `python -m pytest tests/test_data.py -q --basetemp=tmp_pytest/pytest -p no:cacheprovider`.
- [ ] Run `python -m pytest tests -q --basetemp=tmp_pytest/pytest -p no:cacheprovider`.
- [ ] Commit the change.

