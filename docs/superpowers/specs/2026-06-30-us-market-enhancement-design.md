# 美股模式增强设计

## Summary

在现有 AQuant React + live API 架构下，为系统补齐可用的美股模式。目标不是替换现有 A 股能力，而是在不破坏现有页面结构的前提下，把美股的搜索、候选股票、K 线、热门股票、市场概览、策略分析、回测入口接成一条完整链路。

## Chosen Approach

采用“增强现有 provider”的方式，而不是整体引入外部仓库运行时。

原因：

1. 当前系统已经有 `us_stock` provider 和前端 `market === "us"` 分支，具备接入点。
2. 旧版 Streamlit 中已经存在美股 fallback 数据、默认股票池、搜索文案和交互约定，可以直接迁移。
3. 用户需要的是在当前网站里可用的美股模式，而不是另起一套独立服务。

实现上新增一个更明确的“全局美股数据层”，负责：

- 美股股票搜索和候选建议
- 美股指数概览
- 美股热门股票
- 美股 K 线
- 为策略分析、选股和回测提供统一的 bars 数据

## Architecture

### 后端

在 `src/aquant/data/providers.py` 中保留 `YahooUsStockProvider` 作为核心 bars provider，但补充更完整的美股辅助能力：

- 指数快照能力：S&P 500、Nasdaq、Dow、Russell 2000
- 热门股票快照能力：优先用一组核心成交活跃美股池实时拉取
- 搜索能力：先命中本地美股股票池，再支持代码直通

在 `src/aquant/live_api.py` 中新增美股语义：

- `symbol_search_payload(..., market="us")`
- `bars_payload(..., market="us")`
- `market_overview_items(market="us")`
- `hot_stocks_items(market="us")`
- `strategy_analysis_payload(..., market="us")`
- `backtest_payload(..., market="us")`
- `optimizer_payload(..., market="us")`

后端统一根据 `market` 参数决定走 A 股链路还是美股链路，避免前端拼接不同接口。

### 前端

在 `web/src/App.tsx` 中保留现有导航和主要布局，但把 market 状态真正打通：

- 数据源选择到“美股”后，搜索框提示、默认股票、热门股票标题、指数卡片、K 线标题都切换成美股语义
- 所有用到股票搜索的模块都支持 `market=us`
- 搜索候选保持现有自然弹出风格，不额外制造第二套 UI

## Components

1. 美股股票池
   - 先使用旧版 Streamlit 已有的核心股票池作为基础候选。
   - 允许输入未收录 ticker 直接查询，比如 `PLTR`、`SMCI`。

2. 美股指数概览
   - 默认展示：S&P 500、Nasdaq、Dow、Russell 2000。
   - 实时失败时回退到静态 fallback，保证页面不空。

3. 美股热门股票
   - 默认核心池：`NVDA/AAPL/MSFT/TSLA/AMZN/META/GOOGL/AMD/NFLX/QQQ/SPY`。
   - 优先拉实时价格和涨跌幅，成交额无法稳定获取时允许为 0 或近似值，但字段结构保持一致。

4. 美股 K 线
   - 统一使用 provider bars，返回真实 OHLCV。
   - 与 A 股 K 线输出结构完全一致。

## Data Flow

1. 前端传入 `market=us`。
2. live API 根据 `market` 分流：
   - 搜索 -> 美股股票池 / 直通 ticker
   - 概览 -> 美股指数 provider
   - 热门 -> 美股核心池快照
   - K 线 / 策略 / 回测 -> `us_stock` bars provider
3. 前端按统一 payload 渲染，不额外判断字段差异。

## Error Handling

- 搜索没命中时，如果用户输入看起来像合法 ticker，允许直接选中该 ticker。
- 实时拉取失败时，概览和热门股票回退到 fallback。
- K 线拉取失败时返回空 bars，并给出明确错误文本，不伪造 A 股数据。

## Testing

新增自动化测试覆盖：

1. 美股搜索支持代码与名称匹配。
2. 美股搜索支持未收录 ticker 直通。
3. 美股 bars payload 在 `market=us` 下走 `us_stock` provider。
4. 美股市场概览返回预期指数名称。
5. 美股热门股票返回预期核心 ticker。
6. 前端 market 切换后，K 线请求、搜索请求带 `market=us`。

## Open Risks

1. 免费美股源的稳定性不如同花顺 A 股源，偶发空数据或限流是可接受风险。
2. 外部仓库 `global-stock-data` 当前作为能力参考，不作为直接运行依赖，因此不会 1:1 覆盖其全部接口。
3. 如果后面要上更完整的美股全市场搜索，建议再补一份单独的 `us_stock_universe.json` 缓存文件。

## Next Skill

`$superpower-writing-plans`
