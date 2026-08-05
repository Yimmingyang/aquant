import {
  Activity,
  BookOpenText,
  BriefcaseBusiness,
  ChevronRight,
  Database,
  LayoutDashboard,
  LineChart,
  LogOut,
  Search,
  Settings,
  ShieldAlert,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useState } from "react";

type MarketItem = {
  name: string;
  price: number;
  pct: number;
  amount: number;
};

type HotStock = {
  symbol: string;
  name: string;
  price: number;
  pct: number;
  amount: number;
};

type Strategy = {
  name: string;
  strategyKey?: string;
  type: string;
  description: string;
  signals: string[];
};

type SearchItem = {
  symbol: string;
  name: string;
  market: string;
};

type Account = {
  id: number;
  username: string;
  role: string;
  isActive: boolean;
};

type HoldingRow = {
  股票代码: string;
  股票名称: string;
  成本价: number;
  当前价: number;
  持仓股数: number;
  市值: number;
  浮动盈亏: number;
  盈亏比例: number;
  仓位占比: number;
  风险评分: number;
  止盈价?: number | null;
  止损价?: number | null;
  备注: string;
};

type AdviceRow = {
  股票代码: string;
  股票名称: string;
  保守建议: string;
  进攻建议: string;
  原因: string;
};

type PortfolioPayload = {
  account?: Account;
  summary: Record<string, number>;
  holdings: HoldingRow[];
  advice: AdviceRow[];
};

type BarRow = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  amount: number;
};

type BarsPayload = {
  symbol: string;
  isReal?: boolean;
  dataSource?: string;
  quote: {
    latestDate: string | null;
    latestClose: number;
    change: number;
    changePct: number;
    open: number;
    high: number;
    low: number;
    volume: number;
    amount: number;
    ma5: number;
    ma20: number;
  };
  bars: BarRow[];
};

type StrategyAnalysis = {
  symbol: string;
  strategy: string;
  action: string;
  reason: string;
  quote: BarsPayload["quote"];
  consensus?: ConsensusPayload;
  action_code?: string;
  action_label?: string;
  engine_action?: string;
  engine_reason?: string;
  opportunity_score?: number | null;
  short_score?: number | null;
  trend_score?: number | null;
  risk_score?: number | null;
  confidence?: { score?: number; level?: string; reasons?: string[] } | number | null;
  market_regime?: string;
  position_guidance?: { risk_position_multiplier?: number; suggested_position_min?: number; suggested_position_max?: number; position_reason?: string[] } | string;
  passed_conditions?: string[];
  failed_conditions?: string[];
  risk_tags?: string[];
  signal_date?: string | null;
  executable_from?: string | null;
  signal_expire_trade_date?: string | null;
  data_quality?: { status?: string; score?: number; issues?: string[] };
  data_as_of?: string | null;
  data_source?: string;
  strategy_version?: string;
  strategy_parameter_version?: string;
  market_rule_version?: string;
  tax_fee_version?: string;
  data_version?: string;
  adjustment_version?: string;
};

const STRATEGY_DISPLAY_NAMES: Record<string, string> = {
  AShareAggressiveMultiFactorV1: "进攻型多因子策略",
  AShareMomentumRotationV1: "中期动量轮动策略",
  AShareGrowthQualityV1: "成长质量策略",
  AShareEarningsRevisionV1: "盈利改善策略",
  AShareValueQualityV1: "低估值质量策略",
  AShareSmallCapMomentumV1: "小盘动量增强策略",
  AShareDividendLowVolV1: "红利低波策略",
  AShareIndustryRotationV1: "行业轮动策略",
  AShareETFTrendRotationV1: "ETF趋势轮动策略",
  AShareMarketRegimeAllocationV1: "市场状态配置策略",
};

function strategyDisplayName(strategy: Strategy): string {
  return STRATEGY_DISPLAY_NAMES[strategy.strategyKey || strategy.name] || strategy.name;
}

type ConsensusVote = {
  name: string;
  group: string;
  direction: "bull" | "bear" | "neutral";
  score: number;
  reason: string;
};

type ConsensusPayload = {
  symbol: string;
  action: string;
  score: number;
  quote: BarsPayload["quote"];
  counts: {
    bull: number;
    bear: number;
    neutral: number;
    total: number;
  };
  groups: Record<string, { bull: number; bear: number; neutral: number }>;
  votes: ConsensusVote[];
};

type ScreenerRow = {
  symbol: string;
  name: string;
  score: number;
  latestClose: number;
  changePct: number;
  signal: string;
  reason: string;
  opportunityScore?: number | null;
  shortScore?: number | null;
  trendScore?: number | null;
  riskScore?: number | null;
  actionCode?: string;
  confidence?: number | null;
  marketRegime?: string;
  passedConditions?: string[];
  failedConditions?: string[];
  riskTags?: string[];
};

type BacktestPayload = {
  symbol: string;
  strategy: string;
  metrics: {
    totalReturn?: number;
    maxDrawdown?: number;
    trades?: number;
    winRate?: number;
    latestClose?: number;
    benchmarkReturn?: number;
    excessReturn?: number;
    transactionCost?: number;
    commissionRate?: number;
    stampDutyRate?: number;
    slippageRate?: number;
    costModelStatus?: string;
  };
  dataSource?: string;
  dataAsOf?: string | null;
  strategyVersion?: string;
  strategyParameterVersion?: string;
  dataVersion?: string;
  adjustmentVersion?: string;
  equity: { date: string; equity: number; drawdown: number; position: number }[];
  trades: { date: string; action: string; close: number }[];
};

type SignalSnapshot = {
  id: number;
  symbol: string;
  signal_date: string;
  action_code: string;
  opportunity_score?: number | null;
  short_score?: number | null;
  trend_score?: number | null;
  risk_score?: number | null;
  confidence_score?: number | null;
  passed_conditions: string[];
  failed_conditions: string[];
  risk_tags: string[];
  data_source: string;
  data_as_of: string;
  strategy_version: string;
  parameter_version: string;
  outcomes: { horizon_days: number; future_return?: number | null; max_adverse_excursion?: number | null }[];
};

type ModelStatusPayload = {
  model: { status: string; sample_count?: number; required_samples?: number; metrics?: { direction_accuracy?: number; mse?: number } };
};

type OptimizerPayload = {
  symbol: string;
  results: { shortWindow: number; longWindow: number; returnPct: number; trades: number }[];
};

type JournalEntry = {
  id: number;
  symbol: string;
  title: string;
  content: string;
  created_at: string;
};

type WatchlistItem = {
  id: number;
  account_id: number;
  symbol: string;
  name: string;
  tag: string;
};

type WatchlistPayload = {
  account?: Account;
  items: WatchlistItem[];
};

type AccountPayload = {
  items: Account[];
};

type AuthState = {
  token: string;
  account: Account | null;
  busy: boolean;
  message: string;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  setMessage: (value: string) => void;
};

type NavItem = {
  id: string;
  label: string;
  icon: React.ComponentType<{ size?: number }>;
  group: string;
  authOnly?: boolean;
};

const navItems: NavItem[] = [
  { id: "dashboard", label: "仪表盘", icon: LayoutDashboard, group: "行情终端" },
  { id: "data", label: "数据中心", icon: Database, group: "行情终端" },
  { id: "screener", label: "股票筛选器", icon: Search, group: "研究工具" },
  { id: "strategy", label: "策略中心", icon: Sparkles, group: "研究工具" },
  { id: "signals", label: "信号复盘", icon: Activity, group: "研究工具" },
  { id: "backtest", label: "回测系统", icon: LineChart, group: "研究工具" },
  { id: "portfolio", label: "持仓管理", icon: BriefcaseBusiness, group: "账号实验室", authOnly: true },
  { id: "risk", label: "风险控制", icon: ShieldAlert, group: "账号实验室", authOnly: true },
  { id: "watchlist", label: "观察池", icon: Star, group: "账号实验室", authOnly: true },
  { id: "journal", label: "交易日记", icon: BookOpenText, group: "账号实验室", authOnly: true },
  { id: "admin", label: "管理后台", icon: Settings, group: "系统", authOnly: true },
  { id: "settings", label: "设置中心", icon: Settings, group: "系统" },
];

const API_BASE = import.meta.env.BASE_URL;
const INTRO_CONSENT_KEY = "aquant_intro_accepted";

function apiPath(path: string) {
  return `${API_BASE}${path.replace(/^\//, "")}`;
}

function withMarket(path: string, market: string) {
  // US requests are normalized to `?market=us`, CN requests to `?market=cn`.
  const separator = path.includes("?") ? "&" : "?";
  const marketValue = market === "us" ? "us" : "cn";
  return `${path}${separator}market=${encodeURIComponent(marketValue)}`;
}

type ApiCacheEntry<T> = {
  expiresAt: number;
  data: T;
};

const _apiCache = new Map<string, ApiCacheEntry<unknown>>();
const _apiInflight = new Map<string, Promise<unknown>>();

function requestJson(path: string, headers?: Record<string, string>) {
  const requestKey = `${path}::${headers?.Authorization ?? ""}`;
  const existing = _apiInflight.get(requestKey);
  if (existing) return existing;
  const request = fetch(path, { headers })
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .finally(() => {
      if (_apiInflight.get(requestKey) === request) _apiInflight.delete(requestKey);
    });
  _apiInflight.set(requestKey, request);
  return request;
}

function apiCacheTtl(path: string) {
  if (path.includes("/api/strategies")) return 600_000;
  if (path.includes("/api/hot-stocks")) return 30_000;
  if (path.includes("/api/market-overview")) return 14_000;
  if (path.includes("/api/bars")) return 55_000;
  if (path.includes("/api/symbol-search")) return 55_000;
  return 55_000;
}

function readApiCache<T>(path: string): T | null {
  const entry = _apiCache.get(path) as ApiCacheEntry<T> | undefined;
  if (!entry || entry.expiresAt <= Date.now()) return null;
  return entry.data;
}

function writeApiCache<T>(path: string, data: T) {
  _apiCache.set(path, { data, expiresAt: Date.now() + apiCacheTtl(path) });
}

function prewarmCache(token: string, market: string) {
  const paths = [
    withMarket(apiPath("/api/market-overview"), market),
    withMarket(apiPath("/api/hot-stocks"), market),
    apiPath("/api/strategies"),
    apiPath("/api/portfolio-summary"),
  ];
  paths.forEach((path) => {
    if (readApiCache<unknown>(path)) return;
    requestJson(path)
      .then((payload) => {
        writeApiCache(path, payload);
      })
      .catch(() => undefined);
  });
  if (token) {
    const holdingsPath = apiPath("/api/holdings");
    requestJson(holdingsPath, { Authorization: `Bearer ${token}` })
      .then((payload) => {
        writeApiCache(`${holdingsPath}::${token}::0`, payload);
      })
      .catch(() => undefined);
  }
}

function cnNumber(value: number, digits = 2) {
  return Number.isFinite(value) ? value.toLocaleString("zh-CN", { maximumFractionDigits: digits }) : "-";
}

function signedPct(value: number) {
  const sign = value > 0 ? "+" : "";
  return `${sign}${cnNumber(value, 2)}%`;
}

function pctDecimal(value: number) {
  return `${value > 0 ? "+" : ""}${(value * 100).toFixed(2)}%`;
}

