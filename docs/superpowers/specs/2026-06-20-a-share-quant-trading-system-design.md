# A Share Quant Trading System Design

## Summary

Build a local, modular A-share quant trading system for research, backtesting, daily signal generation, risk checks, and QMT / miniQMT trade preparation. The first version is "live-ready" in structure but safe by default: it can generate orders and simulate execution, while real order submission must remain behind an explicit manual switch.

The system is intended for a personal or small-team workflow: pull data, cache it, develop strategies, run A-share-aware backtests, review risk checks, generate a daily trading plan, and inspect results in a local web dashboard.

## Confirmed Decisions

- Market: China A-share equities.
- First-version direction: live-ready system.
- Broker interface: QMT / miniQMT adapter.
- Data source: AKShare / Tushare adapter layer.
- Strategy scope: strategy framework first, with one built-in example strategy.
- Architecture: modular local Python system rather than a fast monolith or service platform.
- Default trading mode: simulation and order-plan generation only; no automatic real trading by default.

## Non-Goals

- No fully automated real-money trading in the first version.
- No distributed service platform, message queue, or multi-machine deployment.
- No high-frequency or tick-level strategy engine.
- No promise that public data APIs are stable; the system must cache results locally and surface data errors.
- No advanced portfolio optimizer in the first version.

## Architecture

The system is a modular local application with a Python backend and a local web dashboard. Each module exposes clear interfaces so data vendors, strategies, brokers, and risk rules can be replaced independently.

Core modules:

- `data`: fetches A-share data from AKShare / Tushare and stores normalized local cache files.
- `strategy`: defines the strategy interface and includes the first example strategy.
- `backtest`: runs historical simulations with A-share-specific trading rules.
- `risk`: validates signals and order plans before simulated or live submission.
- `broker`: provides a QMT / miniQMT adapter boundary and a paper broker implementation.
- `portfolio`: tracks positions, cash, trades, and daily account snapshots.
- `reporting`: computes performance metrics and creates chart-ready data.
- `dashboard`: provides the local web UI for configuration, results, signals, risk logs, and trade plans.
- `config`: stores runtime settings, symbols, data source keys, strategy parameters, and trading mode.

## Data Flow

1. The user selects symbols, date range, and data provider settings.
2. The data module pulls daily bars and reference data from AKShare / Tushare.
3. Raw vendor responses are normalized into a common schema and cached locally.
4. The strategy module receives normalized market data and produces target signals.
5. The risk module filters signals using position limits, blacklists, trading status, price limits, and drawdown controls.
6. The backtest module converts approved historical signals into simulated trades and portfolio snapshots.
7. The broker module can turn current approved signals into a daily order plan.
8. The dashboard displays backtest results, daily candidates, blocked signals, current simulated holdings, and execution logs.

## Data Layer

The first version supports AKShare and Tushare behind a provider interface. The rest of the system must not depend on vendor-specific field names.

Normalized daily bar fields:

- `symbol`
- `trade_date`
- `open`
- `high`
- `low`
- `close`
- `volume`
- `amount`
- `adj_factor` when available
- `is_suspended` when available
- `limit_up` when available
- `limit_down` when available

Caching requirements:

- Store normalized data locally as Parquet when available, with CSV fallback if Parquet dependencies are unavailable.
- Cache by provider, symbol, frequency, and date range.
- Record fetch timestamp, provider name, and source parameters.
- Reuse cached data for backtests unless the user explicitly refreshes.
- Surface missing data and provider failures in the dashboard.

## Strategy Layer

Strategies implement a common interface:

- Receive market data, current portfolio state, and parameter values.
- Return target positions or buy/sell intent.
- Avoid direct broker calls.
- Avoid direct data-provider calls.

First built-in strategy:

- Double moving average example.
- Parameters: short window, long window, max symbols, target position per symbol.
- Signal behavior: long signal when short moving average crosses above long moving average; exit signal when short moving average crosses below long moving average.
- Purpose: validate the framework, not provide investment advice.

## Backtesting

The backtest engine should model A-share constraints at daily-bar granularity.

Required rules:

- T+1 sell restriction for shares bought on the same trading day.
- Commission and minimum commission.
- Stamp duty on sells.
- Configurable slippage.
- No buy execution when price is at limit-up.
- No sell execution when price is at limit-down.
- No trading suspended symbols.
- Cash and position accounting after each simulated trade.

