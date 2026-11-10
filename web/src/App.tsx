import "./CnPaperLayout.css";
import { describePaperOrder, PaperOrderExplanation } from "./PaperOrderExplanation";
import "./CnStrategyLab.css";
import { CnStrategyLab } from "./CnStrategyLab";
import { FourManagerWorkbench } from "./FourManagerWorkbench";
import { AuxiliaryResearchPanel } from "./AuxiliaryResearchPanel";
import { USPaperTerminal } from "./USPaperTerminal";
import { USStrategyCenter } from "./USStrategyCenter";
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

type USQuantRow = {
  symbol: string;
  name: string;
  latestClose: number;
  changePct: number;
  score: number;
  signal: string;
  asOf?: string;
  strategies?: Array<{ strategy: string; oosReturn: number; maxDrawdown: number; position: number; action: string }>;
};

type USQuantBoard = {
  status: string;
  items: USQuantRow[];
  dataSource?: string;
  updatedAt?: number;
  maxPrice?: number;
  methodology?: string;
  paperOnly?: boolean;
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
  logic_steps?: { label: string; passed: boolean; value: string | number; rule: string }[];
  score?: number | null;
  score_available?: boolean;
  components?: Record<string, number>;
  unavailable?: Record<string, string>;
  sources?: { repository: string; commit: string }[];
  price_chart?: { date: string; close: number }[];
  overlap_notice?: string;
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
  engine?: string;
  strategyDescription?: string;
  testSpec?: {
    signal_and_fill?: { signal?: string; fill?: string; lookahead?: string };
    costs?: { commission_rate?: number; slippage_rate?: number; stamp_duty_rate?: number };
    validation?: { split?: string; parameters?: string; stress?: string };
  };
  validation?: { inSample?: { totalReturn?: number; maxDrawdown?: number }; outOfSample?: { totalReturn?: number; maxDrawdown?: number } };
  stress?: { costs2xTotalReturn?: number | null; costs2xMaxDrawdown?: number | null };
  equity: { date: string; equity: number; drawdown: number; position: number }[];
  trades: { date: string; action: string; close: number }[];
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

type PaperOrder = {
  execution_time_display?:string|null;
  recorded_time_display?:string|null;
  quote_time_display?:string|null;
  id: number;
  symbol: string;
  side: "buy" | "sell";
  quantity: number;
  signal_date: string;
  status: "planned" | "pending" | "filled" | "rejected" | "cancelled" | "canceled";
  requested_price?: number | null;
  fill_price?: number | null;
  stop_loss_price?: number | null;
  take_profit_price?: number | null;
  strategy_name?: string | null;
  reason: string;
  rejection_reason?: string | null;
  fill_trade_date?: string | null;
  commission?: number | null;
  stamp_duty?: number | null;
  notional?: number | null;
};

type PaperCandidate = {
  trade_date: string;
  symbol: string;
  selection_rank: number;
  selection_score: number;
  strategy_name: string;
  action: string;
  selected: number;
  stop_loss_price?: number | null;
  take_profit_price?: number | null;
  reason: string;
  strategy_votes?: { strategy: string; score: number; reason?: string }[];
};

type PaperRun = {
  trade_date: string;
  status: string;
  message: string;
  started_at?: string | null;
  attempt_count?: number | null;
  completed_at?: string | null;
};

type PaperUniverse = {
  trade_date: string;
  rule_version: string;
  metadata_source: string;
  snapshot_ready_at?: string | null;
  base_count: number;
  eligible_count: number;
  history_limit: number;
  request_budget: number;
  rows: {
    symbol: string;
    name: string;
    exchange: string;
    industry?: string | null;
    rank?: number | null;
    turnover: number;
    volume: number;
    eligible: number;
    selected: number;
    reason: string;
  }[];
};

type PaperTradingPayload = {
  symbol_names?: Record<string, string>;
  decision_monitor?: {governance_enabled?:boolean;portfolio_guard?:{activated_at:string;high_water:number;equity:number;drawdown:number;threshold:number;latched:boolean;reason:string;checked_at:string}|null;portfolio_guard_observation?:{allowed:boolean;reason:string;missing_symbols?:string[]}|null;strategy_roles?:Record<string,string>;intraday_project?:{status:string;orders_created:number;observed_coverage:string};skill_experiment?:{version:string;as_of:string;validation_status:string;arbitration?:{symbol:string;owner?:string;observer_conflicts:number;primary_intent:string}[];variants:Record<string,{ranking:string[];weight_caps?:Record<string,number|null>}>}|null;events?:{status:string;checked_at:string;verified_documents:number;scanned_symbols:string[];items:{id:string;symbol:string;name?:string;title:string;url:string;document_status:string;impact_status:string;available_at:string;sha256?:string;page_count?:number;excerpts?:{page:number;text:string;statement_type:string}[]}[]};policy: string; aggregate_limit: number; limits: Record<string,number>; usage_cny: Record<string,number>; tushare?: {status?:string;checked_at?:string;source_time?:string;items?:unknown[]}; checks: {order_id:number;symbol:string;signal_date:string;observed_at:string;source_time:string;quoted_price:number;decision:string}[]; intraday?: {status?:string; checked_at?:string}; news?: {status?:string;checked_at?:string;fetched_at?:string;current_page_count?:number;sources?:Record<string,{status?:string;checked_at?:string;last_success_at?:string;latest_published_at?:string;count?:number}>;items?:{id:string;source?:string;related_stocks?:{symbol:string;name?:string}[];symbol?:string;title:string;url:string;published_date:string;published_at?:string|null;first_seen_at:string;fetched_at:string;triage:string}[]}};

  account_kind?: "target_scenario" | "continuous_paper" | "active_target_paper";
  automation?: { enabled: boolean; start_date: string; signal_after: string; execution: string };
  account_description?: string;
  github_skills?: { mode: string; engine: string; sources: { repository: string; commit: string }[]; latest: null | { created_at: string; mode: string; assessment: { phase?: string; captured_at?: string; requested?: number; loaded?: number; native_entry_allocations?: { symbol: string; score: number; strategy: string; target_weight: number }[]; as_of: string; input_hash: string; candidates: { symbol: string; eligible: boolean; score: number; target_weight: number; reasons: string[] }[] } }; review: { summary: { total_trades: number; total_pnl: number; win_rate: number }; fees: number } };
  status: string;
  mode: string;
  account?: { initial_cash: number; cash: number };
  metrics: { total_return: number; max_drawdown: number; sharpe: number };
  configuration?: { automatic_contract?:{capital_policy?:{gross_cap:number;technology_cap:number;defense_cap:number};version:string;signal_period:string;execution:string;timezone:string;daily_after:string;intraday_windows:string[];drawdown_threshold:number;industry_max_symbols:number;strategies:{name:string;conditions:string;stop_loss_pct:number;take_profit_pct:number}[]};strategy: string; execution: string; stop_loss_pct: number; take_profit_pct: number; max_holdings: number; strategy_policy?: Record<string, { stop_loss_pct: number; take_profit_pct: number }>; available_strategies?: string[]; execution_strategies?: string[]; enabled_strategies?: string[] };
  strategy_results?: { strategy: string; enabled: boolean; score: number; candidate_count: number; selected_count: number; position_count: number; execution_supported?: boolean }[];
  combined_strategy?: { score: number; result: string; trade_date?: string | null; voting_strategy_count?: number };
  quote_status?: { enabled: boolean; available: boolean; source: string; refreshed_at?: number | null };
  position_overview?: { name?: string | null; symbol: string; exchange?: string | null; strategy_name?: string | null }[];
  positions: { symbol: string; name?: string | null; exchange?: string | null; quantity: number; available_quantity: number; cost_basis: number; last_price: number; price_as_of?: string | null; price_source?: string | null; stop_loss_price?: number | null; take_profit_price?: number | null; strategy_name?: string | null }[];
  candidates: PaperCandidate[];
  orders: PaperOrder[];
  equity: { trade_date: string; equity: number }[];
  fill_count: number;
  total_fees: number;
  runs?: PaperRun[];
  universe?: PaperUniverse | null;
  last_run?: PaperRun | null;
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
  { id: "opend-live", label: "美股行情终端", icon: Activity, group: "行情终端" },
  { id: "dashboard", label: "仪表盘", icon: LayoutDashboard, group: "行情终端" },
  { id: "paper", label: "自动纸面交易", icon: Activity, group: "研究工具" },
  { id: "data", label: "数据中心", icon: Database, group: "行情终端" },
  { id: "screener", label: "股票筛选器", icon: Search, group: "研究工具" },
  { id: "strategy", label: "策略中心", icon: Sparkles, group: "研究工具" },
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
    .then(async (response) => {
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        const message = typeof payload?.message === "string"
          ? payload.message
          : response.status === 401
            ? "请先登录后使用；如果已经登录，请重新登录。"
            : response.status === 403
              ? "当前账号没有访问权限。"
              : `请求失败（HTTP ${response.status}）`;
        if (response.status === 401 && typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent("aquant-auth-expired", { detail: message }));
        }
        const error = new Error(message) as Error & { status?: number };
        error.status = response.status;
        throw error;
      }
      return payload;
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
  if (path.includes("/api/us-quant/board")) return 120_000;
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
    ...(market === "us" ? [] : [apiPath("/api/strategies"), apiPath("/api/portfolio-summary")]),
  ];
  paths.forEach((path) => {
    if (readApiCache<unknown>(path)) return;
    requestJson(path)
      .then((payload) => {
        writeApiCache(path, payload);
      })
      .catch(() => undefined);
  });
  if (token && market !== "us") {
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

function safeStorageRead(key: string): string | null {
  try { return window.localStorage.getItem(key); } catch { return null; }
}
function safeStoredAccount(): Account | null {
  try {
    const raw = safeStorageRead("aquant_account");
    const parsed = raw ? JSON.parse(raw) : null;
    return parsed && typeof parsed === "object" && typeof parsed.username === "string" && typeof parsed.role === "string" ? parsed as Account : null;
  } catch { return null; }
}

function useAuth(): AuthState {
  const [token, setToken] = useState(() => safeStorageRead("aquant_token") || "");
  const [account, setAccount] = useState<Account | null>(() => {
    return safeStoredAccount();
  });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const onAuthExpired = (event: Event) => {
      const detail = event instanceof CustomEvent && typeof event.detail === "string"
        ? event.detail
        : "请先登录后使用；如果已经登录，请重新登录。";
      localStorage.removeItem("aquant_token");
      localStorage.removeItem("aquant_account");
      setToken("");
      setAccount(null);
      setMessage(detail);
    };
    window.addEventListener("aquant-auth-expired", onAuthExpired);
    return () => window.removeEventListener("aquant-auth-expired", onAuthExpired);
  }, []);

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

function SkillLogic({ result }: { result: any }) {
  if (!result.logic_steps?.length) return null;
  return <div className="engine-summary">
    <div className="engine-header"><strong>策略判断过程</strong><span className="status-pill">截至 {result.data_as_of || "--"} · 固定规则</span></div>
    <div className="engine-score-grid">{Object.entries(result.components || {}).map(([name,value]) => <Metric key={name} title={name === "momentum" ? "动量" : name === "low_vol" ? "低波动" : "量价技术"} value={cnNumber(Number(value),2)} hint="规则分 0–100" />)}</div>
    <div className="condition-grid">{result.logic_steps.map((step: any,index: number) => <div key={`${step.label}-${index}`}><h4>{index + 1}. {step.label}</h4><span className={`condition ${step.passed ? "pass" : "fail"}`}>{step.passed ? "通过" : "未通过"} · {String(step.value)}</span><p>{step.rule}</p></div>)}</div>
    {result.price_chart?.length ? <EquityLineChart values={result.price_chart.map((x:any) => x.close)} labels={result.price_chart.map((x:any) => x.date)} color="#23836f" /> : null}
    <div className="panel-note">缺失并排除：{Object.keys(result.unavailable || {}).join("、")}。{result.overlap_notice || "组合分只汇总可用策略；不代表预测胜率。"}</div>
    {result.sources?.map((source:any) => <div className="research-meta" key={source.repository}>{source.repository} · {source.commit.slice(0,12)}</div>)}
  </div>;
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

function StrategyCenterV2({ market, auth }: { market: string; auth: AuthState }) {
  const strategies = useAuthedApi<{ items: Strategy[] }>(apiPath("/api/cn-strategy-lab/catalog"), { items: [] }, auth.token);
  const [query, setQuery] = useState("平安银行");
  const [combinationQuery, setCombinationQuery] = useState("");
  const [selectedStocks, setSelectedStocks] = useState<SearchItem[]>([]);
  const [symbol, setSymbol] = useState("000001.SZ");
  const [strategy, setStrategy] = useState("A股趋势动量策略");
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>(["A股趋势动量策略", "突破策略", "放量趋势策略"]);
  const [strategyMessage, setStrategyMessage] = useState("");
  const [analysisPath, setAnalysisPath] = useState("");
  const [combinationPath, setCombinationPath] = useState("");
  const [consensusPath, setConsensusPath] = useState("");
  const [researchRefresh, setResearchRefresh] = useState(0);
  const analysis = useApi<StrategyAnalysis | Record<string, never>>(analysisPath, {}, researchRefresh);
  // Keep the research result empty until the user explicitly runs a combination.
  // Falling back to /api/strategies here made the catalog look like a result set
  // and rendered a page full of empty score cards on first load.
  const combination = useApi<any>(combinationPath, { status: "idle", items: [], strategies: [] }, researchRefresh);
  const consensus = useApi<ConsensusPayload | Record<string, never>>(consensusPath, {});

  useEffect(() => {
    if (strategy && !selectedStrategies.includes(strategy)) {
      setSelectedStrategies((current) => current.length ? current : [strategy]);
    }
  }, [strategy]);

  const toggleStrategy = (name: string) => {
    setSelectedStrategies((current) => current.includes(name) ? current.filter((item) => item !== name) : [...current, name]);
  };

  function addCombinationStock(item: SearchItem) {
    setSelectedStocks((current) => current.some((entry) => entry.symbol === item.symbol) ? current : [...current, item]);
    setCombinationQuery("");
  }

  function removeCombinationStock(symbolToRemove: string) {
    setSelectedStocks((current) => current.filter((item) => item.symbol !== symbolToRemove));
  }

  function runCombination() {
    if (!selectedStocks.length) {
      setStrategyMessage("请先选择至少一只股票。");
      return;
    }
    if (!selectedStrategies.length) {
      setStrategyMessage("请至少选择一个策略。");
      return;
    }
    setStrategyMessage("");
    setResearchRefresh((value) => value + 1);
    setCombinationPath(withMarket(`${apiPath("/api/strategy-combination")}?symbols=${encodeURIComponent(selectedStocks.map((item) => item.symbol).join(","))}&strategies=${encodeURIComponent(selectedStrategies.join(","))}`, market));
  }

  function runStrategy() {
    setResearchRefresh((value) => value + 1);
    setAnalysisPath(withMarket(`${apiPath("/api/strategy-analysis")}?symbol=${encodeURIComponent(symbol)}&strategy=${encodeURIComponent(strategy)}`, market));
    setConsensusPath(
      market === "us" ? withMarket(`${apiPath("/api/consensus")}?symbol=${encodeURIComponent(symbol)}&days=220`, market) : "",
    );
  }

  const availableStrategies = strategies.data.items.map((item) => item.name);
  const enabledCount = selectedStrategies.length;

  return (
    <section className="stack strategy-center cn-strategy-center">
      <CnStrategyLab token={auth.token} onAddStock={(item) => addCombinationStock({ ...item, market: "A股" })} onSelectStrategy={setStrategy} />

      <Panel title="手动组合研究（不影响自动纸面交易）" loading={combination.loading} error={combination.error}>
        <div className="strategy-panel-intro">
          <div><strong>从筛选结果加入股票，再选择组合策略</strong><span>也可以手动搜索添加；逐股对照规则、分数和结论。</span></div>
          <span className="strategy-date">研究模式 · 不下单</span>
        </div>
        <MultiStockPicker
          query={combinationQuery}
          onQueryChange={setCombinationQuery}
          selected={selectedStocks}
          onAdd={addCombinationStock}
          onRemove={removeCombinationStock}
          market={market}
          buttonLabel="加入股票"
        />
        <div className="strategy-selector-grid strategy-center-grid">
          {availableStrategies.map((name, index) => {
            const scoredVotes = combination.data.status === "ok" ? (combination.data.items || []).flatMap((item: any) => item.strategies || []).filter((vote: any) => vote.strategy === name && vote.score_available !== false && typeof vote.score === "number" && Number.isFinite(vote.score)) : [];
            const score = scoredVotes.length ? scoredVotes.reduce((total: number, vote: any) => total + vote.score, 0) / scoredVotes.length : null;
            return <label className={`strategy-toggle-card strategy-card-${index % 4} ${selectedStrategies.includes(name) ? "selected" : ""}`} key={name}>
              <input type="checkbox" checked={selectedStrategies.includes(name)} onChange={() => toggleStrategy(name)} />
              <span className="strategy-card-body"><strong>{name}</strong><small>研究组合中的独立投票策略</small><i><b style={{ width: `${Math.min(100, Math.max(0, (score ?? 0)))}%` }} /></i></span>
              <em>{score == null ? "--" : cnNumber(score, 2)}</em>
            </label>;
          })}
        </div>
        <div className="strategy-combined-summary strategy-center-summary">
          <div className="combined-score"><span>组合研究</span><strong>{selectedStocks.length ? `${selectedStocks.length} 只股票` : "未选股票"}</strong><small>基于 {enabledCount || 0} 个研究策略</small></div>
          <div><span>研究结论</span><strong>{combination.data.status === "ok" && combination.data.items?.length ? "已生成逐股结论" : "等待运行分析"}</strong><small>不会修改自动纸面账户</small></div>
          <button onClick={runCombination} disabled={!selectedStocks.length || !selectedStrategies.length}>运行组合分析</button>
        </div>
        {strategyMessage ? <div className="panel-note">{strategyMessage}</div> : null}
        <div className="panel-note">这里的筛选、单股分析和组合研究使用相同的策略规则；研究操作不会创建订单。</div>
        {combination.data.status === "ok" && combination.data.items?.length ? <div className="combination-results-grid">{combination.data.items.map((item: any) => <article className="combination-result-card" key={item.symbol}><div className="combination-result-head"><strong>{selectedStocks.find((stock) => stock.symbol === item.symbol)?.name || item.symbol} · {item.symbol}</strong><span>{item.combined?.action || "继续观察"}</span><em>{item.combined?.score_available === false ? "--" : cnNumber(Number(item.combined?.score || 0), 2)}</em></div><div className="panel-note">有效评分 {item.combined?.scored_votes ?? item.combined?.total_votes} / {item.combined?.total_votes} · {item.combined?.overlap_notice}</div><div className="combination-votes">{(item.strategies || []).map((vote: any) => <section key={`${item.symbol}-${vote.strategy}`}><div><span>{vote.strategy}</span><strong>{vote.action}</strong><em>{vote.score_available === false ? "--" : cnNumber(Number(vote.score || 0), 2)}</em></div><details><summary>查看逻辑、输入和评分</summary><p>{vote.reason}</p><SkillLogic result={vote} /></details></section>)}</div></article>)}</div> : null}
      </Panel>
      <Panel title="单股策略实验台" loading={analysis.loading} error={analysis.error}>
        <div className="strategy-lab-grid">
          <div className="strategy-lab-controls">
            <div className="section-kicker">STEP 01 · 选择标的</div>
            <SingleStockPicker
              value={query}
              onChange={setQuery}
              onSelect={(item) => {
                setSymbol(item.symbol);
                setQuery(normalizeSearchDisplay(item));
              }}
              placeholder="输入股票名称或代码"
              buttonLabel="搜索"
              market={market}
            />
            <div className="section-kicker">STEP 02 · 选择策略</div>
            <div className="strategy-form strategy-lab-form">
              <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
                {strategies.data.items.map((item) => (
                  <option key={item.name} value={item.name}>{strategyDisplayName(item)}</option>
                ))}
              </select>
              <button onClick={runStrategy}>运行分析</button>
            </div>
            <div className="panel-note">基于真实日线数据生成信号，不会触发纸面账户交易。</div>
          </div>
          <div className="strategy-lab-result">
            {"action" in analysis.data ? <div className="analysis-card"><strong>{analysis.data.action}</strong><span>{analysis.data.reason}</span><em>{analysis.data.symbol} / {analysis.data.strategy}</em></div> : <div className="strategy-lab-empty"><span>尚未运行分析</span><small>选择股票和策略后，结果会显示在这里</small></div>}
            {"score" in analysis.data ? <div className="research-meta"><strong>策略规则分：{analysis.data.score_available === false || analysis.data.score == null ? "未提供" : cnNumber(analysis.data.score, 1)}</strong><span>数据截至 {analysis.data.data_as_of || "--"}</span><span>来源：{analysis.data.data_source || "--"}</span><span>评分不是预测胜率</span></div> : null}
            <SkillLogic result={analysis.data} />
          </div>
        </div>
        {market === "us" && "counts" in consensus.data ? (
          <div className="analysis-card consensus-card">
            <strong>32策略共识：{consensus.data.action}</strong>
            <span>bull={consensus.data.counts.bull} / bear={consensus.data.counts.bear} / neutral={consensus.data.counts.neutral}，评分 {consensus.data.score}。</span>
            <div className="vote-grid">{consensus.data.votes.slice(0, 32).map((vote) => <em key={vote.name} className={`vote-${vote.direction}`}>{vote.group} · {vote.name} · {vote.direction}: {vote.reason}</em>)}</div>
          </div>
        ) : null}
      </Panel>
      <Panel title="策略库" loading={strategies.loading} error={strategies.error}>
        <div className="panel-note">了解各策略的数据要求与条件，再加入独立研究组合。</div>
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
        <div className="screener-result-scroll" role="region" aria-label="股票筛选结果，可横向滚动" tabIndex={0}><table className="screener-result-table">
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
                <td className="screener-reason">{(item.reason || "").length > 100 ? <details className="screener-reason-details"><summary><span className="screener-reason-preview">{item.reason}</span><span className="screener-reason-expand">展开完整原因</span><span className="screener-reason-collapse">收起原因</span></summary><p>{item.reason}</p></details> : <span>{item.reason || "暂无原因"}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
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

  useEffect(() => {
    if (market === "us") {
      const usStrategy = strategies.data.items.find((item) => item.type === "美股量化");
      if (usStrategy && !strategies.data.items.some((item) => item.name === strategy && item.type === "美股量化")) {
        setStrategy(usStrategy.name);
      }
      if (activeSymbol.includes(".")) setActiveSymbol("AAPL");
    }
  }, [market, strategies.data.items, strategy, activeSymbol]);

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
    setBacktestPath(withMarket(`${apiPath("/api/backtest")}?symbol=${encodeURIComponent(symbol)}&strategy=${encodeURIComponent(strategy)}&days=${encodeURIComponent(days)}`, market));
    setOptimizerPath(withMarket(`${apiPath("/api/optimizer")}?symbol=${encodeURIComponent(symbol)}&days=${encodeURIComponent(days)}`, market));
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
        {market === "us" && backtest.data.testSpec ? (
          <div className="research-meta backtest-meta us-quant-spec">
            <span>引擎：{backtest.data.engine || "US paper research"}</span>
            <span>信号：收盘计算 → 次日开盘成交</span>
            <span>成本：佣金 {pctDecimal(Number(backtest.data.testSpec.costs?.commission_rate ?? 0))} + 滑点 {pctDecimal(Number(backtest.data.testSpec.costs?.slippage_rate ?? 0))}，印花税 0</span>
            <span>验证：{backtest.data.testSpec.validation?.split || "70% IS / 30% OOS"}</span>
            <span>OOS 收益：{pctDecimal(Number(backtest.data.validation?.outOfSample?.totalReturn ?? 0))}</span>
            <span>2x 成本收益：{pctDecimal(Number(backtest.data.stress?.costs2xTotalReturn ?? 0))}</span>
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
      return safeStorageRead(INTRO_CONSENT_KEY) === "true";
    } catch {
      return false;
    }
  });
  const [active, setActive] = useState(() => {
    const hash = window.location.hash;
    return hash === "#watchlist" ? "opend-live" : hash === "#us-strategy" || hash === "#a-strategy" ? "strategy" : hash === "#us-backtest" ? "backtest" : (hash === "#a-paper" || hash === "#us-paper") ? "paper" : "dashboard";
  });
  const [market, setMarket] = useState<"a-share" | "us">(() => (window.location.hash === "#watchlist" || window.location.hash.startsWith("#us-")) ? "us" : "a-share");
  const visibleNavItems = useMemo(
    () => navItems.filter((item) => (item.id !== "admin" || auth.account?.role === "admin") && (item.id !== "opend-live" || market === "us")),
    [auth.account?.role, market],
  );
  const grouped = useMemo(() => {
    return visibleNavItems.reduce<Record<string, NavItem[]>>((acc, item) => {
      acc[item.group] = [...(acc[item.group] || []), item];
      return acc;
    }, {});
  }, [visibleNavItems]);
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
            <strong>望见 · AQuant</strong>
            <span>A 股 / 美股研究终端</span>
          </div>
        </div>
        <div className="market-switch">
          <button className={market === "a-share" ? "selected" : ""} onClick={() => { setMarket("a-share"); if (active === "opend-live") setActive("dashboard"); }}>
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
            <button className="primary-wide" onClick={() => setActive("login")}>
              登录使用
            </button>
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
      <MobileNavV2 active={active} setActive={setActive} items={visibleNavItems} />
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
          <p>AQuant 提供 A 股与美股量化辅助分析，不自动下单、不代客交易。</p>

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
        {result.data.coverage ? <div className="panel-note">{result.data.message} · 源时间 {result.data.source_time || "--"} · {result.data.freshness_status || "--"}</div> : null}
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

function PaperTradingTerminal({ token }: { token: string }) {
  const [tick, setTick] = useState(0);
  const [showOrderFields, setShowOrderFields] = useState(false);
  const [orderView, setOrderView] = useState<"filled" | "waiting" | "closed" | "all">("filled");
  const paper = useAuthedApi<PaperTradingPayload>(apiPath("/api/paper-trading/status"), {
    status: "loading",
    mode: "paper_only",
    metrics: { total_return: 0, max_drawdown: 0, sharpe: 0 },
    positions: [],
    candidates: [],
    orders: [],
    equity: [],
    runs: [],
    universe: null,
    fill_count: 0,
    total_fees: 0,
    quote_status: { enabled: false, available: false, source: "账本最近标记价", refreshed_at: null },
  }, token, tick);
  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), 15_000);
    return () => window.clearInterval(timer);
  }, []);
  const latestDate = paper.data.last_run?.trade_date || paper.data.candidates[0]?.trade_date || "--";
  const curve = paper.data.equity.slice(-90);
  const positionMarketValue = paper.data.positions.reduce(
    (total, position) => total + Number(position.quantity || 0) * Number(position.last_price || 0),
    0,
  );
  const latestSnapshotEquity = curve.length ? Number(curve[curve.length - 1].equity) : 0;
  const virtualEquity = paper.data.account
    ? Number(paper.data.account.cash || 0) + positionMarketValue
    : latestSnapshotEquity;
  const universe = paper.data.universe;
  const stockLabel = (symbol: string) => `${paper.data.symbol_names?.[symbol] || "名称待同步"} · ${symbol}`;
  const shownOrders = paper.data.orders.filter(item => orderView === "all" || (orderView === "filled" ? item.status === "filled" : orderView === "waiting" ? item.status === "planned" || item.status === "pending" : item.status === "cancelled" || item.status === "canceled" || item.status === "rejected"));
  const jumpToSection = (id: string) => document.getElementById(id)?.scrollIntoView({behavior:"smooth", block:"start"});
  const runStatusLabel = (status: string) => ({ completed: "完成", partial: "部分完成", failed: "失败待重试", skipped: "非交易日或数据未就绪", running: "运行中" }[status] || status);
  return (
    <section className="stack paper-terminal cn-paper-page">
      <nav className="cn-paper-jumps" aria-label="纸面交易快速定位">
        <strong>快速查看</strong>
        <button onClick={()=>jumpToSection('cn-manager-operations')}>四经理操作</button>
        <button onClick={()=>jumpToSection('cn-account-orders')}>成交记录</button>
        <button onClick={()=>jumpToSection('cn-account-positions')}>当前持仓</button>
        <button onClick={()=>{const el=document.getElementById('cn-legacy-materials') as HTMLDetailsElement | null;if(el){el.open=true;jumpToSection('cn-legacy-materials');}}}>规则与历史资料</button>
      </nav>
      <FourManagerWorkbench token={token} mode="paper" />
      <div id="cn-account-orders" className="cn-paper-anchor"><Panel title="每日订单与成交记录" loading={paper.loading} error={paper.error}>
        <div className="cn-order-views" role="group" aria-label="订单记录范围">
          {([['filled','成交记录'],['waiting','待执行'],['closed','拒绝 / 取消'],['all','全部订单']] as const).map(([key,name])=><button key={key} aria-pressed={orderView===key} onClick={()=>setOrderView(key)}>{name}</button>)}
          <button aria-pressed={showOrderFields} onClick={()=>setShowOrderFields(v=>!v)}>{showOrderFields?"收起更多字段":"更多字段"}</button>
          <span>当前显示 {shownOrders.length} 笔；包含切换前历史记录，新经理操作见上方。</span>
        </div>
        {shownOrders.length ? <div className="a-readable-table cn-paper-scroll cn-ledger-scroll" data-expanded={showOrderFields} role="region" aria-label="订单与成交记录，可上下左右滚动" tabIndex={0}>
          <table><thead><tr><th>模拟成交时间（北京）</th><th>股票名称 / 代码</th><th>方向</th><th>数量</th><th>成交价</th><th>费用</th><th>状态</th><th>原因</th>{showOrderFields&&<><th>信号日</th><th>成交日</th><th>行情时间（北京）</th><th>策略</th><th>计划价</th><th>止损 / 止盈</th></>}</tr></thead><tbody>{shownOrders.map(item=><tr key={item.id}>
            <td>{item.execution_time_display || (item.status === "filled" ? "历史记录无盘中时间凭据" : "尚未成交")}<small className="table-subline">{!item.execution_time_display && item.recorded_time_display ? "记账："+item.recorded_time_display : ""}</small></td>
            <td>{stockLabel(item.symbol)}</td><td className={item.side==="buy"?"up":"down"}>{item.side==="buy"?"买入":"卖出"}</td><td>{cnNumber(item.quantity,0)}</td><td>{item.fill_price?cnNumber(item.fill_price):"--"}</td><td>{item.status==="filled"?cnNumber(Number(item.commission||0)+Number(item.stamp_duty||0)):"--"}</td><td>{describePaperOrder(item).statusLabel}</td>
            <td><details className="cn-order-reason-fold"><summary>{describePaperOrder(item).title} · 详情</summary><PaperOrderExplanation order={item}/></details></td>
            {showOrderFields&&<><td>{item.signal_date}</td><td>{item.fill_trade_date||"--"}</td><td>{item.quote_time_display||"--"}</td><td>{item.strategy_name||"--"}</td><td>{item.requested_price?cnNumber(item.requested_price):"--"}</td><td>{item.stop_loss_price?`${cnNumber(item.stop_loss_price)} / ${cnNumber(Number(item.take_profit_price??0))}`:"--"}</td></>}
          </tr>)}</tbody></table>
        </div> : <div className="empty-state">当前分类暂无记录；可切换“全部订单”查看待执行、取消或拒绝记录。</div>}
      </Panel></div>
      <div id="cn-account-positions" className="cn-paper-anchor"><Panel title="当前纸面持仓与风险线" loading={paper.loading} error={paper.error}>
        <div className="panel-note">估值状态：{paper.data.quote_status?.available ? `已刷新 · ${paper.data.quote_status.source}` : paper.data.quote_status?.enabled ? "实时接口暂无返回，暂用账本最近标记价" : "实时估值未启用，暂用账本最近标记价"}；页面每 15 秒刷新一次。</div>
        {paper.data.positions.length ? <div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>股票名称</th><th>代码</th><th>策略归因</th><th>持仓数量</th><th>成本价</th><th>最新价</th><th>持仓市值</th><th>浮动盈亏</th><th>盈亏率</th><th>仓位占比</th><th>可卖数量</th><th>止损价</th><th>止盈价</th></tr></thead><tbody>{paper.data.positions.map((item) => { const marketValue = Number(item.quantity) * Number(item.last_price); const pnl = (Number(item.last_price) - Number(item.cost_basis)) * Number(item.quantity); const pnlPct = Number(item.cost_basis) > 0 ? Number(item.last_price) / Number(item.cost_basis) - 1 : 0; const weight = virtualEquity > 0 ? marketValue / virtualEquity : 0; return <tr key={item.symbol}><td><strong>{item.name || "名称待同步"}</strong><small className="table-subline">{item.exchange || "A股"}</small></td><td>{item.symbol}</td><td>{item.strategy_name || "组合共识"}<small className="table-subline">{item.price_source || "账本最近标记价"}{item.price_as_of ? ` · ${item.price_as_of}` : ""}</small></td><td>{cnNumber(item.quantity, 0)}</td><td>{cnNumber(item.cost_basis)}</td><td>{cnNumber(item.last_price)}</td><td>{cnNumber(marketValue)}</td><td className={pnl >= 0 ? "up" : "down"}>{cnNumber(pnl)}</td><td className={pnlPct >= 0 ? "up" : "down"}>{pctDecimal(pnlPct)}</td><td>{pctDecimal(weight)}</td><td>{cnNumber(item.available_quantity, 0)}</td><td>{item.stop_loss_price ? cnNumber(item.stop_loss_price) : "--"}</td><td>{item.take_profit_price ? cnNumber(item.take_profit_price) : "--"}</td></tr>; })}</tbody></table></div> : <div className="empty-state">暂无持仓；首笔交易只有在收盘信号满足条件，并在下一交易日可成交时才会出现。</div>}
      </Panel></div>
      <details id="cn-legacy-materials" className="legacy-cn-details cn-paper-anchor"><summary>规则与历史资料 · 按需展开</summary><div className="cn-legacy-groups"><details className="cn-legacy-group"><summary>执行规则与风控</summary><div className="cn-legacy-scroll" tabIndex={0} role="region" aria-label="执行规则与风控，可独立滚动"><Panel title="盘后研究 · 科技主池 / 独立防御仓" loading={paper.loading} error={paper.error}>
        <div className="quote-strip">
          <div><strong>科技成长主池</strong><span>半导体、电子元件、软件、通信、先进设备；流动性达标后分行业研究，原生策略确定候选。</span></div>
          <div><strong>独立防御仓</strong><span>电力、公用、资源等单独限额；防御分散不保证对冲。</span></div>
          <div><strong>研究与信号</strong><span>仅已完成日线；冻结信号日、参考价、止损和止盈。盘中不以半日成交量重算日线分数。</span></div>
          <div><strong>组合边界</strong><span>{paper.data.decision_monitor ? (paper.data.configuration?.automatic_contract?.capital_policy ? `总持仓 ≤${cnNumber(paper.data.configuration.automatic_contract.capital_policy.gross_cap)}元（含旧仓与买单预留）；科技 ${cnNumber(paper.data.configuration.automatic_contract.capital_policy.technology_cap)}元 / 防御 ${cnNumber(paper.data.configuration.automatic_contract.capital_policy.defense_cap)}元；旧方向超额只减不增。` : "科技 ≤30% / 防御 ≤10% / 总仓 ≤40%；现金为独立缓冲。") : "正在读取服务器策略配置"}</span></div>
        </div>
        <div className="panel-note">GitHub 融合分仅作影子对照，不再挤占科技排序。历史持仓保留并计入总风险；超出新分仓上限时暂停该仓新买入，不强制换仓。当前日线研究截至 {latestDate}。</div>
        {paper.data.decision_monitor ? <div className="quote-strip"><div><strong>科技已用 / 含挂单预留</strong><span>{cnNumber(paper.data.decision_monitor.usage_cny.technology || 0)} 元</span></div><div><strong>防御已用 / 含挂单预留</strong><span>{cnNumber(paper.data.decision_monitor.usage_cny.defense || 0)} 元</span></div><div><strong>未分类持仓 / 含挂单</strong><span>{cnNumber(paper.data.decision_monitor.usage_cny.unknown || 0)} 元，仍计入总风险</span></div></div> : null}
      </Panel><Panel title="实际规则与组合风控 · 原生趋势优先" loading={paper.loading} error={paper.error}>
        <div className="panel-note">规则版本 {paper.data.configuration?.automatic_contract?.version || "等待服务器参数"} · 风控 {paper.data.decision_monitor?.governance_enabled ? "已启用" : "尚未启用"}。三大原生策略负责发现趋势；辅助研究不新增买入、不因 RSI 超买或低波动分偏低接管卖出。独立回撤、行业和交易约束在成交前复核。</div>
        {(paper.data.configuration?.automatic_contract?.strategies || []).map(rule=><div className="panel-note" key={rule.name}><strong>{rule.name}</strong>：{rule.conditions}；止损 {pctDecimal(rule.stop_loss_pct)} / 止盈 {pctDecimal(rule.take_profit_pct)}。</div>)}
        <div className="panel-note">自动规则与手动研究参数分开；研究同名策略不代表相同交易条件。量比基准为前 20 个完整交易日，不含当日。命中策略取平均分排序，最高原生分归因；分数不是上涨概率。</div>
        <div className="panel-note">盘后 {paper.data.configuration?.automatic_contract?.daily_after || "--"} 后生成信号；盘中窗口 {(paper.data.configuration?.automatic_contract?.intraday_windows || []).join(" / ") || "--"}，北京时间。{paper.data.configuration?.automatic_contract?.capital_policy ? `总持仓上限 ${cnNumber(paper.data.configuration.automatic_contract.capital_policy.gross_cap)}元；旧方向超额只减不增` : "科技 ≤30% / 防御 ≤10% / 总仓 ≤40%"}；同行业含先前买单预留最多 {paper.data.configuration?.automatic_contract?.industry_max_symbols ?? "--"} 个标的。</div>
        {paper.data.decision_monitor?.portfolio_guard ? <div className="quote-strip"><div><strong>新风控期高水位</strong><span>{cnNumber(paper.data.decision_monitor.portfolio_guard.high_water)} 元</span></div><div><strong>当前风控期回撤 / 硬阈值</strong><span>{pctDecimal(paper.data.decision_monitor.portfolio_guard.drawdown)} / {pctDecimal(paper.data.decision_monitor.portfolio_guard.threshold)}</span></div><div><strong>买入锁</strong><span>{paper.data.decision_monitor.portfolio_guard.latched ? "已触发；仅暂停新增买入，需审计恢复" : "未触发"}</span></div><div><strong>建档 / 最近核验</strong><span>{paper.data.decision_monitor.portfolio_guard.activated_at} / {paper.data.decision_monitor.portfolio_guard.checked_at}</span></div></div> : <div className="panel-note">等待交易时段持仓完整有效报价后建立新风控期高水位；不套用导入的历史情景高点。报价不完整时暂停新增买入，独立卖出保护继续处理有效行情。</div>}
        {paper.data.decision_monitor?.portfolio_guard_observation ? <div className="panel-note">最近买入风控：{({ok:"估值与账本核对通过",drawdown_latched:"组合回撤触发锁定",valuation_unverified:"估值不完整或过期，暂停新增买入",ledger_adjustment_review:"账本发生非成交变更，需核对"} as Record<string,string>)[paper.data.decision_monitor.portfolio_guard_observation.reason] || paper.data.decision_monitor.portfolio_guard_observation.reason}。历史最大回撤与新风控期回撤分别保留。</div> : null}
      </Panel><Panel title="盘中监测 · 入场复核与保护性执行" loading={paper.loading} error={paper.error}>
        <div className="quote-strip"><div><strong>有效行情</strong><span>腾讯当前报价须为当日且不超过 90 秒；定时检查不等于逐笔实时行情。</span></div><div><strong>入场复核</strong><span>上一个交易日日线信号 → 原止损/止盈区间 → 追涨偏移不超过 3% → 分仓/总仓 → 成交限制。</span></div><div><strong>独立风控</strong><span>当前价触发止损/止盈，保护性卖出不依赖选股分数；T+1、停牌或跌停时不能保证成交。</span></div></div>
        <div className="panel-note">盘中分钟主源：Tushare Pro rt_min · {paper.data.decision_monitor?.tushare?.status || "等待采集"} · 最近采集 {paper.data.decision_monitor?.tushare?.checked_at || "--"} · 数据源时间 {paper.data.decision_monitor?.tushare?.source_time || "--"}。分钟成交量单位为股；最新单分钟快照不等于全天累计量，也不等于可成交报价。</div>
        <div className="panel-note">最近调度：{paper.data.decision_monitor?.intraday?.checked_at || "等待交易时段"} · {paper.data.decision_monitor?.intraday?.status || "等待状态"}。买入不会把原结构止损线下移；过期、跌破失效线或过度追涨的订单会记录拒绝原因。</div>
        {paper.data.decision_monitor?.checks?.length ? <div style={{overflowX:"auto"}}><div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>标的 / 订单</th><th>日线信号日</th><th>报价来源时间</th><th>检查时间</th><th>当前报价</th><th>执行判断</th></tr></thead><tbody>{paper.data.decision_monitor.checks.slice(0,20).map(row=><tr key={row.order_id}><td>{stockLabel(row.symbol)}<small className="table-subline">订单 {row.order_id}</small></td><td>{row.signal_date}</td><td>{row.source_time}</td><td>{row.observed_at}</td><td>{cnNumber(row.quoted_price)}</td><td>{({filled:"通过并成交",entry_below_frozen_stop:"原结构已失效：低于冻结止损",entry_signal_expired:"信号已过期",entry_chase_limit:"超出追涨上限",entry_sleeve_budget:"分仓预算不足",entry_aggregate_budget:"总仓预算不足",entry_policy_revalidation_required:"旧策略订单需重新研究",industry_capacity:"行业名额已被持仓或先前挂单占用",industry_unknown:"行业待核验",held_industry_unknown:"现有持仓行业待核验",drawdown_latched:"组合回撤买入锁已触发",valuation_unverified:"完整新鲜估值尚未通过",ledger_adjustment_review:"非成交账本变更待核对",guard_waiting_for_verified_valuation:"等待新风控期首次有效估值"} as Record<string,string>)[row.decision] || row.decision}</td></tr>)}</tbody></table></div></div> : <div className="panel-note">新版入场检查尚无记录；仅在交易时段收到有效报价后产生，不补造历史成交。</div>}
      </Panel></div></details><details className="cn-legacy-group"><summary>新闻与公告（部分覆盖）</summary><div className="cn-legacy-scroll" tabIndex={0} role="region" aria-label="新闻与公告（部分覆盖），可独立滚动"><Panel title="公告与事件观察 · 待核验提示">
        <div className="panel-note">新闻与个股公告由服务器每 2 分钟采集。新浪 7×24 快讯、财联社公开首页新闻，以及持仓 / 待成交 / 最新候选股的东方财富公告；巨潮首页作为官方披露补充。仅覆盖公开列表，不保证完整或秒级；标题提示需核验原文，不独立触发买卖，也不表示事件风险已排除。</div>
        <div className="panel-note">最近采集：{paper.data.decision_monitor?.news?.checked_at || "--"} · {paper.data.decision_monitor?.news?.checked_at && Date.now()-Date.parse(paper.data.decision_monitor.news.checked_at)>360000 ? "采集已超时，请检查服务" : paper.data.decision_monitor?.news?.status || "等待采集"}。消息发布时间与采集时间分别展示，旧消息不会因重新采集而变成新消息。</div>
        {Object.entries(paper.data.decision_monitor?.news?.sources || {}).map(([key,state])=><div className="panel-note" key={key}>{({sina_7x24:"新浪 7×24",cls_public:"财联社公开首页",cninfo_official_disclosure:"巨潮官方首页",eastmoney_announcements_1:"个股公告第 1 批",eastmoney_announcements_2:"个股公告第 2 批"} as Record<string,string>)[key] || key}：{({ok:"采集正常",stale:"消息时间偏旧",empty:"本次无匹配公告",unavailable:"本次不可用，保留旧记录"} as Record<string,string>)[state.status || ""] || state.status} · 本次数量 {state.count || 0} · 最近成功 {state.last_success_at || "--"} · 最新消息 {state.latest_published_at || "仅披露日期"}</div>)}
        {([{key:"news",title:"市场快讯与新闻",match:(source:string)=>source==="sina_7x24" || source==="cls_public"},{key:"announcements",title:"个股公告与风险线索",match:(source:string)=>source!=="sina_7x24" && source!=="cls_public"}]).map(group=><div key={group.key}><h3>{group.title}</h3><div style={{overflow:"auto",maxHeight:520}}><div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>关联股票 / 来源</th><th>提示</th><th>标题与原文</th><th>来源发布时间</th><th>最近采集</th></tr></thead><tbody>{(paper.data.decision_monitor?.news?.items || []).filter(item=>group.match(item.source || "")).slice(0,40).map(item=><tr key={item.id}><td>{item.related_stocks?.length ? item.related_stocks.map(stock=><div key={stock.symbol}>{stock.name || paper.data?.symbol_names?.[stock.symbol] || "名称待同步"} · {stock.symbol}</div>) : item.symbol ? stockLabel(item.symbol) : "市场消息（未做个股归因）"}<small className="table-subline">{({sina_7x24:"新浪财经",cls_public:"财联社",eastmoney_announcement:"东方财富公告转载",cninfo_official_disclosure:"巨潮官方披露"} as Record<string,string>)[item.source || ""] || "公开披露"}</small></td><td>{item.triage==="risk_review"?"风险待核验":item.triage==="catalyst_review"?"催化待核验":"未分类"}</td><td style={{whiteSpace:"normal",minWidth:280,maxWidth:680,overflowWrap:"anywhere"}}><a href={item.url} target="_blank" rel="noreferrer">{item.title}</a></td><td>{item.published_at || (item.published_date ? item.published_date+"（仅日期）" : "时间未知")}<small className="table-subline">首次采集 {item.first_seen_at}</small></td><td>{item.fetched_at}</td></tr>)}</tbody></table></div></div></div>)}
      </Panel><Panel title="公告正文核验与事件审查 · 不自动否决买入" loading={paper.loading} error={paper.error}>
        <div className="panel-note">官方来源、股票代码、正文身份和 PDF 提取完整性分别核验。正文核验通过仍不等于财务影响已确认；事件保持待审查，不直接下单或排除风险。每 10 分钟限量轮转，优先持仓；未覆盖和扫描文档不会冒充完整证据。</div>
        <div className="panel-note">最近执行 {paper.data.decision_monitor?.events?.checked_at || "等待首次运行"} · 已核验文档 {paper.data.decision_monitor?.events?.verified_documents ?? 0} · {paper.data.decision_monitor?.events?.status || "等待采集"}</div>
        {(paper.data.decision_monitor?.events?.items || []).slice(0,16).map(event=><details key={event.id} style={{padding:"10px 0",borderBottom:"1px solid #e0e7ef",overflowWrap:"anywhere"}}><summary style={{cursor:"pointer",whiteSpace:"normal"}}>{event.name || paper.data.symbol_names?.[event.symbol] || "名称待同步"} · {event.symbol} — {event.title} · {event.document_status==="verified"?"来源/身份/提取核验通过":"正文尚未核验"} · 影响待审查</summary><div className="panel-note"><a href={event.url} target="_blank" rel="noreferrer">查看官方原文</a> · 页数 {event.page_count ?? "--"} · 可用时间 {event.available_at} · 哈希 {event.sha256 || "未取得"}</div>{(event.excerpts || []).map((excerpt,index)=><div className="panel-note" key={index}>第 {excerpt.page} 页：{excerpt.text}（{excerpt.statement_type==="negated_or_uncertain"?"含否定或不确定措辞，须结合上下文":"须结合上下文审查"}）</div>)}</details>)}
      </Panel></div></details><details className="cn-legacy-group"><summary>辅助策略与 GitHub 研究</summary><div className="cn-legacy-scroll" tabIndex={0} role="region" aria-label="辅助策略与 GitHub 研究，可独立滚动"><Panel title="辅助策略研究状态" loading={paper.loading} error={paper.error}>
        <AuxiliaryResearchPanel monitor={paper.data.decision_monitor} stockLabel={stockLabel} />
      </Panel>{paper.data.account_kind !== "target_scenario" ? <Panel title="GitHub Skill 运行与复盘" loading={paper.loading} error={paper.error}>
        <div className="quote-strip">
          <div><strong>模式</strong><span>{paper.data.github_skills?.mode === "active" ? "已接入自动决策" : paper.data.github_skills?.mode || "等待状态"}</span></div>
          <div><strong>最近评估</strong><span>{paper.data.github_skills?.latest?.assessment?.as_of || "等待下一收盘评估"}</span></div>
          <div><strong>账户平仓样本（含历史）</strong><span>{paper.data.github_skills?.review?.summary?.total_trades ?? 0}</span></div>
          <div><strong>账户平仓净盈亏（非技能增量）</strong><span>{cnNumber(paper.data.github_skills?.review?.summary?.total_pnl ?? 0)}</span></div>
        </div>
        {paper.data.github_skills?.latest?.assessment?.phase === "intraday_preview" ? <div className="panel-note">盘中预筛选：当前市场快照与已完成日线指标分别记录截止时间；最终选股和仓位在收盘后重新评估。</div> : null}
        {paper.data.github_skills?.latest?.assessment?.native_entry_allocations?.length ? <div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>组合预候选</th><th>原策略条件</th><th>影子融合分</th><th>影子研究权重</th></tr></thead><tbody>{paper.data.github_skills.latest.assessment.native_entry_allocations.map(row => <tr key={row.symbol}><td>{stockLabel(row.symbol)}</td><td>{row.strategy}</td><td>{cnNumber(row.score)}</td><td>{pctDecimal(row.target_weight)}</td></tr>)}</tbody></table></div> : null}
        <div className="panel-note">当前为固定规则的影子研究，动量、低波动和技术融合分不改变执行候选与分仓上限。以下分数与研究权重仅供对照；真正订单以盘后原生候选及盘中检查为准。历史收益包含既有情景记录。</div>
        {paper.data.github_skills?.sources?.map(source => <div className="panel-note" key={source.repository}>{source.repository} · 固定版本 {String(source.commit || "未提供").slice(0, 12)}</div>)}
        {paper.data.github_skills?.latest ? <><div className="panel-note">数据截止 {paper.data.github_skills.latest.assessment?.as_of} · 输入校验 {String(paper.data.github_skills.latest.assessment?.input_hash || "未提供").slice(0, 16)} · 评估模式 {paper.data.github_skills.latest.mode}</div><div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>股票名称 / 代码</th><th>影子融合分</th><th>影子研究权重</th><th>数据状态</th></tr></thead><tbody>{(paper.data.github_skills.latest.assessment?.candidates || []).slice().sort((a,b) => b.score-a.score).slice(0,20).map(row => <tr key={row.symbol}><td>{stockLabel(row.symbol)}</td><td>{cnNumber(row.score)}</td><td>{pctDecimal(row.target_weight)}</td><td>{row.eligible ? "可评估" : (row.reasons || []).join("；")}</td></tr>)}</tbody></table></div></> : null}
      </Panel>
      : null}</div></details><details className="cn-legacy-group"><summary>历史选股池与候选</summary><div className="cn-legacy-scroll" tabIndex={0} role="region" aria-label="历史选股池与候选，可独立滚动"><Panel title="每日动态选股池" loading={paper.loading} error={paper.error}>
        {universe ? <>
          <div className="quote-strip">
            <div><strong>基础快照</strong><span>{cnNumber(universe.base_count, 0)} 只</span></div>
            <div><strong>合格标的</strong><span>{cnNumber(universe.eligible_count, 0)} 只</span></div>
            <div><strong>深度行情预算</strong><span>{cnNumber(universe.request_budget, 0)} / 上限 {cnNumber(universe.history_limit, 0)} 只</span></div>
            <div><strong>元数据</strong><span>{universe.metadata_source === "ths_meta_current" ? "同花顺当日证券目录" : universe.metadata_source}</span></div>
          </div>
          {universe.metadata_source === "static_fallback" ? <div className="panel-note">当日证券目录不可用，本次仅使用静态目录做风险观察，系统已禁止新增买入。</div> : null}
          <div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>排名</th><th>代码</th><th>名称</th><th>行业</th><th>成交额</th><th>成交量</th><th>深度分析</th><th>筛选结果</th></tr></thead><tbody>{universe.rows.filter((item) => item.selected).slice(0, 50).map((item) => <tr key={`${universe.trade_date}-${item.symbol}`}><td>{item.rank ?? "风险跟踪"}</td><td>{item.symbol}</td><td>{item.name}</td><td>{item.industry || "未标注"}</td><td>{cnNumber(item.turnover, 0)}</td><td>{cnNumber(item.volume, 0)}</td><td>{item.selected ? "是" : "否"}</td><td title={item.reason}>{item.eligible ? "允许参与策略筛选" : item.reason}</td></tr>)}</tbody></table></div>
          <div className="panel-note">规则版本 {universe.rule_version}；交易日 {universe.trade_date}；市场快照就绪时间 {universe.snapshot_ready_at || "--"}。已有持仓和待成交订单会被强制纳入风险跟踪，但不因此获得买入资格。</div>
        </> : <div className="empty-state">尚无动态选股快照。下一次合格交易日运行后会保存成交额排名、过滤结果和数据来源。</div>}
      </Panel><Panel title="当日筛选结果与入选标的" loading={paper.loading} error={paper.error}>
        {paper.data.candidates.length ? <div role="region" aria-label="筛选结果横向滚动区" tabIndex={0} style={{width:"100%",maxWidth:"100%",minWidth:0,overflowX:"auto"}}><div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>日期</th><th>排名</th><th>股票名称 / 代码</th><th>组合分</th><th>策略共识</th><th>入选</th><th>止损</th><th>止盈</th><th>依据</th></tr></thead><tbody>{paper.data.candidates.slice(0, 20).map((item) => <tr key={`${item.trade_date}-${item.symbol}`}><td>{item.trade_date}</td><td>{item.selection_rank}</td><td>{stockLabel(item.symbol)}</td><td>{cnNumber(item.selection_score, 2)}</td><td><strong>{item.strategy_name}</strong><small className="table-subline">{item.strategy_votes?.map((vote) => `${vote.strategy} ${cnNumber(Number(vote.score || 0), 1)}`).join(" · ") || "历史记录未保存投票明细"}</small></td><td>{item.selected ? "是" : "否"}</td><td>{item.stop_loss_price ? cnNumber(item.stop_loss_price, 2) : "--"}</td><td>{item.take_profit_price ? cnNumber(item.take_profit_price, 2) : "--"}</td><td title={item.reason} style={{whiteSpace:"normal",overflowWrap:"anywhere",minWidth:280,maxWidth:520,lineHeight:1.7}}>{item.reason}</td></tr>)}</tbody></table></div></div> : <div className="empty-state">尚无合格日线数据或买入候选。系统不会因缺失/过期行情而虚构筛选结果。</div>}
      </Panel></div></details><details className="cn-legacy-group"><summary>历史运行日志与净值</summary><div className="cn-legacy-scroll" tabIndex={0} role="region" aria-label="历史运行日志与净值，可独立滚动"><Panel title="每日运行记录" loading={paper.loading} error={paper.error}>
        {paper.data.runs?.length ? <div className="a-readable-table" role="region" aria-label="完整表格，可横向滚动" tabIndex={0}><table><thead><tr><th>交易日</th><th>状态</th><th>尝试次数</th><th>完成时间</th><th>审计信息</th></tr></thead><tbody>{paper.data.runs.map((item) => <tr key={item.trade_date}><td>{item.trade_date}</td><td>{runStatusLabel(item.status)}</td><td>{cnNumber(Number(item.attempt_count || 0), 0)}</td><td>{item.completed_at || "--"}</td><td title={item.message}>{item.message}</td></tr>)}</tbody></table></div> : <div className="empty-state">尚无运行记录。系统每个交易日都会记录完成、部分完成、跳过或失败原因。</div>}
      </Panel><Panel title="净值曲线" loading={paper.loading} error={paper.error}>
        {curve.length ? <EquityLineChart values={curve.map((item) => item.equity)} labels={curve.map((item) => item.trade_date)} color="#23836f" /> : <div className="empty-state">暂无净值快照，首个合格交易日完成后开始累计。</div>}
      </Panel></div></details></div></details>

    </section>
  );
}

