# AKShare Data Provider Design

## Summary

AQuant needs its first real market data source. The user chose the staged path: connect AKShare first for fast A-share data access, while keeping the provider boundary open for Tushare later.

## Chosen Approach

Add an `AkshareProvider` behind the existing `MarketDataProvider` protocol. The provider will call AKShare's A-share historical quote API, map AKShare's Chinese columns into AQuant's normalized daily bar schema, and keep `FixtureProvider` as the offline-safe default.

## Requirements

- Keep the internal daily bar schema unchanged: `symbol`, `trade_date`, `open`, `high`, `low`, `close`, `volume`, `amount`, `adj_factor`, `is_suspended`, `limit_up`, `limit_down`.
- Accept system symbols like `000001.SZ` and send AKShare plain symbols like `000001`.
- Convert date strings from `YYYY-MM-DD` into AKShare's expected `YYYYMMDD` format.
- Fail with a clear message if `akshare` is not installed.
- Provide a small factory so config value `akshare` can resolve to the new provider.

## Open Risks

- AKShare upstream fields may change because it wraps public data sources. Tests pin the expected field mapping, but production fetches should still be cached and monitored.
- Tushare is not implemented in this step; the factory should reserve that name with a clear `NotImplementedError`.