function useApi<T>(path: string, fallback: T, refreshKey = 0) {
  const cached = path ? readApiCache<T>(path) : null;
  const [data, setData] = useState<T>(cached ?? fallback);
  const [loading, setLoading] = useState(Boolean(path) && !cached);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!path) {
      setLoading(false);
      setError("");
      return;
    }
    const cachedPayload = readApiCache<T>(path);
    if (cachedPayload && refreshKey === 0) {
      setData(cachedPayload);
      setLoading(false);
      setError("");
      return;
    }
    let alive = true;
    setLoading(true);
    requestJson(path)
      .then((payload) => {
        if (!alive) return;
        writeApiCache(path, payload as T);
        setData(payload as T);
        setError("");
      })
      .catch((err: unknown) => {
        if (!alive) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "请求失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [path, refreshKey]);

  return { data, setData, loading, error };
}

function useAuthedApi<T>(path: string, fallback: T, token: string, reloadKey = 0) {
  const cacheKey = token ? `${path}::${token}::${reloadKey}` : "";
  const cached = cacheKey ? readApiCache<T>(cacheKey) : null;
  const [data, setData] = useState<T>(cached ?? fallback);
  const [loading, setLoading] = useState(Boolean(token) && !cached);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!token) {
      setData(fallback);
      setLoading(false);
      setError("");
      return;
    }

    const cachedPayload = readApiCache<T>(cacheKey);
    if (cachedPayload) {
      setData(cachedPayload);
      setLoading(false);
      setError("");
      return;
    }
    let alive = true;
    setLoading(true);
    requestJson(path, { Authorization: `Bearer ${token}` })
      .then((payload) => {
        if (!alive) return;
        writeApiCache(cacheKey, payload as T);
        setData(payload as T);
        setError("");
      })
      .catch((err: unknown) => {
        if (!alive) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "请求失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [cacheKey, path, reloadKey, token]);

  return { data, setData, loading, error };
}

function useAuth(): AuthState {
  const [token, setToken] = useState(() => localStorage.getItem("aquant_token") || "");
  const [account, setAccount] = useState<Account | null>(() => {
    const raw = localStorage.getItem("aquant_account");
    return raw ? (JSON.parse(raw) as Account) : null;
  });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function login(username: string, password: string) {
    setBusy(true);
    setMessage("登录中...");
    try {
      const response = await fetch(apiPath("/api/login"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "登录失败");
      localStorage.setItem("aquant_token", payload.token);
      localStorage.setItem("aquant_account", JSON.stringify(payload.account));
      setToken(payload.token);
      setAccount(payload.account);
      setMessage(`已登录：${payload.account.username}`);
    } catch (err: unknown) {
      setMessage(err instanceof Error ? err.message : "登录失败");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  function logout() {
    localStorage.removeItem("aquant_token");
    localStorage.removeItem("aquant_account");
    setToken("");
    setAccount(null);
    setMessage("已退出账号");
  }

  return { token, account, busy, message, login, logout, setMessage };
}

function useStockSearch(query: string, market: string) {
  const deferred = useDeferredValue(query.trim());
  const path = deferred ? withMarket(`${apiPath("/api/symbol-search")}?q=${encodeURIComponent(deferred)}`, market) : "";
  return useApi<{ items: SearchItem[] }>(path, { items: [] });
}

function normalizeSearchDisplay(item: SearchItem) {
  return `${item.name} (${item.symbol})`;
}

function SingleStockPicker({
  value,
  onChange,
  onSelect,
  placeholder,
  buttonLabel,
  market,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  onSelect: (item: SearchItem) => void;
  placeholder: string;
  buttonLabel: string;
  market: string;
  disabled?: boolean;
}) {
  const search = useStockSearch(value, market);
  const suggestions = value.trim() ? search.data.items : [];

  function submit() {
    if (suggestions.length > 0) {
      onSelect(suggestions[0]);
    }
  }

  return (
    <div className="picker-block">
      <div className="search-row">
        <input
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              submit();
            }
          }}
          placeholder={placeholder}
        />
        <button onClick={submit} disabled={disabled || !value.trim()}>
          {buttonLabel}
        </button>
      </div>
      {value.trim() && search.loading ? <div className="panel-note">搜索中…</div> : null}
      {suggestions.length > 0 ? (
        <div className="result-list compact">
          {suggestions.map((item) => (
            <button key={item.symbol} onClick={() => onSelect(item)}>
              <strong>{item.symbol}</strong>
              <span>{item.name}</span>
              <em>{item.market}</em>
            </button>
          ))}
        </div>
      ) : null}
      {value.trim() && !search.loading && suggestions.length === 0 ? <div className="panel-note">没有找到匹配股票，请试试代码、简称或全名。</div> : null}
    </div>
  );
}

function MultiStockPicker({
  query,
  onQueryChange,
  selected,
  onAdd,
  onRemove,
  market,
  buttonLabel = "添加",
}: {
  query: string;
  onQueryChange: (value: string) => void;
  selected: SearchItem[];
  onAdd: (item: SearchItem) => void;
  onRemove: (symbol: string) => void;
  market: string;
  buttonLabel?: string;
}) {
  const search = useStockSearch(query, market);
  const suggestions = query.trim() ? search.data.items : [];

  function addFirst() {
    if (suggestions.length > 0) onAdd(suggestions[0]);
  }

  return (
    <div className="picker-block">
      <div className="search-row">
        <input
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              addFirst();
            }
          }}
          placeholder={market === "us" ? "输入股票代码或名称，如 AAPL / NVIDIA" : "输入股票代码或名称，加入列表"}
        />
        <button onClick={addFirst} disabled={!query.trim()}>
          {buttonLabel}
        </button>
      </div>
      {selected.length > 0 ? (
        <div className="selected-chips">
          {selected.map((item) => (
            <button key={item.symbol} className="chip" onClick={() => onRemove(item.symbol)}>
              <span>{item.name}</span>
              <strong>{item.symbol}</strong>
            </button>
          ))}
        </div>
      ) : null}
      {query.trim() && search.loading ? <div className="panel-note">搜索中…</div> : null}
      {suggestions.length > 0 ? (
        <div className="result-list compact">
          {suggestions.map((item) => (
            <button key={item.symbol} onClick={() => onAdd(item)}>
              <strong>{item.symbol}</strong>
              <span>{item.name}</span>
              <em>{item.market}</em>
            </button>
          ))}
        </div>
      ) : null}
      {query.trim() && !search.loading && suggestions.length === 0 ? <div className="panel-note">没有找到匹配股票，请试试代码、简称或全名。</div> : null}
    </div>
  );
}

function CandlestickChart({ bars }: { bars: BarRow[] }) {
  const latestBars = bars.slice(-48);
  const high = latestBars.length ? Math.max(...latestBars.map((item) => item.high)) : 1;
  const low = latestBars.length ? Math.min(...latestBars.map((item) => item.low)) : 0;

  function y(value: number) {
    if (high === low) return 50;
    return ((high - value) / (high - low)) * 100;
  }

  return (
    <div className="candlestick-chart">
      {latestBars.map((item) => {
        const isUp = item.close >= item.open;
        const top = y(Math.max(item.open, item.close));
        const bottom = y(Math.min(item.open, item.close));
        const bodyHeight = Math.max(3, bottom - top);
        const wickTop = y(item.high);
        const wickBottom = y(item.low);
        return (
          <div key={item.date} className="candle" title={`${item.date} O:${item.open} H:${item.high} L:${item.low} C:${item.close}`}>
            <span className={`wick ${isUp ? "up" : "down"}`} style={{ top: `${wickTop}%`, height: `${Math.max(4, wickBottom - wickTop)}%` }} />
            <span className={`body ${isUp ? "up" : "down"}`} style={{ top: `${top}%`, height: `${bodyHeight}%` }} />
          </div>
        );
      })}
    </div>
  );
}

function EquityLineChart({ values, labels = [], color = "#315e8a" }: { values: number[]; labels?: string[]; color?: string }) {
  if (!values.length) return <div className="empty-state">暂无曲线数据</div>;
  const width = 900;
  const height = 240;
  const pad = 22;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max === min ? 1 : max - min;
  const points = values.map((value, index) => {
    const x = pad + (index / Math.max(values.length - 1, 1)) * (width - pad * 2);
    const y = height - pad - ((value - min) / range) * (height - pad * 2);
    return `${x},${y}`;
  }).join(" ");
  const end = points.split(" ").at(-1)?.split(",").map(Number) ?? [width - pad, height / 2];
  const area = `${pad},${height - pad} ${points} ${width - pad},${height - pad}`;
  return (
    <div className="line-chart" title={labels.length ? `${labels[0]} - ${labels[labels.length - 1]}` : undefined}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="净值曲线">
        {[0.25, 0.5, 0.75].map((ratio) => <line key={ratio} x1={pad} x2={width - pad} y1={height * ratio} y2={height * ratio} className="chart-grid-line" />)}
        <polygon points={area} fill={color} opacity="0.08" />
        <polyline points={points} fill="none" stroke={color} strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={end[0]} cy={end[1]} r="4" fill={color} />
      </svg>
      <div className="line-chart-axis"><span>{labels[0] ?? "起点"}</span><strong>{cnNumber(values[values.length - 1], 2)}</strong><span>{labels[labels.length - 1] ?? "最新"}</span></div>
    </div>
  );
}