function PaperTradingAccessGate({ auth }: { auth: AuthState }) {
  const summary = useApi<PaperTradingPayload>(apiPath("/api/paper-trading/strategy-summary"), {
    status: "loading",
    mode: "paper_only",
    metrics: { total_return: 0, max_drawdown: 0, sharpe: 0 },
    position_overview: [],
    positions: [], candidates: [], orders: [], equity: [], runs: [], universe: null, fill_count: 0, total_fees: 0,
  });
  const strategies = summary.data.strategy_results || [];
  return (
    <section className="stack paper-access-page">
      <div className="paper-access-hero">
        <div className="paper-access-mark"><ShieldAlert size={24} /></div>
        <div>
          <span className="eyebrow">SYSTEM PAPER ACCOUNT · READ-ONLY PREVIEW</span>
          <h1>自动纸面交易 · 目标情景账户</h1>
          <p>系统每天根据真实日线行情进行选股、策略判断和模拟成交。这里先展示公开运行状态；登录后才能查看你的具体持仓、订单、成交价和收益明细。</p>
        </div>
        <div className="paper-access-state"><span className="status-dot" /> 纸面模式运行中</div>
      </div>
      <Panel title="当前策略运行摘要" loading={summary.loading}>
        <div className="strategy-preview-grid">
          {strategies.map((item) => (
            <div className="strategy-preview-card" key={item.strategy}>
              <div><strong>{item.strategy}</strong><span>{item.enabled ? "已启用" : "未启用"}</span></div>
              <b>{cnNumber(Number(item.score || 0), 2)}</b>
              <small>候选 {cnNumber(Number(item.candidate_count || 0), 0)} · 持仓明细登录后查看</small>
            </div>
          ))}
          {!strategies.length ? <div className="empty-state">正在读取策略运行摘要...</div> : null}
        </div>
        <div className="paper-access-total">
          <span>组合判断</span><strong>{summary.data.combined_strategy?.result || "等待下一次运行"}</strong>
          <span>组合总分</span><strong>{cnNumber(Number(summary.data.combined_strategy?.score || 0), 2)}</strong>
        </div>
      </Panel>
      <Panel title="当前纸面持仓概览">
        {summary.data.position_overview?.length ? (
          <div className="public-position-list">
            {summary.data.position_overview.map((item) => (
              <div className="public-position-row" key={item.symbol}>
                <div><strong>{item.name || "名称待同步"}</strong><small>{item.exchange || "A股"} · {item.symbol}</small></div>
                <span>{item.strategy_name || "自动策略组合"}</span>
              </div>
            ))}
          </div>
        ) : <div className="empty-state">当前没有已建立的纸面持仓。</div>}
        <div className="panel-note">这里展示当前持仓标的概览；登录后可查看数量、成本价、现价、市值、盈亏和止损止盈。</div>
      </Panel>
      <div className="paper-access-columns">
        <Panel title="登录后可以查看">
          <div className="access-feature-list">
            <span>✓ 股票名称、代码和所属策略</span>
            <span>✓ 数量、成本价、现价和持仓市值</span>
            <span>✓ 浮动盈亏、盈亏率和仓位占比</span>
            <span>✓ 每日订单、成交价、费用和拒绝原因</span>
          </div>
        </Panel>
        <Panel title="执行规则">
          <div className="access-feature-list muted-list">
            <span>收盘信号 → 下一可用交易日开盘模拟成交</span>
            <span>遵守100股整手、T+1、涨跌停和交易费用</span>
            <span>只生成纸面记录，不发送真实委托</span>
          </div>
        </Panel>
      </div>
      <LoginPanel title="登录后进入纸面账户" auth={auth} />
    </section>
  );
}