Required outputs:

- Equity curve.
- Daily return series.
- Trade list.
- Position history.
- Signal list.
- Risk-blocked signal list.
- Summary metrics: total return, annualized return, max drawdown, volatility, Sharpe ratio, win rate, turnover, number of trades.

## Risk Management

Risk checks apply before order plans are produced or simulated trades are accepted.

First-version rules:

- Max position percentage per symbol.
- Max total equity exposure.
- Max number of holdings.
- Symbol blacklist.
- Stop trading when max drawdown threshold is breached.
- Block suspended symbols.
- Block invalid price-limit executions.
- Block orders below configured minimum cash reserve.

Every blocked order must include a reason code and human-readable explanation.

## Broker And QMT / miniQMT Boundary

The broker layer has two implementations in the first version:

- Paper broker: simulates order acceptance and fills for local testing.
- QMT adapter boundary: defines methods and data structures expected for QMT / miniQMT integration.

The first version may include QMT adapter stubs and interface documentation if QMT is not available in the local environment. Real QMT calls must be isolated behind one module so the system remains usable without QMT installed.

Broker operations:

- Get account summary.
- Get positions.
- Submit order plan in paper mode.
- Generate QMT-ready order instructions.
- Record order status.
- Record fills.

Safety requirements:

- Default mode is `paper`.
- Live mode requires an explicit config flag.
- Live mode requires a second explicit runtime confirmation before any real submit method can run.
- Dashboard must visibly show current trading mode.
- All order plans must be auditable before submission.

## Dashboard

The local dashboard should open to the actual work surface, not a marketing landing page.

Primary views:

- Overview: data status, selected strategy, latest run, simulated account summary.
- Backtest: parameter form, run button, equity curve, metric cards, trade table.
- Signals: latest generated signals, approved orders, risk-blocked signals.
- Portfolio: current simulated holdings, cash, exposure, position changes.
- Logs: data fetch logs, risk explanations, broker events.
- Settings: provider choice, token fields, commission, slippage, risk limits, trading mode.

UI priorities:

- Dense but readable operational layout.
- Clear tables and charts.
- Trading mode visible at all times.
- Risk-blocked signals should be easy to inspect.

## Error Handling

- Data provider failure: show provider, symbol, date range, and retry guidance in logs.
- Missing data: mark affected symbols and prevent silent backtest continuation unless the user allows partial data.
- Strategy exception: stop the run, record strategy name and failing date.
- Risk rule failure: block order and record reason.
- Broker failure: record attempted operation, broker mode, and returned message.
- QMT unavailable: keep research, backtest, and paper trading available.

## Testing

Implementation must use test-first development for core behavior.

Required test coverage:

- Data normalization maps vendor-like records into the common schema.
- Cache lookup avoids unnecessary provider calls.
- Double moving average strategy emits expected entry and exit signals.
- Backtest applies T+1, fees, slippage, limit-up, limit-down, and suspension constraints.
- Risk rules block oversize orders and blacklisted symbols with reason codes.
- Paper broker records orders and fills without calling QMT.
- Live QMT adapter cannot submit unless explicit safety flags are enabled.
- Reporting metrics handle normal returns and empty trade sets.

## Open Risks

- AKShare and Tushare APIs can change or fail; caching and provider abstraction reduce but do not eliminate this risk.
- QMT / miniQMT behavior depends on the local installation and broker environment; the first version should isolate this dependency.
- Daily-bar backtesting cannot model intraday liquidity, queue priority, or all real execution details.
- A-share corporate actions and adjusted price handling need careful validation before relying on long historical tests.

## Acceptance Criteria

The first implementation is complete when:

- The project can run locally from a clean checkout with documented setup steps.
- The user can configure AKShare or Tushare settings.
- The user can fetch or refresh daily A-share data into local cache.
- The built-in double moving average strategy can run on cached data.
- The backtest produces equity curve data, metrics, trades, positions, and risk logs.
- The dashboard displays backtest results and latest daily trading plan.
- The paper broker can simulate an approved order plan.
- QMT / miniQMT integration boundaries exist and live submission is disabled by default.
- Automated tests cover the core engine behavior listed above.