function MobileNavV2({
  active,
  setActive,
  items,
}: {
  active: string;
  setActive: (value: string) => void;
  items: NavItem[];
}) {
  return (
    <div className="mobile-nav">
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <button key={item.id} className={active === item.id ? "active" : ""} onClick={() => setActive(item.id)}>
            <Icon size={18} />
            <span>{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function DataCenterV2({ market }: { market: string }) {
  const [query, setQuery] = useState("平安银行");
  const [selectedSymbol, setSelectedSymbol] = useState("000001.SZ");
  const [selectedName, setSelectedName] = useState("平安银行");
  const [barsPath, setBarsPath] = useState(withMarket(apiPath("/api/bars?symbol=000001.SZ"), market));
  const bars = useApi<BarsPayload>(barsPath, {
    symbol: selectedSymbol,
    quote: { latestDate: null, latestClose: 0, change: 0, changePct: 0, open: 0, high: 0, low: 0, volume: 0, amount: 0, ma5: 0, ma20: 0 },
    bars: [],
  });

  return (
    <section className="stack">
      <Panel title="搜索股票">
        <SingleStockPicker
          value={query}
          onChange={setQuery}
          onSelect={(item) => {
            setSelectedSymbol(item.symbol);
            setSelectedName(item.name);
            setQuery(normalizeSearchDisplay(item));
            setBarsPath(withMarket(`${apiPath("/api/bars")}?symbol=${encodeURIComponent(item.symbol)}`, market));
          }}
          placeholder="输入代码或名称，直接选择股票"
          buttonLabel="搜索"
          market={market}
        />
      </Panel>
      <Panel title={`K 线：${selectedName} ${selectedSymbol}${market === "us" ? " / 美股模式" : ""}`} loading={bars.loading} error={bars.error}>
        <div className="quote-strip">
          <Metric title="最新价" value={cnNumber(bars.data.quote.latestClose)} hint={bars.data.quote.latestDate ?? "等待数据"} />
          <Metric title="涨跌幅" value={pctDecimal(bars.data.quote.changePct)} hint={`涨跌额 ${cnNumber(bars.data.quote.change)}`} />
          <Metric title="开盘" value={cnNumber(bars.data.quote.open)} hint={`最高 ${cnNumber(bars.data.quote.high)}`} />
          <Metric title="最低" value={cnNumber(bars.data.quote.low)} hint={`成交量 ${cnNumber(bars.data.quote.volume, 0)}`} />
        </div>
        <div className="panel-note">{bars.data.isReal ? `Real data · ${bars.data.dataSource ?? "provider"}` : "No real data"}</div>
        <CandlestickChart bars={bars.data.bars} />
        <table>
          <thead>
            <tr>
              <th>日期</th>
              <th>开盘</th>
              <th>最高</th>
              <th>最低</th>
              <th>收盘</th>
              <th>成交量</th>
            </tr>
          </thead>
          <tbody>
            {bars.data.bars.slice(-8).reverse().map((item) => (
              <tr key={item.date}>
                <td>{item.date}</td>
                <td>{cnNumber(item.open)}</td>
                <td>{cnNumber(item.high)}</td>
                <td>{cnNumber(item.low)}</td>
                <td>{cnNumber(item.close)}</td>
                <td>{cnNumber(item.volume, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function EngineSummary({ analysis }: { analysis: StrategyAnalysis }) {
  const score = (value: number | null | undefined) => value == null ? "--" : cnNumber(value, 1);
  const quality = analysis.data_quality?.status === "partial" ? "部分数据" : analysis.data_quality?.status === "ok" ? "已校验" : "待校验";
  const confidenceScore = typeof analysis.confidence === "number" ? analysis.confidence : analysis.confidence?.score;
  const guidance = typeof analysis.position_guidance === "string" ? analysis.position_guidance : analysis.position_guidance?.suggested_position_max == null ? "等待数据" : `建议仓位 ${(analysis.position_guidance.suggested_position_min ?? 0) * 100}% - ${(analysis.position_guidance.suggested_position_max ?? 0) * 100}%`;
  return (
    <div className="engine-summary">
      <div className="engine-header">
        <div>
          <span className="eyebrow">A股三层策略引擎</span>
          <strong>{analysis.action_label || analysis.action || "等待分析"}</strong>
        </div>
        <div className="engine-badges">
          <span className="status-pill">市场 {analysis.market_regime || "--"}</span>
          <span className="status-pill">置信度 {score(confidenceScore)}</span>
        </div>
      </div>
      <div className="engine-score-grid">
        <Metric title="机会分" value={score(analysis.opportunity_score)} hint="最终机会评分" />
        <Metric title="短线机会" value={score(analysis.short_score)} hint="动量 / 突破 / 量能" />
        <Metric title="中线趋势" value={score(analysis.trend_score)} hint="均线 / 趋势质量" />
        <Metric title="风险分" value={score(analysis.risk_score)} hint="越高风险越大" />
      </div>
      <div className="engine-guidance">
        <strong>仓位建议：{guidance}</strong>
        <span>{analysis.engine_reason || analysis.reason}</span>
      </div>
      <div className="condition-grid">
        <div>
          <h4>通过条件</h4>
          {(analysis.passed_conditions || []).length ? analysis.passed_conditions?.map((item) => <span className="condition pass" key={item}>{item}</span>) : <span className="condition muted">暂无</span>}
        </div>
        <div>
          <h4>未通过条件 / 风险标签</h4>
          {(analysis.failed_conditions || []).concat(analysis.risk_tags || []).length ? (analysis.failed_conditions || []).concat(analysis.risk_tags || []).map((item) => <span className="condition fail" key={item}>{item}</span>) : <span className="condition muted">暂无</span>}
        </div>
      </div>
      <div className="research-meta">
        <span>数据：{analysis.data_source || "--"}</span>
        <span>截至：{analysis.data_as_of || analysis.signal_date || "--"}</span>
        <span>质量：{quality}</span>
        <span>策略版本：{analysis.strategy_version || "--"}</span>
      </div>
    </div>
  );
}

function StrategyCenterV2({ market }: { market: string }) {
  const strategies = useApi<{ items: Strategy[] }>(apiPath("/api/strategies"), { items: [] });
  const [query, setQuery] = useState("平安银行");
  const [symbol, setSymbol] = useState("000001.SZ");
  const [strategy, setStrategy] = useState("双均线趋势策略");
  const [analysisPath, setAnalysisPath] = useState("");
  const [consensusPath, setConsensusPath] = useState("");
  const analysis = useApi<StrategyAnalysis | Record<string, never>>(analysisPath || apiPath("/api/strategies"), {});
  const consensus = useApi<ConsensusPayload | Record<string, never>>(consensusPath || apiPath("/api/strategies"), {});

  function runStrategy() {
    setAnalysisPath(withMarket(`${apiPath("/api/strategy-analysis")}?symbol=${encodeURIComponent(symbol)}&strategy=${encodeURIComponent(strategy)}`, market));
    setConsensusPath(
      market === "us" ? withMarket(`${apiPath("/api/consensus")}?symbol=${encodeURIComponent(symbol)}&days=220`, market) : "",
    );
  }

  return (
    <section className="stack">
      <Panel title="策略应用">
        <SingleStockPicker
          value={query}
          onChange={setQuery}
          onSelect={(item) => {
            setSymbol(item.symbol);
            setQuery(normalizeSearchDisplay(item));
          }}
          placeholder="输入代码或名称，选择要运行策略的股票"
          buttonLabel="搜索"
          market={market}
        />
        <div className="strategy-form">
          <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
            {strategies.data.items.map((item) => (
              <option key={item.name} value={item.name}>{strategyDisplayName(item)}</option>
            ))}
          </select>
          <button onClick={runStrategy}>
            运行策略
          </button>
        </div>
        {"action" in analysis.data ? (
          <div className="analysis-card">
            <strong>{analysis.data.action}</strong>
            <span>{analysis.data.reason}</span>
            <em>
              {analysis.data.symbol} / {analysis.data.strategy}
            </em>
          </div>
        ) : null}
        {"action_code" in analysis.data ? <EngineSummary analysis={analysis.data as StrategyAnalysis} /> : null}
        {market === "us" && "counts" in consensus.data ? (
          <div className="analysis-card consensus-card">
            <strong>32策略共识：{consensus.data.action}</strong>
            <span>
              bull={consensus.data.counts.bull} / bear={consensus.data.counts.bear} / neutral={consensus.data.counts.neutral}，
              评分 {consensus.data.score}，达到 28 票就是强买入或强卖出。
            </span>
            <div className="vote-grid">
              {consensus.data.votes.slice(0, 32).map((vote) => (
                <em key={vote.name} className={`vote-${vote.direction}`}>
                  {vote.group} · {vote.name} · {vote.direction}: {vote.reason}
                </em>
              ))}
            </div>
          </div>
        ) : null}
      </Panel>
      <Panel title="策略库" loading={strategies.loading} error={strategies.error}>
        <div className="strategy-list">
          {strategies.data.items.map((item) => (
            <article key={item.name}>
              <span>{item.type}</span>
              <h3>{strategyDisplayName(item)}</h3>
              <p>{item.description}</p>
              <div>
                {item.signals.map((signal) => (
                  <em key={signal}>{signal}</em>
                ))}
              </div>
            </article>
          ))}
        </div>
      </Panel>
    </section>
  );
}

function ScreenerV2({ market }: { market: string }) {
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<SearchItem[]>([]);
  const [path, setPath] = useState("");
  const payload = useApi<{ items: ScreenerRow[] }>(path, { items: [] });

  function addItem(item: SearchItem) {
    setSelected((current) => (current.some((entry) => entry.symbol === item.symbol) ? current : [...current, item]));
    setQuery("");
  }

  function removeItem(symbol: string) {
    setSelected((current) => current.filter((item) => item.symbol !== symbol));
  }

  function run() {
    const symbols = selected.map((item) => item.symbol).join(",");
    setPath(withMarket(`${apiPath("/api/screener")}?symbols=${encodeURIComponent(symbols)}`, market));
  }

  return (
    <section className="stack">
      <Panel title="股票筛选器">
        <MultiStockPicker query={query} onQueryChange={setQuery} selected={selected} onAdd={addItem} onRemove={removeItem} market={market} buttonLabel="搜索并添加" />
        <div className="panel-note">支持按名称和代码添加自选股票，再对你的候选池运行真实日线筛选。</div>
        <button className="primary-wide" onClick={run} disabled={selected.length === 0}>
          运行筛选
        </button>
      </Panel>
      <Panel title="筛选结果" loading={payload.loading} error={payload.error}>
        <table>
          <thead>
            <tr>
              <th>机会分</th>
              <th>短线</th>
              <th>中线</th>
              <th>风险</th>
              <th>排序</th>
              <th>代码</th>
              <th>名称</th>
              <th>分数</th>
              <th>最新价</th>
              <th>涨跌幅</th>
              <th>信号</th>
              <th>原因</th>
            </tr>
          </thead>
          <tbody>
            {payload.data.items.map((item, index) => (
              <tr key={item.symbol}>
                <td>{item.opportunityScore == null ? item.score : cnNumber(item.opportunityScore, 1)}</td>
                <td>{item.shortScore == null ? "--" : cnNumber(item.shortScore, 1)}</td>
                <td>{item.trendScore == null ? "--" : cnNumber(item.trendScore, 1)}</td>
                <td className={(item.riskScore ?? 0) >= 65 ? "down" : ""}>{item.riskScore == null ? "--" : cnNumber(item.riskScore, 1)}</td>
                <td>{index + 1}</td>
                <td>{item.symbol}</td>
                <td>{item.name}</td>
                <td>{item.score}</td>
                <td>{cnNumber(item.latestClose)}</td>
                <td className={item.changePct >= 0 ? "up" : "down"}>{signedPct(item.changePct)}</td>
                <td>{item.signal}</td>
                <td>{item.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function SignalReviewV2() {
  const [symbol, setSymbol] = useState("");
  const [path, setPath] = useState(apiPath("/api/research/signals?limit=50"));
  const payload = useApi<{ items: SignalSnapshot[] }>(path, { items: [] });
  const model = useApi<ModelStatusPayload>(apiPath("/api/research/model-status"), { model: { status: "not_trained" } });

  function search() {
    const query = symbol.trim().toUpperCase();
    setPath(apiPath(`/api/research/signals?limit=50${query ? `&symbol=${encodeURIComponent(query)}` : ""}`));
  }

  return (
    <section className="stack">
      <Panel title="信号复盘">
        <div className="panel-note">
          {model.data.model.status === "candidate"
            ? `候选模型已生成，样本 ${model.data.model.sample_count ?? 0} 条，仍需人工审核后才能进入评分链路。`
            : `学习状态：已采集特征与真实结果，当前样本 ${model.data.model.sample_count ?? 0}/${model.data.model.required_samples ?? 200}，达到门槛后自动训练候选模型。`}
        </div>
        <div className="search-row">
          <input value={symbol} onChange={(event) => setSymbol(event.target.value)} placeholder="输入股票代码，可留空查看全部" />
          <button onClick={search}>查询</button>
        </div>
        <div className="panel-note">这里展示策略运行时保存的真实信号快照，不代表已经下单；后续结果会在交易日回填。</div>
      </Panel>
      <Panel title="历史信号" loading={payload.loading} error={payload.error}>
        {payload.data.items.length === 0 ? <div className="empty-state">暂无信号记录，请先运行一次 A 股策略。</div> : (
          <div className="signal-review-list">
            {payload.data.items.map((item) => {
              const outcome = item.outcomes[0];
              return (
                <article key={item.id} className="signal-review-item">
                  <div className="signal-review-head">
                    <div>
                      <strong>{item.symbol}</strong>
                      <span>{item.signal_date} · {item.action_code}</span>
                    </div>
                    <span className="status-pill">{item.data_source}</span>
                  </div>
                  <div className="signal-score-row">
                    <span>机会 {cnNumber(item.opportunity_score ?? 0, 1)}</span>
                    <span>短线 {cnNumber(item.short_score ?? 0, 1)}</span>
                    <span>中线 {cnNumber(item.trend_score ?? 0, 1)}</span>
                    <span>风险 {cnNumber(item.risk_score ?? 0, 1)}</span>
                    <span>置信度 {cnNumber(item.confidence_score ?? 0, 1)}</span>
                  </div>
                  <div className="research-meta">
                    <span>数据截至：{item.data_as_of}</span>
                    <span>策略版本：{item.strategy_version}</span>
                    <span>参数版本：{item.parameter_version}</span>
                    {outcome ? <span>第 {outcome.horizon_days} 日收益：{pctDecimal(Number(outcome.future_return ?? 0))}</span> : <span>结果待回填</span>}
                  </div>
                  <div className="condition-grid">
                    <div><h4>通过条件</h4>{item.passed_conditions.length ? item.passed_conditions.map((value) => <span className="condition pass" key={value}>{value}</span>) : <span className="condition muted">暂无</span>}</div>
                    <div><h4>未通过 / 风险标签</h4>{item.failed_conditions.concat(item.risk_tags).length ? item.failed_conditions.concat(item.risk_tags).map((value) => <span className="condition fail" key={value}>{value}</span>) : <span className="condition muted">暂无</span>}</div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </Panel>
    </section>
  );
}

function BacktestV2({ market }: { market: string }) {
  const strategies = useApi<{ items: Strategy[] }>(apiPath("/api/strategies"), { items: [] });
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<SearchItem[]>([]);
  const [strategy, setStrategy] = useState("双均线趋势策略");
  const [days, setDays] = useState("220");
  const [activeSymbol, setActiveSymbol] = useState("000001.SZ");
  const [backtestPath, setBacktestPath] = useState("");
  const [optimizerPath, setOptimizerPath] = useState("");
  const [batchRows, setBatchRows] = useState<
    { symbol: string; name: string; totalReturn: number; maxDrawdown: number; trades: number; winRate: number }[]
  >([]);
  const backtest = useApi<BacktestPayload>(backtestPath, { symbol: activeSymbol, strategy, metrics: {}, equity: [], trades: [] });
  const optimizer = useApi<OptimizerPayload>(optimizerPath, { symbol: activeSymbol, results: [] });
  const curve = backtest.data.equity.slice(-60);

  function addItem(item: SearchItem) {
    setSelected((current) => (current.some((entry) => entry.symbol === item.symbol) ? current : [...current, item]));
    setActiveSymbol(item.symbol);
    setQuery("");
  }

  function removeItem(symbol: string) {
    setSelected((current) => current.filter((item) => item.symbol !== symbol));
    if (activeSymbol === symbol) {
      const next = selected.find((item) => item.symbol !== symbol);
      setActiveSymbol(next?.symbol ?? "000001.SZ");
    }
  }

  function run(symbol: string) {
    setActiveSymbol(symbol);
    setBacktestPath(withMarket(`${apiPath("/api/backtest")}?symbol=${encodeURIComponent(symbol)}&strategy=${encodeURIComponent(strategy)}&days=${encodeURIComponent(days)}`, "cn"));
    setOptimizerPath(withMarket(`${apiPath("/api/optimizer")}?symbol=${encodeURIComponent(symbol)}&days=${encodeURIComponent(days)}`, "cn"));
  }

  async function runBatch() {
    if (selected.length === 0) return;
    const firstSymbol = activeSymbol || selected[0].symbol;
    run(firstSymbol);
    const rows = await Promise.all(
      selected.map(async (item) => {
        const response = await fetch(
          withMarket(`${apiPath("/api/backtest")}?symbol=${encodeURIComponent(item.symbol)}&strategy=${encodeURIComponent(strategy)}&days=${encodeURIComponent(days)}`, market),
        );
        const payload = (await response.json()) as BacktestPayload;
        return {
          symbol: item.symbol,
          name: item.name,
          totalReturn: Number(payload.metrics.totalReturn ?? 0),
          maxDrawdown: Number(payload.metrics.maxDrawdown ?? 0),
          trades: Number(payload.metrics.trades ?? 0),
          winRate: Number(payload.metrics.winRate ?? 0),
        };
      }),
    );
    setBatchRows(rows);
  }

  return (
    <section className="stack">
      <Panel title="回测系统">
        <MultiStockPicker query={query} onQueryChange={setQuery} selected={selected} onAdd={addItem} onRemove={removeItem} market={market} buttonLabel="搜索并添加" />
        <div className="strategy-form">
          <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
            {strategies.data.items.map((item) => (
              <option key={item.name} value={item.name}>{strategyDisplayName(item)}</option>
            ))}
          </select>
          <input value={days} onChange={(event) => setDays(event.target.value)} placeholder="回测天数" />
        </div>
        {backtest.data.dataSource ? (
          <div className="research-meta backtest-meta">
            <span>数据源：{backtest.data.dataSource}</span>
            <span>数据截至：{backtest.data.dataAsOf || "--"}</span>
            <span>基准收益：{pctDecimal(Number(backtest.data.metrics.benchmarkReturn ?? 0))}</span>
            <span>超额收益：{pctDecimal(Number(backtest.data.metrics.excessReturn ?? 0))}</span>
            <span>估算成本：{cnNumber(Number(backtest.data.metrics.transactionCost ?? 0), 4)}</span>
            <span>策略版本：{backtest.data.strategyVersion || "--"}</span>
          </div>
        ) : null}
        {selected.length > 0 ? (
          <div className="selected-chips run-list">
            {selected.map((item) => (
              <button key={item.symbol} className={`chip ${activeSymbol === item.symbol ? "active" : ""}`} onClick={() => run(item.symbol)}>
                <span>{item.name}</span>
                <strong>{item.symbol}</strong>
              </button>
            ))}
          </div>
        ) : null}
        <div className="action-row">
          <button className="primary-wide" onClick={() => run(activeSymbol)} disabled={selected.length === 0}>
            运行当前股票回测
          </button>
          <button className="ghost-button" onClick={runBatch} disabled={selected.length === 0}>
            批量回测已选股票
          </button>
        </div>
      </Panel>
      <div className="grid four">
        <Metric title="区间收益" value={pctDecimal(Number(backtest.data.metrics.totalReturn ?? 0))} hint="策略净值收益" />
        <Metric title="最大回撤" value={pctDecimal(Number(backtest.data.metrics.maxDrawdown ?? 0))} hint="净值曲线回撤" />
        <Metric title="交易次数" value={cnNumber(Number(backtest.data.metrics.trades ?? 0), 0)} hint="仓位切换次数" />
        <Metric title="胜率" value={pctDecimal(Number(backtest.data.metrics.winRate ?? 0))} hint={`当前股票 ${backtest.data.symbol || activeSymbol}`} />
      </div>
      <Panel title="净值曲线 / 回撤曲线" loading={backtest.loading} error={backtest.error}>
        <EquityLineChart values={curve.map((item) => item.equity)} labels={curve.map((item) => item.date)} />
      </Panel>
      <Panel title="参数优化" loading={optimizer.loading} error={optimizer.error}>
        <table>
          <thead>
            <tr>
              <th>短均线</th>
              <th>长均线</th>
              <th>收益</th>
              <th>交易次数</th>
            </tr>
          </thead>
          <tbody>
            {optimizer.data.results.map((item) => (
              <tr key={`${item.shortWindow}-${item.longWindow}`}>
                <td>MA{item.shortWindow}</td>
                <td>MA{item.longWindow}</td>
                <td className={item.returnPct >= 0 ? "up" : "down"}>{pctDecimal(item.returnPct)}</td>
                <td>{item.trades}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <Panel title="批量回测结果">
        <table>
          <thead>
            <tr>
              <th>代码</th>
              <th>名称</th>
              <th>区间收益</th>
              <th>最大回撤</th>
              <th>交易次数</th>
              <th>胜率</th>
            </tr>
          </thead>
          <tbody>
            {batchRows.map((item) => (
              <tr key={item.symbol}>
                <td>{item.symbol}</td>
                <td>{item.name}</td>
                <td className={item.totalReturn >= 0 ? "up" : "down"}>{pctDecimal(item.totalReturn)}</td>
                <td className={item.maxDrawdown >= 0 ? "up" : "down"}>{pctDecimal(item.maxDrawdown)}</td>
                <td>{cnNumber(item.trades, 0)}</td>
                <td>{pctDecimal(item.winRate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function Shell() {
  const auth = useAuth();
  const [introAccepted, setIntroAccepted] = useState(() => {
    try {
      return localStorage.getItem(INTRO_CONSENT_KEY) === "true";
    } catch {
      return false;
    }
  });
  const [active, setActive] = useState("dashboard");
  const [market, setMarket] = useState<"a-share" | "us">("a-share");
  const grouped = useMemo(() => {
    return navItems.reduce<Record<string, NavItem[]>>((acc, item) => {
      acc[item.group] = [...(acc[item.group] || []), item];
      return acc;
    }, {});
  }, [auth.token]);
  const activeLabel = navItems.find((item) => item.id === active)?.label ?? "仪表盘";

  useEffect(() => {
    prewarmCache(auth.token, market);
  }, [auth.token, market]);

  function acceptIntro() {
    try {
      localStorage.setItem(INTRO_CONSENT_KEY, "true");
      setIntroAccepted(true);
    } catch {
      auth.setMessage("使用说明确认保存失败，请刷新后重试");
    }
  }

  return (
    <div className="app">
      {!introAccepted ? <IntroConsentModal onAccept={acceptIntro} /> : null}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">AQ</div>
          <div>
            <strong>AQuant</strong>
            <span>A股研究终端</span>
          </div>
        </div>
        <div className="market-switch">
          <button className={market === "a-share" ? "selected" : ""} onClick={() => setMarket("a-share")}>
            A股
          </button>
          <button className={market === "us" ? "selected" : ""} onClick={() => setMarket("us")}>
            美股
          </button>
        </div>
        {auth.account ? (
          <div className="account-box">
            <strong>{auth.account.username}</strong>
            <span>{auth.account.role === "admin" ? "管理员" : "研究账户"}</span>
            <button className="ghost-button" onClick={auth.logout}>
              <LogOut size={16} />
              退出账号
            </button>
          </div>
        ) : (
          <div className="account-box muted">
            <strong>公开访客</strong>
            <span>登录后可用持仓、自选股、日记和后台</span>
          </div>
        )}
        <nav>
          {Object.entries(grouped).map(([group, items]) => (
            <div className="nav-group" key={group}>
              <div className="nav-title">{group}</div>
              {items.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.id}
                    className={`nav-item ${active === item.id ? "active" : ""}`}
                    onClick={() => setActive(item.id)}
                  >
                    <Icon size={18} />
                    <span>{item.label}</span>
                    <ChevronRight size={16} />
                  </button>
                );
              })}
            </div>
          ))}
        </nav>
      </aside>
      <main className="main">
        <header className="topbar">
          <div>
            <span className="eyebrow">AQuant Fast Terminal</span>
            <h1>{activeLabel}</h1>
          </div>
          <div className="topbar-actions">
            {auth.account ? <span className="account-pill">{auth.account.username}</span> : null}
            <div className="status-pill">
              <Activity size={16} />
              辅助分析模式
            </div>
          </div>
        </header>
        <Content active={active} market={market} auth={auth} />
      </main>
      <MobileNavV2 active={active} setActive={setActive} items={navItems} />
    </div>
  );
}

function IntroConsentModal({ onAccept }: { onAccept: () => void }) {
  return (
    <div className="intro-modal-backdrop">
      <section className="intro-modal" role="dialog" aria-modal="true" aria-labelledby="intro-consent-title">
        <span className="eyebrow">首次进入</span>
        <h2 id="intro-consent-title">使用说明</h2>
        <div className="intro-modal-body">
          <h3>1. 系统定位</h3>
          <p>AQuant 只提供 A 股量化辅助分析，不自动下单、不代客交易。</p>

          <h3>2. 数据与信号</h3>
          <p>行情、K 线、策略和回测依赖当前数据源，可能存在延迟、缺口或修正；请先查看数据源和更新时间。</p>

          <h3>3. 登录后功能</h3>
          <p>公开页面可查看行情、策略和回测；登录后才会读取持仓、风险、自选股和交易日记。</p>

          <h3>4. 风险提示</h3>
          <p>所有信号仅供研究参考，不构成投资建议，也不承诺收益。请确认已理解以上内容后继续。</p>
        </div>
        <button className="intro-modal-button" onClick={onAccept}>
          我已阅读并同意
        </button>
      </section>
    </div>
  );
}

function MobileNav({
  active,
  setActive,
  items,
}: {
  active: string;
  setActive: (value: string) => void;
  items: NavItem[];
}) {
  return (
    <div className="mobile-nav">
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <button key={item.id} className={active === item.id ? "active" : ""} onClick={() => setActive(item.id)}>
            <Icon size={18} />
            <span>{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function ScanCenter({ market }: { market: string }) {
  const [symbols, setSymbols] = useState(market === "us" ? "AAPL,MSFT,NVDA" : "000001.SZ,600519.SH,300750.SZ");
  const [path, setPath] = useState("");
  const result = useApi<{ items: Record<string, any>[] }>(path, { items: [] });
  return (
    <section className="stack">
      <Panel title="每日真实策略扫描" loading={result.loading} error={result.error}>
        <div className="search-row"><input value={symbols} onChange={(event) => setSymbols(event.target.value)} placeholder="输入代码，逗号分隔" /><button onClick={() => setPath(withMarket(`${apiPath("/api/screener")}?symbols=${encodeURIComponent(symbols)}`, market))}>运行扫描</button></div>
        <div className="panel-note">使用真实日 K 计算趋势、均线和量价信号；数据源失败会逐只标记原因。</div>
        <div className="scan-results"><table><thead><tr><th>代码</th><th>名称</th><th>分数</th><th>信号</th><th>原因</th></tr></thead><tbody>{result.data.items.map((item) => <tr key={String(item.symbol)}><td>{item.symbol}</td><td>{item.name}</td><td>{item.score}</td><td>{item.signal}</td><td>{item.reason}</td></tr>)}</tbody></table></div>
      </Panel>
    </section>
  );
}

function EquityCurvePanel({ auth }: { auth: AuthState }) {
  const result = useAuthedApi<{ status: string; items: { date: string; total_asset: number }[]; message?: string }>(apiPath("/api/equity-curve"), { status: "unavailable", items: [], message: "暂无历史快照" }, auth.token);
  const values = result.data.items.map((item) => item.total_asset);
  return (
    <section className="stack">
      <Panel title="资金曲线与持仓盈亏" loading={result.loading} error={result.error}>
        <div className="panel-note">{result.data.status === "ok" ? "真实持仓快照" : result.data.message}</div>
        {values.length ? <EquityLineChart values={values} labels={result.data.items.map((item) => item.date)} color="#23836f" /> : <div className="empty-state">登录并打开持仓页后，会记录真实资金快照。</div>}
      </Panel>
    </section>
  );
}

function IntradayCenter({ market }: { market: string }) {
  const [frequency, setFrequency] = useState("5m");
  const path = withMarket(`${apiPath("/api/intraday-bars")}?symbol=${market === "us" ? "AAPL" : "000001.SZ"}&frequency=${frequency}`, market);
  const result = useApi<Record<string, any>>(path, { status: "unavailable", bars: [], frequency, message: "等待数据" });
  return (
    <section className="stack">
      <Panel title="分时与分钟 K 线" loading={result.loading} error={result.error}>
        <div className="segmented-control">
          {["1m", "5m", "15m", "30m", "60m"].map((item) => (
            <button key={item} className={frequency === item ? "active" : ""} onClick={() => setFrequency(item)}>{item}</button>
          ))}
        </div>
        <div className="panel-note">{result.data.status === "ok" ? `真实数据 · ${result.data.dataSource}` : result.data.message}</div>
        {result.data.status === "ok" ? <CandlestickChart bars={result.data.bars ?? []} /> : <div className="empty-state">当前数据源暂未提供该分钟周期，日 K 线仍可在数据中心查看。</div>}
      </Panel>
    </section>
  );
}

function ResearchPanel({ kind, market }: { kind: "sector" | "fundamentals" | "flows"; market: string }) {
  const [query, setQuery] = useState(kind === "fundamentals" ? "600519.SH" : "");
  const [submitted, setSubmitted] = useState(query);
  const path = kind === "sector"
    ? withMarket(`${apiPath("/api/sector-analysis")}?query=${encodeURIComponent(submitted)}`, market)
    : kind === "fundamentals"
      ? withMarket(`${apiPath("/api/fundamentals")}?symbol=${encodeURIComponent(submitted || "600519.SH")}`, market)
      : withMarket(`${apiPath("/api/market-flows")}?kind=longhu`, market);
  const result = useApi<Record<string, any>>(path, { status: "unavailable", items: [], message: "请输入并搜索" });
  const nested = result.data.data ?? {};
  const incomeRows = result.data.income?.data?.item ?? [];
  const rows = result.data.items ?? (kind === "flows" ? nested.stock_items ?? [] : kind === "fundamentals" ? incomeRows : nested.items ?? []);
  return (
    <section className="stack">
      <Panel title={kind === "sector" ? "行业与概念" : kind === "fundamentals" ? "财务与估值" : "资金数据"} loading={result.loading} error={result.error}>
        {kind !== "flows" ? <div className="search-row"><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={kind === "fundamentals" ? "输入股票代码" : "输入行业或概念"} /><button onClick={() => setSubmitted(query)}>搜索</button></div> : null}
        <div className="panel-note">{result.data.status === "ok" ? `真实数据 · ${result.data.dataSource}` : result.data.message}</div>
        {kind === "fundamentals" && rows.length ? <table className="research-table"><thead><tr><th>报告期</th><th>营业收入</th><th>净利润</th><th>每股收益</th></tr></thead><tbody>{rows.slice(0, 8).map((item: Record<string, any>, index: number) => <tr key={String(item.period_end_ms ?? item.fiscal_year ?? index)}><td>{item.fiscal_year ?? item.period ?? "-"}</td><td>{item.operating_income == null ? "-" : cnNumber(Number(item.operating_income) / 100000000)} 亿</td><td>{item.net_profit == null ? "-" : cnNumber(Number(item.net_profit) / 100000000)} 亿</td><td>{item.basic_eps == null ? "-" : cnNumber(Number(item.basic_eps))}</td></tr>)}</tbody></table> : null}
        {kind !== "fundamentals" && rows.length ? <table className="research-table"><thead><tr><th>代码</th><th>名称</th><th>{kind === "flows" ? "净流入" : "涨跌/排名"}</th></tr></thead><tbody>{rows.slice(0, 30).map((item: Record<string, any>, index: number) => <tr key={String(item.thscode ?? item.ticker ?? index)}><td>{item.thscode ?? item.ticker ?? "-"}</td><td>{item.name ?? item.stock_name ?? "-"}</td><td>{item.change == null && item.net_value == null && item.rank == null ? "-" : item.change != null ? signedPct(Number(item.change) * 100) : item.net_value != null ? `${cnNumber(Number(item.net_value) / 100000000)} 亿` : item.rank}</td></tr>)}</tbody></table> : null}
        {result.data.status !== "ok" ? <div className="empty-state">暂无可用真实数据</div> : null}
      </Panel>
    </section>
  );
}

function AlertsCenter({ auth }: { auth: AuthState }) {
  const alerts = useAuthedApi<{ status: string; items: Record<string, any>[] }>(apiPath("/api/alerts"), { status: "", items: [] }, auth.token);
  const [symbol, setSymbol] = useState("000001.SZ");
  const [kind, setKind] = useState("price_above");
  const [threshold, setThreshold] = useState("10");
  async function add() {
    const response = await fetch(apiPath("/api/alerts"), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth.token}` }, body: JSON.stringify({ symbol, kind, threshold: Number(threshold) }) });
    if (response.ok) alerts.setData(await response.json());
  }
  return (
    <section className="stack">
      <Panel title="提醒中心" loading={alerts.loading} error={alerts.error}>
        <div className="search-row"><input value={symbol} onChange={(event) => setSymbol(event.target.value)} placeholder="股票代码" /><select value={kind} onChange={(event) => setKind(event.target.value)}><option value="price_above">价格高于</option><option value="price_below">价格低于</option></select><input value={threshold} onChange={(event) => setThreshold(event.target.value)} /><button onClick={add}>添加提醒</button></div>
        <table><thead><tr><th>股票</th><th>条件</th><th>阈值</th><th>状态</th></tr></thead><tbody>{alerts.data.items.map((item) => <tr key={String(item.id)}><td>{item.name || item.symbol}</td><td>{item.kind}</td><td>{item.threshold}</td><td>{item.enabled ? "已启用" : "已暂停"}</td></tr>)}</tbody></table>
      </Panel>
    </section>
  );
}

function Content({ active, market, auth }: { active: string; market: string; auth: AuthState }) {
  if (active === "dashboard") return <Dashboard market={market} token={auth.token} />;
  if (active === "data") return <DataCenterV2 market={market} />;
  if (active === "screener") return <ScreenerV2 market={market} />;
  if (active === "strategy") return <StrategyCenterV2 market={market} />;
  if (active === "signals") return <SignalReviewV2 />;
  if (active === "backtest") return <BacktestV2 market={market} />;
  if (active === "portfolio") return <Portfolio auth={auth} />;
  if (active === "risk") return <RiskControl auth={auth} />;
  if (active === "watchlist") return <Watchlist auth={auth} />;
  if (active === "journal") return <Journal auth={auth} />;
  if (active === "admin") return <Admin auth={auth} />;
  return <SettingsCenter auth={auth} market={market} />;
}

function Dashboard({ market, token }: { market: string; token: string }) {
  const [marketTick, setMarketTick] = useState(0);
  const [portfolioTick, setPortfolioTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setMarketTick((value) => value + 1), 30_000);
    return () => window.clearInterval(timer);
  }, []);
  const overview = useApi<{ items: MarketItem[]; updated_at: number; data_source?: string; is_real?: boolean }>(withMarket(apiPath("/api/market-overview"), market), {
    items: [],
    updated_at: 0,
    data_source: "Unknown",
    is_real: false,
  }, marketTick);
  const hot = useApi<{ items: HotStock[]; updated_at: number; data_source?: string; is_real?: boolean }>(withMarket(apiPath("/api/hot-stocks"), market), { items: [], updated_at: 0, data_source: "Unknown", is_real: false });
  const publicSummary = useApi<Record<string, number | string>>(apiPath("/api/portfolio-summary"), {});
  const privateSummary = useAuthedApi<PortfolioPayload>(apiPath("/api/holdings"), { summary: {}, holdings: [], advice: [] }, token, portfolioTick);

  useEffect(() => {
    if (!token) return;
    const timer = window.setInterval(() => setPortfolioTick((value) => value + 1), 30_000);
    return () => window.clearInterval(timer);
  }, [token]);

  const summary = token ? privateSummary.data.summary : publicSummary.data;

  return (
    <section className="stack">
      <div className="hero">
        <div>
          <span className="eyebrow">{market === "us" ? "美股研究" : "A股行情"}</span>
          <h2>实时市场、策略、回测和持仓一屏联动</h2>
          <p>公开行情所有人都能看；登录后自动接入你的持仓分析、自选股池、交易日记和后台账号能力。</p>
        </div>
        <div className="hero-grid">
          <Metric title="总资产" value={token ? String(summary.totalAsset ?? "-") : "登录后查看"} hint={token ? "按持仓与最新价滚动估算" : "登录后读取真实持仓"} />
          <Metric title="累计收益" value={token ? String(summary.totalPnl ?? "-") : "登录后查看"} hint={token && summary.pnlPct ? pctDecimal(Number(summary.pnlPct)) : "登录后按持仓成本计算"} />
          <Metric title="持仓数量" value={token ? String(summary.holdingCount ?? "-") : "登录后查看"} hint={token ? "按股数统计，不再按手数录入" : "登录后可管理持仓"} />
          <Metric title="风险评分" value={token ? String(summary.riskScore ?? "-") : "登录后查看"} hint={token ? "组合集中度、盈亏和止损线综合评分" : "登录后可查看风险"} />
        </div>
      </div>
      <div className="grid two">
        <Panel title="市场概览" loading={overview.loading} error={overview.error}>
          <div className="panel-note">
            {overview.data.is_real ? "实时数据" : "备用数据"} · 数据源：{overview.data.data_source ?? "Unknown"} · 每 30 秒只刷新指数数字。更新时间：
            {overview.data.updated_at ? new Date(overview.data.updated_at * 1000).toLocaleTimeString("zh-CN") : "-"}
          </div>
          <div className="market-grid">
            {overview.data.items.map((item) => (
              <div className="quote-card" key={item.name}>
                <span>{item.name}</span>
                <strong>{cnNumber(item.price)}</strong>
                <em className={item.pct >= 0 ? "up" : "down"}>{signedPct(item.pct)}</em>
                <small>成交额 {cnNumber(item.amount)} 亿</small>
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="创业板热门涨跌" loading={hot.loading} error={hot.error}>
          <table>
            <thead>
              <tr>
                <th>代码</th>
                <th>名称</th>
                <th>最新价</th>
                <th>涨跌幅</th>
              </tr>
            </thead>
            <tbody>
              {hot.data.items.map((item) => (
                <tr key={item.symbol}>
                  <td>{item.symbol}</td>
                  <td>{item.name}</td>
                  <td>{cnNumber(item.price)}</td>
                  <td className={item.pct >= 0 ? "up" : "down"}>{signedPct(item.pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </section>
  );
}

function DataCenter({ market }: { market: string }) {
  const [query, setQuery] = useState("000001");
  const [submitted, setSubmitted] = useState("000001");
  const [selectedSymbol, setSelectedSymbol] = useState("000001.SZ");
  const [barsPath, setBarsPath] = useState(withMarket(apiPath("/api/bars?symbol=000001.SZ"), market));
  const search = useApi<{ items: SearchItem[] }>(`${apiPath("/api/symbol-search")}?q=${encodeURIComponent(submitted)}`, { items: [] });
  const bars = useApi<BarsPayload>(barsPath, {
    symbol: selectedSymbol,
    quote: { latestDate: null, latestClose: 0, change: 0, changePct: 0, open: 0, high: 0, low: 0, volume: 0, amount: 0, ma5: 0, ma20: 0 },
    bars: [],
  });
  const latestBars = bars.data.bars.slice(-40);

  return (
    <section className="stack">
      <Panel title="搜索股票">
        <div className="search-row">
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="输入代码或名称" />
          <button onClick={() => setSubmitted(query)}>搜索</button>
        </div>
        <div className="result-list">
          {search.data.items.map((item) => (
            <button
              key={item.symbol}
              onClick={() => {
                setSelectedSymbol(item.symbol);
                setQuery(item.name);
                setBarsPath(withMarket(`${apiPath("/api/bars")}?symbol=${encodeURIComponent(item.symbol)}`, market));
              }}
            >
              <strong>{item.symbol}</strong>
              <span>{item.name}</span>
              <em>{market === "us" ? "美股接口下阶段接入" : item.market}</em>
            </button>
          ))}
        </div>
      </Panel>
      <Panel title={`K线模块：${selectedSymbol}`} loading={bars.loading} error={bars.error}>
        <div className="quote-strip">
          <Metric title="最新价" value={cnNumber(bars.data.quote.latestClose)} hint={bars.data.quote.latestDate ?? "等待数据"} />
          <Metric title="涨跌幅" value={pctDecimal(bars.data.quote.changePct)} hint={`涨跌额 ${cnNumber(bars.data.quote.change)}`} />
          <Metric title="MA5" value={cnNumber(bars.data.quote.ma5)} hint="短线趋势" />
          <Metric title="MA20" value={cnNumber(bars.data.quote.ma20)} hint="中期趋势" />
        </div>
        <div className="mini-chart">
          {latestBars.map((item) => {
            const highs = latestBars.map((bar) => bar.high);
            const lows = latestBars.map((bar) => bar.low);
            const high = highs.length ? Math.max(...highs) : 1;
            const low = lows.length ? Math.min(...lows) : 0;
            const height = high === low ? 30 : Math.max(8, ((item.close - low) / (high - low)) * 86 + 8);
            return <span key={item.date} title={`${item.date} 收盘 ${item.close}`} style={{ height: `${height}%` }} />;
          })}
        </div>
        <table>
          <thead>
            <tr>
              <th>日期</th>
              <th>开盘</th>
              <th>最高</th>
              <th>最低</th>
              <th>收盘</th>
              <th>成交量</th>
            </tr>
          </thead>
          <tbody>
            {bars.data.bars.slice(-8).reverse().map((item) => (
              <tr key={item.date}>
                <td>{item.date}</td>
                <td>{cnNumber(item.open)}</td>
                <td>{cnNumber(item.high)}</td>
                <td>{cnNumber(item.low)}</td>
                <td>{cnNumber(item.close)}</td>
                <td>{cnNumber(item.volume, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function StrategyCenter() {
  const strategies = useApi<{ items: Strategy[] }>(apiPath("/api/strategies"), { items: [] });
  const [symbol, setSymbol] = useState("000001.SZ");
  const [strategy, setStrategy] = useState("双均线趋势策略");
  const [analysisPath, setAnalysisPath] = useState("");
  const analysis = useApi<StrategyAnalysis | Record<string, never>>(analysisPath || apiPath("/api/strategies"), {});

  return (
    <section className="stack">
      <Panel title="策略应用">
        <div className="strategy-form">
          <input value={symbol} onChange={(event) => setSymbol(event.target.value.toUpperCase())} placeholder="股票代码" />
          <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
            {strategies.data.items.map((item) => (
              <option key={item.name}>{item.name}</option>
            ))}
          </select>
          <button onClick={() => setAnalysisPath(withMarket(`${apiPath("/api/strategy-analysis")}?symbol=${encodeURIComponent(symbol)}&strategy=${encodeURIComponent(strategy)}`, "cn"))}>
            运行策略
          </button>
        </div>
        {"action" in analysis.data ? (
          <div className="analysis-card">
            <strong>{analysis.data.action}</strong>
            <span>{analysis.data.reason}</span>
            <em>
              {analysis.data.symbol} / {analysis.data.strategy}
            </em>
          </div>
        ) : null}
      </Panel>
      <Panel title="策略库" loading={strategies.loading} error={strategies.error}>
        <div className="strategy-list">
          {strategies.data.items.map((item) => (
            <article key={item.name}>
              <span>{item.type}</span>
              <h3>{item.name}</h3>
              <p>{item.description}</p>
              <div>
                {item.signals.map((signal) => (
                  <em key={signal}>{signal}</em>
                ))}
              </div>
            </article>
          ))}
        </div>
      </Panel>
    </section>
  );
}

function Screener() {
  const [symbols, setSymbols] = useState("000001.SZ,600519.SH,300750.SZ,300059.SZ,002402.SZ");
  const [path, setPath] = useState("");
  const payload = useApi<{ items: ScreenerRow[] }>(path, { items: [] });

  return (
    <section className="stack">
      <Panel title="股票筛选器">
        <div className="search-row">
          <input value={symbols} onChange={(event) => setSymbols(event.target.value)} placeholder="输入股票代码，多个用逗号分隔" />
          <button onClick={() => setPath(`${apiPath("/api/screener")}?symbols=${encodeURIComponent(symbols)}`)}>运行筛选</button>
        </div>
        <div className="panel-note">按真实日 K 计算趋势、均线和短线强弱评分；默认跑常看的 A 股候选池。</div>
      </Panel>
      <Panel title="筛选结果" loading={payload.loading} error={payload.error}>
        <table>
          <thead>
            <tr>
              <th>排序</th>
              <th>代码</th>
              <th>名称</th>
              <th>分数</th>
              <th>最新价</th>
              <th>涨跌幅</th>
              <th>信号</th>
              <th>原因</th>
            </tr>
          </thead>
          <tbody>
            {payload.data.items.map((item, index) => (
              <tr key={item.symbol}>
                <td>{index + 1}</td>
                <td>{item.symbol}</td>
                <td>{item.name}</td>
                <td>{item.score}</td>
                <td>{cnNumber(item.latestClose)}</td>
                <td className={item.changePct >= 0 ? "up" : "down"}>{signedPct(item.changePct)}</td>
                <td>{item.signal}</td>
                <td>{item.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function Backtest() {
  const strategies = useApi<{ items: Strategy[] }>(apiPath("/api/strategies"), { items: [] });
  const [symbol, setSymbol] = useState("000001.SZ");
  const [strategy, setStrategy] = useState("双均线趋势策略");
  const [days, setDays] = useState("220");
  const [backtestPath, setBacktestPath] = useState("");
  const [optimizerPath, setOptimizerPath] = useState("");
  const backtest = useApi<BacktestPayload>(backtestPath, { symbol: symbol, strategy, metrics: {}, equity: [], trades: [] });
  const optimizer = useApi<OptimizerPayload>(optimizerPath, { symbol, results: [] });
  const curve = backtest.data.equity.slice(-60);

  function run() {
    setBacktestPath(withMarket(`${apiPath("/api/backtest")}?symbol=${encodeURIComponent(symbol)}&strategy=${encodeURIComponent(strategy)}&days=${encodeURIComponent(days)}`, "cn"));
    setOptimizerPath(withMarket(`${apiPath("/api/optimizer")}?symbol=${encodeURIComponent(symbol)}&days=${encodeURIComponent(days)}`, "cn"));
  }

  return (
    <section className="stack">
      <Panel title="回测系统">
        <div className="strategy-form">
          <input value={symbol} onChange={(event) => setSymbol(event.target.value.toUpperCase())} placeholder="股票代码" />
          <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
            {strategies.data.items.map((item) => (
              <option key={item.name}>{item.name}</option>
            ))}
          </select>
          <button onClick={run}>运行回测</button>
        </div>
        <div className="search-row">
          <input value={days} onChange={(event) => setDays(event.target.value)} placeholder="回测天数" />
          <button onClick={run}>参数优化</button>
        </div>
      </Panel>
      <div className="grid four">
        <Metric title="区间收益" value={pctDecimal(Number(backtest.data.metrics.totalReturn ?? 0))} hint="策略净值收益" />
        <Metric title="最大回撤" value={pctDecimal(Number(backtest.data.metrics.maxDrawdown ?? 0))} hint="净值曲线回撤" />
        <Metric title="交易次数" value={cnNumber(Number(backtest.data.metrics.trades ?? 0), 0)} hint="仓位切换次数" />
        <Metric title="胜率" value={pctDecimal(Number(backtest.data.metrics.winRate ?? 0))} hint="持仓日胜率" />
      </div>
      <Panel title="净值曲线 / 回撤曲线" loading={backtest.loading} error={backtest.error}>
        <div className="mini-chart">
          {curve.map((item) => {
            const values = curve.map((row) => row.equity);
            const max = values.length ? Math.max(...values, 1) : 1;
            const min = values.length ? Math.min(...values, 1) : 1;
            const height = max === min ? 30 : Math.max(8, ((item.equity - min) / (max - min)) * 86 + 8);
            return <span key={item.date} title={`${item.date} 净值 ${item.equity}`} style={{ height: `${height}%` }} />;
          })}
        </div>
        <table>
          <thead>
            <tr>
              <th>日期</th>
              <th>净值</th>
              <th>回撤</th>
              <th>仓位</th>
            </tr>
          </thead>
          <tbody>
            {backtest.data.equity.slice(-8).reverse().map((item) => (
              <tr key={item.date}>
                <td>{item.date}</td>
                <td>{cnNumber(item.equity, 4)}</td>
                <td className="down">{pctDecimal(item.drawdown)}</td>
                <td>{pctDecimal(item.position)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <Panel title="参数优化" loading={optimizer.loading} error={optimizer.error}>
        <table>
          <thead>
            <tr>
              <th>短均线</th>
              <th>长均线</th>
              <th>收益</th>
              <th>交易次数</th>
            </tr>
          </thead>
          <tbody>
            {optimizer.data.results.map((item) => (
              <tr key={`${item.shortWindow}-${item.longWindow}`}>
                <td>MA{item.shortWindow}</td>
                <td>MA{item.longWindow}</td>
                <td className={item.returnPct >= 0 ? "up" : "down"}>{pctDecimal(item.returnPct)}</td>
                <td>{item.trades}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function Portfolio({ auth }: { auth: AuthState }) {
  const CODE = "股票代码";
  const NAME = "股票名称";
  const COST = "成本价";
  const LAST = "当前价";
  const QTY = "持仓股数";
  const PNL = "浮动盈亏";
  const PNL_PCT = "盈亏比例";
  const WEIGHT = "仓位占比";
  const RISK = "风险评分";
  const TAKE = "止盈价";
  const STOP = "止损价";
  const NOTE = "备注";
  const SAFE = "保守建议";
  const AGGR = "进攻建议";
  const REASON = "原因";

  const [reloadKey, setReloadKey] = useState(0);
  const [searchQuery, setSearchQuery] = useState("平安银行");
  const [editingSymbol, setEditingSymbol] = useState("");
  const [form, setForm] = useState({
    symbol: "000001.SZ",
    name: "平安银行",
    costPrice: "10",
    quantity: "100",
    takeProfitPrice: "",
    stopLossPrice: "",
    note: "",
  });
  const portfolio = useAuthedApi<PortfolioPayload>(apiPath("/api/holdings"), { summary: {}, holdings: [], advice: [] }, auth.token, reloadKey);

  function resetForm() {
    setEditingSymbol("");
    setSearchQuery("");
    setForm({
      symbol: "000001.SZ",
      name: "平安银行",
      costPrice: "10",
      quantity: "100",
      takeProfitPrice: "",
      stopLossPrice: "",
      note: "",
    });
  }

  function startEdit(item: HoldingRow) {
    const symbol = String(item[CODE as keyof HoldingRow] ?? "");
    const name = String(item[NAME as keyof HoldingRow] ?? "");
    setEditingSymbol(symbol);
    setSearchQuery(`${name} (${symbol})`);
    setForm({
      symbol,
      name,
      costPrice: String(item[COST as keyof HoldingRow] ?? ""),
      quantity: String(item[QTY as keyof HoldingRow] ?? ""),
      takeProfitPrice: item[TAKE as keyof HoldingRow] ? String(item[TAKE as keyof HoldingRow]) : "",
      stopLossPrice: item[STOP as keyof HoldingRow] ? String(item[STOP as keyof HoldingRow]) : "",
      note: String(item[NOTE as keyof HoldingRow] ?? ""),
    });
  }

  async function saveHolding() {
    auth.setMessage(editingSymbol ? "更新持仓中..." : "保存持仓中...");
    try {
      const response = await fetch(apiPath("/api/holdings"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth.token}` },
        body: JSON.stringify({
          symbol: form.symbol,
          name: form.name,
          costPrice: Number(form.costPrice),
          quantity: Number(form.quantity),
          takeProfitPrice: form.takeProfitPrice ? Number(form.takeProfitPrice) : null,
          stopLossPrice: form.stopLossPrice ? Number(form.stopLossPrice) : null,
          note: form.note,
        }),
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "保存失败");
      portfolio.setData(payload as PortfolioPayload);
      setReloadKey((value) => value + 1);
      auth.setMessage(editingSymbol ? `已更新 ${form.name} 持仓` : `已新增 ${form.name} 持仓`);
      setEditingSymbol(form.symbol);
    } catch (err: unknown) {
      auth.setMessage(err instanceof Error ? err.message : "保存失败");
    }
  }

  async function deleteHolding(symbol: string) {
    auth.setMessage(`删除 ${symbol} 中...`);
    try {
      const response = await fetch(`${apiPath("/api/holdings")}?symbol=${encodeURIComponent(symbol)}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${auth.token}` },
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "删除失败");
      portfolio.setData(payload as PortfolioPayload);
      if (editingSymbol === symbol) resetForm();
      auth.setMessage(`已删除 ${symbol}`);
    } catch (err: unknown) {
      auth.setMessage(err instanceof Error ? err.message : "删除失败");
    }
  }

  if (!auth.token) {
    return <LoginPanel title="登录持仓分析" auth={auth} />;
  }

  return (
    <section className="stack">
      <div className="grid four">
        <Metric title="总资产" value={cnNumber(Number(portfolio.data.summary.totalAsset ?? 0))} hint="按当前价估算" />
        <Metric title="累计收益" value={cnNumber(Number(portfolio.data.summary.totalPnl ?? 0))} hint={pctDecimal(Number(portfolio.data.summary.pnlPct ?? 0))} />
        <Metric title="持仓股数" value={cnNumber(Number(portfolio.data.summary.holdingCount ?? 0), 0)} hint="按股数统计" />
        <Metric title="风险评分" value={String(portfolio.data.summary.riskScore ?? "-")} hint="持仓风险引擎" />
      </div>
      <Panel title={`持仓管理：${auth.account?.username ?? "-"}`} loading={portfolio.loading} error={portfolio.error}>
        <SingleStockPicker
          value={searchQuery}
          onChange={setSearchQuery}
          onSelect={(item) => {
            setSearchQuery(normalizeSearchDisplay(item));
            setForm((current) => ({ ...current, symbol: item.symbol, name: item.name }));
          }}
          placeholder="输入股票代码或名称，自动匹配后选择"
          buttonLabel="搜索"
          market="cn"
        />
        <div className="holding-form">
          <input value={form.symbol} onChange={(event) => setForm({ ...form, symbol: event.target.value.toUpperCase() })} placeholder="股票代码" />
          <input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="股票名称" />
          <input value={form.costPrice} onChange={(event) => setForm({ ...form, costPrice: event.target.value })} placeholder="成本价" />
          <input value={form.quantity} onChange={(event) => setForm({ ...form, quantity: event.target.value })} placeholder="持仓股数" />
          <input value={form.takeProfitPrice} onChange={(event) => setForm({ ...form, takeProfitPrice: event.target.value })} placeholder="止盈价" />
          <input value={form.stopLossPrice} onChange={(event) => setForm({ ...form, stopLossPrice: event.target.value })} placeholder="止损价" />
          <input value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} placeholder="备注" />
          <div className="action-row">
            <button onClick={saveHolding}>{editingSymbol ? "更新持仓" : "保存持仓"}</button>
            <button className="ghost-button" onClick={resetForm}>重置表单</button>
          </div>
        </div>
        {auth.message ? (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>{auth.message}</span>
          </div>
        ) : null}
        <table>
          <thead>
            <tr>
              <th>代码</th>
              <th>名称</th>
              <th>成本</th>
              <th>现价</th>
              <th>股数</th>
              <th>盈亏</th>
              <th>风险</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {portfolio.data.holdings.map((item) => {
              const symbol = String(item[CODE as keyof HoldingRow] ?? "");
              return (
                <tr key={symbol}>
                  <td>{symbol}</td>
                  <td>{String(item[NAME as keyof HoldingRow] ?? "")}</td>
                  <td>{cnNumber(Number(item[COST as keyof HoldingRow] ?? 0))}</td>
                  <td>{cnNumber(Number(item[LAST as keyof HoldingRow] ?? 0))}</td>
                  <td>{cnNumber(Number(item[QTY as keyof HoldingRow] ?? 0), 0)}</td>
                  <td className={Number(item[PNL as keyof HoldingRow] ?? 0) >= 0 ? "up" : "down"}>{cnNumber(Number(item[PNL as keyof HoldingRow] ?? 0))}</td>
                  <td>{String(item[RISK as keyof HoldingRow] ?? "")}</td>
                  <td>
                    <div className="table-actions">
                      <button className="table-button" onClick={() => startEdit(item)}>更新</button>
                      <button className="table-button danger" onClick={() => deleteHolding(symbol)}>
                        <Trash2 size={14} />
                        删除
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>
      <Panel title="持仓策略分析">
        <div className="advice-list">
          {portfolio.data.advice.map((item) => (
            <article key={String(item[CODE as keyof AdviceRow] ?? "")}>
              <strong>{String(item[NAME as keyof AdviceRow] ?? "")}</strong>
              <span>{String(item[CODE as keyof AdviceRow] ?? "")}</span>
              <em>保守：{String(item[SAFE as keyof AdviceRow] ?? "")}</em>
              <em>进攻：{String(item[AGGR as keyof AdviceRow] ?? "")}</em>
              <p>{String(item[REASON as keyof AdviceRow] ?? "")}</p>
            </article>
          ))}
        </div>
      </Panel>
    </section>
  );
}

function explainHoldingRisk(item: HoldingRow) {
  const LAST = "当前价";
  const PNL_PCT = "盈亏比例";
  const WEIGHT = "仓位占比";
  const RISK = "风险评分";
  const STOP = "止损价";
  const reasons: string[] = [];
  const risk = Number(item[RISK as keyof HoldingRow] ?? 0);
  const weight = Number(item[WEIGHT as keyof HoldingRow] ?? 0);
  const pnlPct = Number(item[PNL_PCT as keyof HoldingRow] ?? 0);
  const last = Number(item[LAST as keyof HoldingRow] ?? 0);
  const stop = Number(item[STOP as keyof HoldingRow] ?? 0);
  if (risk >= 80) reasons.push("风险评分已经进入高风险区间");
  else if (risk >= 65) reasons.push("风险评分偏高，需要更密切地看仓位和止损");
  if (weight >= 0.3) reasons.push(`单票仓位占比 ${pctDecimal(weight)}，集中度偏高`);
  else if (weight >= 0.2) reasons.push(`单票仓位占比 ${pctDecimal(weight)}，对组合波动影响较大`);
  if (pnlPct <= -0.15) reasons.push(`当前浮亏 ${pctDecimal(pnlPct)}，回撤已经比较深`);
  if (stop > 0) {
    if (last <= stop) reasons.push(`现价 ${cnNumber(last)} 已跌破止损价 ${cnNumber(stop)}`);
    else if ((last - stop) / stop <= 0.03) reasons.push(`现价距离止损价只剩约 ${pctDecimal((last - stop) / stop)}，需要严密观察`);
  } else {
    reasons.push("还没有设置止损价");
  }
  if (reasons.length === 0) reasons.push("当前仓位、盈亏和止损距离都还在可控范围内");
  return reasons.join("；");
}

function RiskControl({ auth }: { auth: AuthState }) {
  const RISK = "风险评分";
  const WEIGHT = "仓位占比";
  const STOP = "止损价";
  const LAST = "当前价";
  const CODE = "股票代码";
  const NAME = "股票名称";
  const portfolio = useAuthedApi<PortfolioPayload>(apiPath("/api/holdings"), { summary: {}, holdings: [], advice: [] }, auth.token);

  if (!auth.token) {
    return <LoginPanel title="登录风险控制" auth={auth} />;
  }

  const highRisk = portfolio.data.holdings.filter((item) => Number(item[RISK as keyof HoldingRow] ?? 0) >= 70);
  const stopLossWatch = portfolio.data.holdings.filter((item) => typeof item[STOP as keyof HoldingRow] === "number" && Number(item[LAST as keyof HoldingRow] ?? 0) <= Number(item[STOP as keyof HoldingRow] ?? 0) * 1.03);
  const concentrated = portfolio.data.holdings.filter((item) => Number(item[WEIGHT as keyof HoldingRow] ?? 0) >= 0.25);

  return (
    <section className="stack">
      <div className="grid four">
        <Metric title="组合风险分" value={String(portfolio.data.summary.riskScore ?? "-")} hint="集中度 + 盈亏 + 止损线" />
        <Metric title="高风险个股" value={String(highRisk.length)} hint="风险评分 >= 70" />
        <Metric title="止损观察" value={String(stopLossWatch.length)} hint="接近或跌破止损价" />
        <Metric title="仓位集中" value={String(concentrated.length)} hint="单票仓位占比 >= 25%" />
      </div>
      <Panel title="风险提示" loading={portfolio.loading} error={portfolio.error}>
        <div className="advice-list">
          {portfolio.data.holdings.map((item) => (
            <article key={String(item[CODE as keyof HoldingRow] ?? "")}>
              <strong>{String(item[NAME as keyof HoldingRow] ?? "")}</strong>
              <span>
                风险评分 {String(item[RISK as keyof HoldingRow] ?? "")} / 仓位 {pctDecimal(Number(item[WEIGHT as keyof HoldingRow] ?? 0))}
              </span>
              <em>{item[STOP as keyof HoldingRow] ? `止损价 ${cnNumber(Number(item[STOP as keyof HoldingRow]))}` : "未设置止损"}</em>
              <p>{explainHoldingRisk(item)}</p>
            </article>
          ))}
        </div>
      </Panel>
    </section>
  );
}

function Watchlist({ auth }: { auth: AuthState }) {
  const [form, setForm] = useState({ symbol: "300750.SZ", name: "宁德时代", tag: "策略候选池" });
  const watchlist = useAuthedApi<WatchlistPayload>(apiPath("/api/watchlist"), { items: [] }, auth.token);

  async function saveWatchlist() {
    auth.setMessage("保存观察池中...");
    try {
      const response = await fetch(apiPath("/api/watchlist"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth.token}` },
        body: JSON.stringify(form),
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "保存失败");
      watchlist.setData(payload as WatchlistPayload);
      auth.setMessage(`已加入观察池：${form.symbol}`);
    } catch (err: unknown) {
      auth.setMessage(err instanceof Error ? err.message : "保存失败");
    }
  }

  async function deleteWatchlist(symbol: string) {
    auth.setMessage(`删除 ${symbol} 中...`);
    try {
      const response = await fetch(`${apiPath("/api/watchlist")}?symbol=${encodeURIComponent(symbol)}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${auth.token}` },
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "删除失败");
      watchlist.setData(payload as WatchlistPayload);
      auth.setMessage(`已移出观察池：${symbol}`);
    } catch (err: unknown) {
      auth.setMessage(err instanceof Error ? err.message : "删除失败");
    }
  }

  if (!auth.token) {
    return <LoginPanel title="登录观察池 / 自选股" auth={auth} />;
  }

  return (
    <section className="stack">
      <Panel title="观察池 / 自选股">
        <div className="holding-form">
          <input value={form.symbol} onChange={(event) => setForm({ ...form, symbol: event.target.value.toUpperCase() })} placeholder="股票代码" />
          <input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="股票名称" />
          <input value={form.tag} onChange={(event) => setForm({ ...form, tag: event.target.value })} placeholder="标签：我的自选 / 策略候选池" />
          <button onClick={saveWatchlist}>加入观察池</button>
        </div>
        <div className="panel-note">支持按账号保存观察池、策略候选池、强势股池、黑名单等分类。</div>
        {auth.message ? (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>{auth.message}</span>
          </div>
        ) : null}
      </Panel>
      <Panel title="当前观察池" loading={watchlist.loading} error={watchlist.error}>
        <table>
          <thead>
            <tr>
              <th>代码</th>
              <th>名称</th>
              <th>标签</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {watchlist.data.items.map((item) => (
              <tr key={item.id}>
                <td>{item.symbol}</td>
                <td>{item.name}</td>
                <td>{item.tag || "-"}</td>
                <td>
                  <button className="table-button danger" onClick={() => deleteWatchlist(item.symbol)}>
                    <Trash2 size={14} />
                    删除
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function Journal({ auth }: { auth: AuthState }) {
  const [form, setForm] = useState({ symbol: "000001.SZ", title: "交易复盘", content: "买入理由、风险点、执行纪律和复盘结论。" });
  const journal = useAuthedApi<{ items: JournalEntry[] }>(apiPath("/api/journal"), { items: [] }, auth.token);

  async function saveJournal() {
    try {
      const response = await fetch(apiPath("/api/journal"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth.token}` },
        body: JSON.stringify(form),
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "保存失败");
      journal.setData(payload);
      auth.setMessage("交易日记已保存");
    } catch (err: unknown) {
      auth.setMessage(err instanceof Error ? err.message : "保存失败");
    }
  }

  if (!auth.token) {
    return <LoginPanel title="登录交易日记" auth={auth} />;
  }

  return (
    <section className="stack">
      <Panel title="记录交易日记">
        <div className="holding-form">
          <input value={form.symbol} onChange={(event) => setForm({ ...form, symbol: event.target.value.toUpperCase() })} placeholder="股票代码" />
          <input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="标题" />
          <input value={form.content} onChange={(event) => setForm({ ...form, content: event.target.value })} placeholder="内容" />
          <button onClick={saveJournal}>保存日记</button>
        </div>
        {auth.message ? (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>{auth.message}</span>
          </div>
        ) : null}
      </Panel>
      <Panel title="历史交易日记" loading={journal.loading} error={journal.error}>
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>代码</th>
              <th>标题</th>
              <th>内容</th>
            </tr>
          </thead>
          <tbody>
            {journal.data.items.map((item) => (
              <tr key={item.id}>
                <td>{item.created_at}</td>
                <td>{item.symbol}</td>
                <td>{item.title}</td>
                <td>{item.content}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function Admin({ auth }: { auth: AuthState }) {
  const [newAccount, setNewAccount] = useState({ username: "", password: "", role: "user" });
  const accounts = useAuthedApi<AccountPayload>(apiPath("/api/admin/accounts"), { items: [] }, auth.token);

  async function createAccount() {
    try {
      const response = await fetch(apiPath("/api/admin/accounts"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth.token}` },
        body: JSON.stringify(newAccount),
      });
      const payload = await response.json();
      if (!payload.ok) throw new Error(payload.message || "创建失败");
      accounts.setData(payload);
      auth.setMessage(`账号已创建：${newAccount.username}`);
      setNewAccount({ username: "", password: "", role: "user" });
    } catch (err: unknown) {
      auth.setMessage(err instanceof Error ? err.message : "创建失败");
    }
  }

  if (!auth.token) {
    return <LoginPanel title="管理员登录" auth={auth} />;
  }

  return (
    <section className="stack">
      <Panel title="开通账号">
        <div className="holding-form">
          <input value={newAccount.username} onChange={(event) => setNewAccount({ ...newAccount, username: event.target.value })} placeholder="新账号" />
          <input value={newAccount.password} type="password" onChange={(event) => setNewAccount({ ...newAccount, password: event.target.value })} placeholder="初始密码" />
          <select value={newAccount.role} onChange={(event) => setNewAccount({ ...newAccount, role: event.target.value })}>
            <option value="user">普通用户</option>
            <option value="admin">管理员</option>
          </select>
          <button onClick={createAccount}>创建账号</button>
        </div>
        {auth.message ? (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>{auth.message}</span>
          </div>
        ) : null}
      </Panel>
      <Panel title="账号列表" loading={accounts.loading} error={accounts.error}>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>账号</th>
              <th>角色</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            {accounts.data.items.map((item) => (
              <tr key={item.id}>
                <td>{item.id}</td>
                <td>{item.username}</td>
                <td>{item.role}</td>
                <td>{item.isActive ? "启用" : "停用"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

function SettingsCenter({ auth, market }: { auth: AuthState; market: string }) {
  return (
    <section className="stack">
      <Panel title="设置中心">
        <div className="settings-grid">
          <div className="settings-card">
            <strong>当前模式</strong>
            <span>{market === "us" ? "美股模式" : "A股模式"}</span>
            <p>当前主站以 A 股数据为主，美股入口保留在左侧导航，后续再继续接完整数据源。</p>
          </div>
          <div className="settings-card">
            <strong>账号状态</strong>
            <span>{auth.account ? `${auth.account.username} / ${auth.account.role}` : "未登录"}</span>
            <p>所有公开行情模块不需要登录；持仓、自选股、日记和后台必须登录后使用。</p>
          </div>
        </div>
      </Panel>
      <Panel title="账号操作">
        {auth.account ? (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>当前已登录 {auth.account.username}，可以直接在左侧点击“退出账号”安全退出。</span>
          </div>
        ) : (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>当前是公开访客模式。登录后会自动恢复持仓、自选股和日记权限。</span>
          </div>
        )}
      </Panel>
    </section>
  );
}

function LoginPanel({ title, auth }: { title: string; auth: AuthState }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("admin");

  return (
    <section className="stack">
      <Panel title={title}>
        <div className="login-box">
          <input value={username} onChange={(event) => setUsername(event.target.value)} placeholder="账号" />
          <input value={password} type="password" onChange={(event) => setPassword(event.target.value)} placeholder="密码" />
          <button disabled={auth.busy} onClick={() => auth.login(username, password).catch(() => undefined)}>
            {auth.busy ? "登录中" : "登录"}
          </button>
        </div>
        {auth.message ? (
          <div className="notice">
            <ShieldAlert size={20} />
            <span>{auth.message}</span>
          </div>
        ) : null}
      </Panel>
    </section>
  );
}

function Panel({
  title,
  loading,
  error,
  children,
}: {
  title: string;
  loading?: boolean;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
        {loading ? <span>更新中...</span> : null}
      </div>
      {error ? <div className="error">接口暂时不可用：{error}</div> : children}
    </section>
  );
}

function Metric({ title, value, hint }: { title: string; value: string; hint: string }) {
  return (
    <div className="metric">
      <span>{title}</span>
      <strong>{value}</strong>
      <em>{hint}</em>
    </div>
  );
}

export default function App() {
  return <Shell />;
}