function Content({ active, market, auth }: { active: string; market: string; auth: AuthState }) {
  if (active === "opend-live" && market === "us") return <section className="panel live-board-panel"><iframe title="OpenD 美股实时自选与日线" src="/us-live/" className="live-board-frame" /></section>;
  if (active === "login") return <LoginPanel title="登录 AQuant" auth={auth} />;
  if (active === "dashboard") return <Dashboard market={market} token={auth.token} />;
  if (active === "data") return <DataCenterV2 market={market} />;
  if (active === "screener") return <ScreenerV2 market={market} />;
  if (market === "us" && (active === "strategy" || active === "paper") && !auth.token) return <LoginPanel title={active === "strategy" ? "登录美股策略中心" : "登录美股独立模拟账户"} auth={auth} />;
  if (active === "strategy" && market === "us") return <USStrategyCenter token={auth.token} />;
  if (active === "strategy") return <StrategyCenterV2 market={market} auth={auth} />;
  if (active === "backtest") return <BacktestV2 market={market} />;
  if (active === "paper" && !auth.token) return <PaperTradingAccessGate auth={auth} />;
  if (active === "paper" && market === "us") return <USPaperTerminal token={auth.token} />;
  if (active === "paper") return <PaperTradingTerminal token={auth.token} />;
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
  const usBoard = useApi<USQuantBoard>(withMarket(apiPath("/api/us-quant/board?max_price=100"), market), { status: "warming", items: [], maxPrice: 100, paperOnly: true }, marketTick);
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
      {market === "us" && (
        <Panel title="美股量化看板 · $100 以下" loading={usBoard.loading && usBoard.data.items.length === 0} error={usBoard.error}>
          <div className="panel-note">
            Futu OpenD 实时快照 · 540 日历史日线 · 趋势动量 + 多因子组合 · 仅纸面研究，不提交真实订单
            {usBoard.data.updatedAt ? ` · 更新 ${new Date(usBoard.data.updatedAt * 1000).toLocaleTimeString("zh-CN")}` : ""}
          </div>
          {usBoard.data.items.length === 0 ? (
            <div className="empty-state">正在从 Futu OpenD 拉取候选池并计算量化分数，稍后自动出现。</div>
          ) : (
            <table>
              <thead><tr><th>排名</th><th>代码 / 名称</th><th>现价</th><th>今日涨跌</th><th>组合分</th><th>组合判断</th><th>数据时点</th></tr></thead>
              <tbody>{usBoard.data.items.map((item, index) => (
                <tr key={item.symbol}>
                  <td>{index + 1}</td>
                  <td><strong>{item.symbol}</strong><br /><small>{item.name}</small></td>
                  <td>${item.latestClose.toFixed(2)}</td>
                  <td className={item.changePct >= 0 ? "up" : "down"}>{signedPct(item.changePct)}</td>
                  <td><strong>{item.score}</strong> / 100</td>
                  <td>{item.signal}</td>
                  <td>{item.asOf || "-"}</td>
                </tr>
              ))}</tbody>
            </table>
          )}
          <div className="panel-note">{usBoard.data.methodology ?? "量化排序会同时报告两个策略结果；分数越高只表示历史规则下相对靠前，不代表未来收益保证。"}</div>
        </Panel>
      )}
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
              <em>{market === "us" ? "Futu OpenD 实时" : item.market}</em>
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
  if (auth.account?.role !== "admin") {
    return (
      <section className="stack">
        <Panel title="管理后台">
          <div className="notice">
            <ShieldAlert size={20} />
            <span>当前账号没有管理员权限，请使用管理员账号登录。</span>
          </div>
        </Panel>
      </section>
    );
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
            <p>美股模式已接入 Futu OpenD 实时行情、分时数据和纸面量化看板；切换到美股后可直接查看。</p>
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
  const [password, setPassword] = useState("");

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
