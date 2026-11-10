import {RepairWeeklyReview} from './RepairWeeklyReview';
import {ExitProtectionPanel} from './ExitProtectionPanel';
import {SharedResearchDetails} from "./SharedResearchDetails";
import { OperationalReviewCard, type OperationalReviewData } from "./OperationalReviewCard";
import { describePaperOrder, PaperOrderExplanation } from "./PaperOrderExplanation";
import { useEffect, useState, useRef, type ReactNode } from "react";

export const MANAGERS = [
  {
    id: "trend_momentum",
    name: "趋势动量",
    description: "跟踪趋势延续与动量确认",
  },
  { id: "breakout", name: "突破策略", description: "观察关键价位突破与有效性" },
  {
    id: "volume_trend",
    name: "放量趋势",
    description: "检查成交量与价格趋势共振",
  },
  {
    id: "trend_repair",
    name: "趋势分歧修复策略",
    description: "识别回撤后的结构修复机会",
  },
] as const;
export function ReadableDialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const dialog = ref.current;
    dialog?.showModal();
    return () => { dialog?.close(); previous?.focus(); };
  }, []);
  return <dialog ref={ref} className="dialog" aria-label={title} onCancel={e => { e.preventDefault(); onClose(); }}>
    <header><h2>{title}</h2><button autoFocus onClick={onClose}>关闭</button></header>{children}
  </dialog>;
}

export type Bar = {
  date?: string;
  trade_date?: string;
  open: number;
  high: number;
  low: number;
  close: number;
};
export type Decision = {
  shared_research_ref?: {context_id?:string};
  id: string;
  manager_id: string;
  symbol: string;
  name?: string;
  phase?: string;
  action?: string;
  reason?: string;
  trigger?: string;
  invalidation?: string;
  evidence_time?: string;
  status?: string;
  raw_action?: string;
  raw_status?: string;
  shape_matched?: boolean;
  strategy_version?: string;
  checks?: {label:string;state:string;value:string;rule:string}[];
  evidence_refs?: (
    | string
    | { title?: string; url?: string; available_at?: string; status?: string }
  )[];
  sector_peers?: string[];
  gaps?: string[];
  bars?: Bar[];
  entry_price?: number;
  invalidation_price?: number;
};
export type WorkbenchData = {
  operational_review?: OperationalReviewData;
  price_series?:Record<string,Bar[]>;
  watchlist?: {
    name?: string;
    manager_id: string;
    symbol: string;
    created_at?: string;
    notes?: { note?: string; created_at?: string }[];
  }[];
  account?: { equity?: number; cash?: number; valuation?: string; independent_allocation?: boolean; capital_policy?: {version?:string;common_free?:number;gross_cap?:number|null;technology_cap?:number;defense_cap?:number} };
  coverage?: {
    evaluated?: number;
    eligible?: number;
    limit?: number;
    mode?: string;
  };
  latest_run?: Run;
  as_of?: string;
  research_date?: string;
  latest_completed_date?: string;
  execution_date?: string;
  research_notice?: string;
  quote_time?: string;
  cutoff?: string;
  execution_status?: string;
  evidence_pipeline_status?: string;
  empty_reason?: string;
  managers?: {
    id: string;
    name?: string;
    counts?: Partial<
      Record<
        "watch" | "candidate" | "planned" | "filled" | "rejected" | "holdings",
        number | null
      >
    >;
    status?: string;
    empty_reason?: string;
    capital?: number | null;
    cash_scope?: string;
    last_run?: string;
    quote_time?: string;
    summary?: string;
  }[];
  decisions?: Decision[];
  operations?: {
    id: string;
    manager_id?: string;
    symbol: string;
    name?: string;
    decision_time?: string;
    submitted_at?: string;
    filled_at?: string;
    side?: string;
    quantity?: number;
    price?: number;
    fee?: number;
    reason?: string;
    manager_name?: string;
    status?: string;
    version?: string;
    time_note?: string;
    submitted_timezone?: string;
    legacy_aggregate?: boolean;
  }[];
};
type Report = {
  id: string;
  title: string;
  manager_id?: string;
  as_of?: string;
  summary?: string;
  content?: string;
};
export type Run = {
  as_of?:string; effective_day?:string; requested_day?:string; cutoff?:string;
  processed?: number;
  max_symbols?: number;
  eligible_count?: number;
  errors?: { symbol?: string; error?: string }[];
  excluded?: { symbol?: string; reason?: string }[];
  summary?: { top_candidates?: Record<string, unknown[]> | unknown[] };
  id: string;
  status: string;
  progress?: number;
  message?: string;
  cached?: boolean;
  error?: string;
};
type Filters = {
  layer?:string;
  phase?: string;
  date: string;
  manager: string;
  symbol: string;
  action: string;
  status: string;
};
const managerName = (id?: string) =>
  MANAGERS.find((m) => m.id === id)?.name || id || "归属未提供";
const value = (v: unknown) =>
  v === undefined || v === null || v === "" ? "—" : String(v);
const money = (v?: number) => typeof v === "number" && Number.isFinite(v) ? v.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—";
const labels: Record<string, string> = {
  watch: "观察",
  candidate: "候选",
  planned: "计划",
  filled: "成交",
  rejected: "拒绝",
  buy: "买入",
  sell: "卖出",
  hold: "持有",
  pending: "待处理",
  completed: "已完成",
  running: "运行中",
  failed: "失败",
  queued: "排队中",
};
const label = (v?: string) => (v ? labels[v] || v : "—");
const css = `.cn-four{--blue:#2563eb;--navy:#152c50;color:var(--navy);font:14px/1.5 system-ui,sans-serif;background:#f3f7fc;border:1px solid #dae5f3;border-radius:14px;padding:20px;margin:16px 0}.cn-four *{box-sizing:border-box}.cn-four h2,.cn-four h3,.cn-four p{margin:0}.cn-four h2{font-size:21px}.cn-four h3{font-size:16px}.cn-four small,.cn-four .muted{color:#64748b}.cn-four header,.cn-four .toolbar,.cn-four .meta{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.cn-four header{justify-content:space-between;margin-bottom:14px}.cn-four .meta{font-size:12px;margin:12px 0}.cn-four button,.cn-four input,.cn-four select{font:inherit;padding:7px 10px;border:1px solid #ccd9eb;border-radius:7px;background:white;color:#173659}.cn-four button{cursor:pointer}.cn-four button:hover,.cn-four button[aria-pressed=true]{border-color:var(--blue);background:#eff6ff}.cn-four button:disabled{opacity:.55;cursor:wait}.cn-four .primary{background:var(--blue);color:white;border-color:var(--blue)}.cn-four .cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.cn-four .card{background:white;border:1px solid #d9e4f1;border-radius:10px;padding:15px;min-width:0}.cn-four .card.selected{border:2px solid var(--blue);padding:14px}.cn-four .card>button{display:block;text-align:left;border:0;padding:0;width:100%;background:transparent}.cn-four .counts{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;margin:14px 0}.cn-four .counts span{font-size:11px;text-align:center;color:#64748b}.cn-four .counts b{display:block;font-size:19px;color:#173659}.cn-four section{margin-top:18px}.cn-four .toolbar{padding:12px 0}.cn-four label{display:flex;gap:6px;align-items:center;font-size:12px}.cn-four input{max-width:160px}.cn-four .table-wrap{overflow:auto;background:white;border:1px solid #d9e4f1;border-radius:9px}.cn-four table{width:100%;border-collapse:collapse;font-size:12px}.cn-four th{background:#eaf1fc;text-align:left;white-space:nowrap}.cn-four td,.cn-four th{padding:10px;border-bottom:1px solid #e5edf7;vertical-align:top}.cn-four td{min-width:80px}.cn-four .empty{padding:24px;text-align:center;color:#64748b;background:white;border-radius:8px}.cn-four .error{padding:10px;background:#fff1f2;color:#9f1239;border-radius:8px}.cn-four .detail{padding:14px;background:#f8fbff;min-width:min(560px,78vw)}.cn-four .research-checks{list-style:none;padding:0;display:grid;gap:8px;margin:12px 0}.cn-four .research-checks li{padding:9px;border-left:3px solid #d97706;background:#fff8eb;display:grid;gap:3px;white-space:normal}.cn-four .research-checks li[data-state=passed]{border-color:#059669;background:#edf9f4}.cn-four .research-checks li[data-state=failed]{border-color:#dc2626;background:#fff1f2}.cn-four .detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.cn-four svg{width:100%;max-height:210px;background:white}.cn-four .dialog-backdrop{position:fixed;inset:0;background:#10243d88;display:grid;place-items:center;z-index:1000}.cn-four .dialog{background:white;width:min(760px,94vw);max-height:85vh;overflow:auto;padding:24px;border-radius:12px}.cn-four article{padding:12px 0;border-bottom:1px solid #e5edf7}.cn-four pre{white-space:pre-wrap;font:inherit}.cn-four .notice{padding:9px 12px;background:#eaf1fc;border-radius:7px}.cn-four details summary{cursor:pointer;color:#2563eb}.cn-four .run{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px}@media(max-width:1000px){.cn-four .cards{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:600px){.cn-four{padding:12px}.cn-four .cards,.cn-four .detail-grid{grid-template-columns:1fr}}
.cn-four{font-size:15px;min-width:0;max-width:1600px;width:100%;margin:16px auto;overflow-wrap:anywhere;container-type:inline-size}.cn-four *{min-width:0}.cn-four .meta,.cn-four label,.cn-four small,.cn-four .counts span{font-size:14px}.cn-four button,.cn-four input,.cn-four select{min-height:36px}.cn-four input[type=checkbox]{min-height:20px;min-width:20px}.cn-four .table-wrap{max-width:100%;min-width:0}.cn-four table{table-layout:fixed;min-width:720px}.cn-four table td,.cn-four table th{font-size:14px!important;white-space:normal!important;overflow-wrap:anywhere;word-break:normal;min-width:0;line-height:1.6}.cn-four table th:nth-child(1){width:16%}.cn-four table th:nth-child(2){width:14%}.cn-four table th:nth-child(3){width:19%}.cn-four table th:nth-child(4){width:34%}.cn-four table th:nth-child(5){width:17%}.cn-four .operations-table th{width:auto!important}.cn-four .detail{min-width:0;padding:0}.cn-four .detail-grid{grid-template-columns:minmax(200px,1fr) minmax(0,1fr);align-items:start}.cn-four .detail p,.cn-four .dialog p,.cn-four .dialog pre{white-space:pre-wrap;overflow-wrap:anywhere}.cn-four .dialog{position:fixed;border:1px solid #ccd9eb;color:var(--navy);font:15px/1.65 system-ui,sans-serif;width:min(1100px,calc(100vw - 32px));max-width:1100px;max-height:90dvh;margin:auto;padding:24px;overflow:auto;overflow-wrap:anywhere}.cn-four .dialog::backdrop{background:#10243d99}.cn-four .dialog header{position:sticky;top:-24px;background:white;padding:10px 0;z-index:1}.cn-four .cards{grid-template-columns:repeat(2,minmax(0,1fr))}.cn-four .counts{gap:6px}.cn-four .manager-explanation summary{min-height:36px;padding:6px 0}.cn-four .manager-explanation p{white-space:pre-wrap;overflow-wrap:anywhere}.cn-four .conflicts>summary{font-size:16px;padding:10px 0}.cn-four .detail-grid figure{width:100%;min-width:200px}
@container(min-width:1350px){.cn-four .cards{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:600px){.cn-four .cards,.cn-four .detail-grid{grid-template-columns:1fr}.cn-four .dialog{padding:16px;width:calc(100vw - 20px)}.cn-four .dialog header{top:-16px}.cn-four .toolbar label{flex-wrap:wrap}}

.cn-four input,.cn-four select{width:auto;max-width:100%}.cn-four .toolbar label{white-space:nowrap;flex-wrap:wrap}.cn-four input[type=checkbox]{width:20px;height:20px;min-height:0;padding:0;flex:0 0 20px}
@container(max-width:700px){.cn-four .cards,.cn-four .detail-grid{grid-template-columns:1fr}.cn-four table,.cn-four tbody,.cn-four tr,.cn-four td{display:block;width:100%;min-width:0}.cn-four thead{display:none}.cn-four tr{padding:10px;border-bottom:2px solid #ccd9eb}.cn-four table td{padding:7px 4px;border:0}.cn-four td::before{content:attr(data-label);display:block;font-weight:650;color:#52677f;margin-bottom:3px}.cn-four input,.cn-four select,.cn-four button{font-size:16px}}
`;

export function PriceChart({ decision: d }: { decision: Decision }) {
  const bars = (d.bars || []).filter((b) =>
    [b.open, b.high, b.low, b.close].every(Number.isFinite),
  );
  if (!bars.length)
    return <p className="muted">暂无 OHLC 行情，无法绘制价格图。</p>;
  const prices = bars
    .flatMap((b) => [b.high, b.low])
    .concat(
      [d.entry_price, d.invalidation_price].filter(
        (p): p is number => typeof p === "number" && Number.isFinite(p),
      ),
    );
  const lo = Math.min(...prices),
    hi = Math.max(...prices),
    y = (p: number) => 170 - ((p - lo) / (hi - lo || 1)) * 140,
    x = (i: number) => 35 + ((i + 0.5) * 620) / bars.length;
  return (
    <figure style={{ margin: 0 }}>
      <svg
        viewBox="0 0 700 205"
        role="img"
        aria-label={`${d.name || d.symbol} OHLC 行情及触发失效价`}
      >
        <text x="2" y="20" fontSize="10">
          {hi.toFixed(2)}
        </text>
        <text x="2" y="175" fontSize="10">
          {lo.toFixed(2)}
        </text>
        {bars.map((b, i) => (
          <g
            key={`${b.date}-${i}`}
            stroke={b.close >= b.open ? "#dc2626" : "#059669"}
          >
            <line x1={x(i)} x2={x(i)} y1={y(b.high)} y2={y(b.low)} />
            <rect
              x={x(i) - Math.min(5, 220 / bars.length)}
              y={Math.min(y(b.open), y(b.close))}
              width={Math.min(10, 440 / bars.length)}
              height={Math.max(1, Math.abs(y(b.open) - y(b.close)))}
              fill={b.close >= b.open ? "#dc2626" : "#059669"}
            />
          </g>
        ))}
        {[
          { p: d.entry_price, c: "#2563eb", t: "触发" },
          { p: d.invalidation_price, c: "#d97706", t: "失效" },
        ].map((l) =>
          typeof l.p === "number" && Number.isFinite(l.p) ? (
            <g key={l.t}>
              <line
                x1="35"
                x2="665"
                y1={y(l.p)}
                y2={y(l.p)}
                stroke={l.c}
                strokeDasharray="5 4"
              />
              <text x="550" y={y(l.p) - 4} fontSize="11" fill={l.c}>
                {l.t} {l.p}
              </text>
            </g>
          ) : null,
        )}
        <text x="35" y="199" fontSize="10">
          {bars[0].date || bars[0].trade_date}
        </text>
        <text x="550" y="199" fontSize="10">
          {bars[bars.length - 1].date || bars[bars.length - 1].trade_date}
        </text>
      </svg>
      <figcaption className="muted">
        历史行情；蓝线为触发价，橙线为失效价（有数据时展示）。
      </figcaption>
    </figure>
  );
}

export function WorkbenchView({
  data,
  filters,
  onFilter,
  onWatch,
  stockLabel,
  researchToken,
}: {
  researchToken?:string;
  data?: WorkbenchData;
  filters: Filters;
  onFilter: (key: keyof Filters, v: string) => void;
  onWatch?: (d: Decision) => void;
  stockLabel?: string;
}) {
  const [weeklyOpen,setWeeklyOpen]=useState(false);
  const [tab, setTab] = useState<"decisions" | "watchlist">("decisions");
  const [showRejected, setShowRejected] = useState(false);
  const [selectedDecision, setSelectedDecision] = useState<Decision | null>(null);
  const [selectedOperation, setSelectedOperation] = useState<NonNullable<WorkbenchData["operations"]>[number] | null>(null);
  const decisions = (data?.decisions || []).filter(
    (d) =>
      (!filters.manager || d.manager_id === filters.manager) &&
      (!filters.symbol ||
        `${d.symbol} ${d.name || ""}`
          .toLowerCase()
          .includes(filters.symbol.toLowerCase())) &&
      (!filters.action || d.action === filters.action) &&
      (!filters.status || d.status === filters.status) &&
      (!filters.phase || d.phase === filters.phase) && matchesLayer(d,filters.layer),
  );
  const operations = (data?.operations || []).filter(
    (o) =>
      (!filters.manager || o.manager_id === filters.manager) &&
      (!filters.symbol ||
        `${o.symbol} ${o.name || ""}`
          .toLowerCase()
          .includes(filters.symbol.toLowerCase())),
  );
  const conflicts = Object.entries(
    (data?.decisions || []).reduce<Record<string, Decision[]>>((a, d) => {
      (a[d.symbol] ||= []).push(d);
      return a;
    }, {}),
  ).filter(
    ([, ds]) =>
      new Set(ds.map((d) => d.manager_id)).size > 1 &&
      new Set(ds.map((d) => `${d.action}|${d.phase}`)).size > 1,
  );
  return (
    <>
      <div className="meta">
        <span>研究日期：{value(data?.research_date || data?.as_of)}</span>
        <span>执行日期：{value(data?.execution_date)}</span>
        <span>行情时间：{value(data?.quote_time)}</span>
        <span>决策截止：{value(data?.cutoff)}</span>
        <span>执行：{data?.execution_status || "独立执行待接入"}</span>
        {stockLabel && <span>当前关注：{stockLabel}</span>}
      </div>
      {data?.research_notice && <p className="notice" role="status">{data.research_notice}</p>}
      {weeklyOpen && researchToken && <RepairWeeklyReview token={researchToken} onClose={()=>setWeeklyOpen(false)}/>}
      {weeklyOpen && !researchToken && <p role='alert'>登录后可查看每周复盘。<button onClick={()=>setWeeklyOpen(false)}>关闭</button></p>}
      <div className="cards">
        {MANAGERS.map((m) => {
          const record = data?.managers?.find((r) => r.id === m.id);
          return (
            <article
              className={`card ${filters.manager === m.id ? "selected" : ""}`}
              key={m.id}
            >
              <button
                aria-pressed={filters.manager === m.id}
                onClick={() =>
                  onFilter("manager", filters.manager === m.id ? "" : m.id)
                }
              >
                <h3>{m.name}</h3>
                <small>{m.description}</small>
              </button>
              <div className="counts">
                {(
                  [
                    "watch",
                    "candidate",
                    "planned",
                    "filled",
                    "rejected",
                  ] as const
                ).map((k) => (
                  <span key={k}>
                    <b>{value(record?.counts?.[k])}</b>
                    {labels[k]}
                  </span>
                ))}
              </div>
              <small>{record?.status || "独立执行待接入"}</small>
              {record?.empty_reason && <details className="manager-explanation"><summary>运行状态说明</summary><p>{record.empty_reason}</p></details>}
              <p>{record?.summary}</p>
              <p>
                {record?.cash_scope==='shared'?'归属持仓市值：':'资金：'}{record?.capital == null ? "资金未分配" : record.capital}{" "}
                · 持仓：{value(record?.counts?.holdings)}
              </p>
              <small>
                最近运行：{beijingTime(record?.last_run)}
                <br />
                行情：{value(record?.quote_time)}
              </small>
              {m.id === "trend_repair" && (
                <div className="run">
                  <button
                    onClick={() => {
                      onFilter("manager", m.id);
                      onFilter("action", "");
                      onFilter("phase", "");onFilter("layer", "shape");
                      onFilter("status", "");
                      setTab("decisions");
                    }}
                  >
                    查看形态候选
                  </button>
                  <button
                    onClick={() => {
                      onFilter("manager", m.id);
                      onFilter("status", "");
                      setTab("watchlist");
                    }}
                  >
                    观察名单
                  </button>
                  <button onClick={()=>setWeeklyOpen(true)}>每周复盘</button>
                </div>
              )}
            </article>
          );
        })}
      </div>
      <div className="toolbar" aria-label="筛选条件">
        <label>
          日期
          <input
            type="date"
            value={filters.date}
            onChange={(e) => onFilter("date", e.target.value)}
          />
        </label>
        <label>
          经理
          <select
            value={filters.manager}
            onChange={(e) => onFilter("manager", e.target.value)}
          >
            <option value="">全部经理</option>
            {MANAGERS.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          股票
          <input
            placeholder="名称 / 代码"
            value={filters.symbol}
            onChange={(e) => onFilter("symbol", e.target.value)}
          />
        </label>
        <label>
          动作
          <select
            value={filters.action}
            onChange={(e) => onFilter("action", e.target.value)}
          >
            <option value="">全部</option>
            {["拟买入", "继续观察", "未入选"].map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </select>
        </label>
        <label>
          状态
          <select
            value={filters.status}
            onChange={(e) => onFilter("status", e.target.value)}
          >
            <option value="">全部</option>
            {[
              "独立执行待启用",
              "未形成订单",
              "已成交",
              "待执行",
              "已拒绝",
              "已取消",
            ].map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </select>
        </label>
        <label>
          阶段
          <select
            value={filters.phase || ""}
            onChange={(e) => onFilter("phase", e.target.value)}
          >
            <option value="">全部阶段</option>
            {[
              "入场条件齐全",
              "形态匹配待证据",
              "修复待确认",
              "形态排除",
              "继续观察",
            ].map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
      </div>
      <label>候选层级<select value={filters.layer || ""} onChange={e=>onFilter("layer",e.target.value)}><option value="">全部记录</option><option value="shape">形态候选（含待证据）</option><option value="evidence">形态匹配待证据</option><option value="entry">入场条件齐全</option></select></label><RuntimeSummary data={data} />
      <OperationalReviewCard data={data?.operational_review} />
      <section id="cn-manager-operations" className="cn-paper-anchor">
        <h3>实际操作记录</h3>
        <button onClick={() => downloadOperations(operations)}>
          导出当前操作 CSV
        </button>
        <p className="muted">
          仅展示已记录的操作；观察、候选、计划与成交分别计数。操作表按日期、经理和股票筛选。
        </p>
        {!operations.length ? (
          <p className="empty">暂无实际操作记录，未生成模拟成交或资金数据。</p>
        ) : (
          <div className="table-wrap cn-manager-operations-scroll" tabIndex={0} role="region" aria-label="四经理实际操作，可独立滚动">
            <table className="operations-table">
              <thead>
                <tr>
                  {[
                    "股票",
                    "经理归属",
                    "方向 / 数量",
                    "价格 / 费用",
                    "状态 / 版本",
                    "原因与成交明细",
                  ].map((t) => (
                    <th key={t}>{t}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {operations.map((o) => (
                  <tr key={o.id}>
                    <td data-label="股票">
                      {o.name} {o.symbol}
                    </td>
                    <td data-label="经理归属">
                      {o.manager_name ||
                        (o.legacy_aggregate
                          ? "历史汇总（未拆分经理）"
                          : managerName(o.manager_id))}
                    </td>
                    <td data-label="方向 / 数量">{label(o.side)}<br />数量：{value(o.quantity)}</td>
                    <td data-label="价格 / 费用">价格：{value(o.price)}<br />费用：{value(o.fee)}</td>
                    <td data-label="状态 / 版本">{describePaperOrder({status:o.status,rejection_reason:o.reason}).statusLabel}<br />版本：{value(o.version)}</td>
                    <td data-label="原因与成交明细"><p style={{whiteSpace:"normal",overflowWrap:"anywhere"}}>{describePaperOrder({status:o.status,rejection_reason:o.reason}).reason}</p><button onClick={() => setSelectedOperation(o)}>查看完整原因与成交明细</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section>
        <details className="conflicts"><summary>经理分歧 · {conflicts.length} 只 · 展开查看</summary>
        <div className="cn-manager-conflicts-scroll" tabIndex={0} role="region" aria-label="经理分歧，可独立滚动">{conflicts.length ? (
          conflicts.map(([symbol, ds]) => (
            <details key={symbol}>
              <summary>
                {ds[0].name} {symbol} · 查看不同判断
              </summary>
              {ds.map((d) => (
                <p key={d.id}>
                  {managerName(d.manager_id)}：{label(d.action)} /{" "}
                  {value(d.phase)} · {value(d.reason)}
                </p>
              ))}
            </details>
          ))
        ) : (
          <p className="muted">当前返回数据未发现跨经理分歧。</p>
        )}
        </div>
      </details>
      </section>
      <section>
        <div className="toolbar">
          <button
            aria-pressed={tab === "decisions"}
            onClick={() => setTab("decisions")}
          >
            决策记录
          </button>
          <button
            aria-pressed={tab === "watchlist"}
            onClick={() => setTab("watchlist")}
          >
            持久观察名单
          </button>
        </div>
        {tab === "watchlist" ? (
          <Watchlist
            data={data}
            manager={filters.manager}
            symbol={filters.symbol}
          />
        ) : (
          <>
            <h3>决策记录</h3>
            <label>
              <input
                type="checkbox"
                checked={showRejected}
                onChange={(e) => setShowRejected(e.target.checked)}
              />
              显示未入选审计记录（
              {
                decisions.filter(
                  (d) => d.raw_action === "reject" || d.action === "未入选",
                ).length
              }
              ）
            </label>
            {!decisions.some(d=>showRejected || !!filters.layer || !(d.raw_action==='reject'||d.action==='未入选')) ? (
              <p className="empty">
                {decisions.length ? '本次没有符合当前条件的候选；可勾选未入选审计记录查看逐股原因。' : data?.empty_reason ||
                  "当前筛选下暂无决策记录；可在研究页运行经理扫描。"}
              </p>
            ) : (
              <div className="table-wrap cn-manager-decisions-scroll" tabIndex={0} role="region" aria-label="研究决策记录，可独立滚动">
                <table>
                  <thead>
                    <tr>
                      {[
                        "股票",
                        "经理",
                        "阶段 / 动作",
                        "依据",
                        "完整判断",
                      ].map((t) => (
                        <th key={t}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {decisions
                      .filter(
                        (d) =>
                          showRejected || !!filters.layer ||
                          !(d.raw_action === "reject" || d.action === "未入选"),
                      )
                      .map((d) => (
                        <tr key={d.id}>
                          <td data-label="股票">
                            {d.name || "名称未提供"}
                            <br />
                            {d.symbol}<br /><small>证据时间：{value(d.evidence_time)}</small>
                          </td>
                          <td data-label="经理">{managerName(d.manager_id)}</td>
                          <td data-label="阶段 / 动作 / 状态">
                            {value(d.phase)} / {label(d.action)}<br />状态：{label(d.status)}
                          </td>
                          <td data-label="核心依据">{value(d.reason)}</td>
                          <td data-label="完整判断"><button onClick={() => setSelectedDecision(d)}>查看完整判断</button></td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      {selectedDecision && <ReadableDialog title={`${selectedDecision.name || selectedDecision.symbol} · 完整判断`} onClose={() => setSelectedDecision(null)}><DecisionDetail decision={selectedDecision} data={data} onWatch={onWatch} token={researchToken} /></ReadableDialog>}
      {selectedOperation && <ReadableDialog title={`${selectedOperation.name || selectedOperation.symbol} · 原因与成交明细`} onClose={() => setSelectedOperation(null)}>
        <p>股票：{selectedOperation.name} {selectedOperation.symbol} · 经理：{selectedOperation.manager_name || (selectedOperation.legacy_aggregate ? "历史汇总（未拆分经理）" : managerName(selectedOperation.manager_id))}</p>
        <p>决策 / 提交 / 成交时间：</p>                    <div>
                      {value(selectedOperation.decision_time)}
                      <br />
                      {beijingTime(
                        selectedOperation.submitted_at,
                        selectedOperation.submitted_timezone === "UTC" ||
                          !!selectedOperation.time_note?.includes("UTC"),
                      )}
                      <br />
                      {selectedOperation.legacy_aggregate ? '成交记账：' : ''}{beijingTime(selectedOperation.filled_at,selectedOperation.legacy_aggregate===true)}
                      <small>{selectedOperation.time_note}</small>
                    </div>

        <p>方向：{label(selectedOperation.side)} · 数量：{value(selectedOperation.quantity)} · 价格：{value(selectedOperation.price)} · 费用：{value(selectedOperation.fee)}</p>
        <p>状态：{value(selectedOperation.status)} · 版本：{value(selectedOperation.version)} · 操作编号：{selectedOperation.id}</p>
        <PaperOrderExplanation order={{status:selectedOperation.status,rejection_reason:selectedOperation.reason,reason:selectedOperation.reason}} />
      </ReadableDialog>}
    </>
  );
}

export function DecisionDetail({decision, data, onWatch, token}: {token?:string;decision: Decision; data?: WorkbenchData; onWatch?: (d: Decision) => void}) { return (<div className="detail"><p>核心依据：{value(decision.reason)}</p><p>触发条件：{value(decision.trigger)}</p><p>失效条件：{value(decision.invalidation)}</p><p>动作：{label(decision.action)} · 状态：{label(decision.status)}</p><div className="detail-grid">
                                <PriceChart decision={{...decision,bars:decision.bars || data?.price_series?.[decision.symbol]}} />
                                <div><ol className="research-checks" aria-label="选股条件核对">
                                  {decision.checks?.map((c,index)=><li key={index} data-state={c.state}><strong>{index+1}. {c.label}</strong><span>{c.state==='passed'?'通过':c.state==='failed'?'未通过':'待核验'} · {c.value}</span><small>{c.rule}</small></li>)}
                                </ol>
                                <small>版本：{decision.strategy_version || '未记录'} · 决策编号：{decision.id}</small>
                                <p>
                                  阶段：{value(decision.phase)} · 证据时间：
                                  {value(decision.evidence_time)}
                                </p>
                                <p>
                                  证据引用：
                                  <Evidence refs={decision.evidence_refs} />
                                </p>
                                <p>
                                  板块同业：
                                  {decision.sector_peers?.join("、") || "未提供"}
                                </p>
                                <p>
                                  资料缺口：
                                  {decision.gaps?.join("；") || "未提供缺口说明"}
                                </p>
                                {onWatch && (
                                  <button onClick={() => onWatch(decision)}>
                                    加入该经理观察名单
                                  </button>
                                )}
                              </div></div><SharedResearchDetails token={token} symbol={decision.symbol} strategy={decision.manager_id} decisionId={decision.id} contextId={decision.shared_research_ref?.context_id}/></div>); }

export function FourManagerWorkbench({
  token,
  mode = "paper",
  stockLabel,
}: {
  token: string;
  mode?: "paper" | "research";
  stockLabel?: string;
}) {
  const [data, setData] = useState<WorkbenchData>();
  const [filters, setFilters] = useState<Filters>({
    date: "",
    manager: "",
    symbol: "",
    action: "",
    status: "",
  });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  const [topN,setTopN]=useState(10);
  const [scope, setScope] = useState<"shared" | "watchlist">("shared");
  const [runManager, setRunManager] = useState("all");
  const [runs, setRuns] = useState<Run[]>([]);
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState("");
  const [reports, setReports] = useState<Report[] | null>(null);
  const [reportsLoading, setReportsLoading] = useState(false);
  const [exitProtectionOpen,setExitProtectionOpen]=useState(false);
  async function api<T>(
    path: string,
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    const res = await fetch(`/api/cn-managers/${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
    if (!res.ok) {const detail=await res.json().catch(()=>null);const explanation=detail && typeof detail==='object' ? detail.message || detail.error || detail.detail : undefined;throw new Error(typeof explanation==='string'?explanation:`请求失败（${res.status}）`);}
    return res.json();
  }
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v) params.set(k, v);
    });
    api<WorkbenchData>(`workbench?${params}`, undefined, controller.signal)
      .then(setData)
      .catch((e) => {
        if (e.name !== "AbortError") {
          setData(undefined);
          setError(e.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [token, filters, revision]);
  useEffect(() => {
    if (!runs.some((r) => ["queued", "running", "pending"].includes(r.status)))
      return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const next = await Promise.all(
          runs.map((r) =>
            ["queued", "running", "pending"].includes(r.status)
              ? api<Run>(`runs?id=${encodeURIComponent(r.id)}`)
              : Promise.resolve(r),
          ),
        );
        if (!cancelled) {
          setRuns(next);
          for(const result of next)syncEffectiveDate(result);
          setRevision((v) => v + 1);
        }
      } catch (e) {
        if (!cancelled) {
          setError((e as Error).message);
          setRuns((rs) =>
            rs.map((r) => ({
              ...r,
              status: "poll_error",
              message: "进度读取失败，请刷新后重试",
            })),
          );
        }
      }
    }, 2000);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [runs, token]);
  function syncEffectiveDate(r:Run){const day=r.effective_day || r.as_of || r.cutoff?.slice(0,10);if(day && /^\d{4}-\d{2}-\d{2}$/.test(day))setFilters(f=>f.date===day?f:{...f,date:day});if(r.message)setNotice(r.message);}
  async function run(selected = runManager) {
    setStarting(true);
    setError("");
    setRuns([]);
    try {
      const result=await api<Run>("runs", {manager_id:selected,scope,as_of:filters.date || undefined,top_n:topN});
      setRuns([result]);
      syncEffectiveDate(result);
      setRevision((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }
  async function watch(d: Decision) {
    try {
      await api("watchlist", {
        manager_id: d.manager_id,
        symbol: d.symbol,
        decision_id: d.id,
      });
      setNotice(
        `${d.name || d.symbol} 已加入${managerName(d.manager_id)}观察名单`,
      );
      setRevision((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function loadReports() {
    setReportsLoading(true);
    setReports([]);
    try {
      const result = await api<{ reports: Report[] }>("reports");
      setReports(result.reports || []);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setReportsLoading(false);
    }
  }
  return (
    <div className="cn-four">
      <style>{css}</style>
      <header>
        <div>
          <h2>
            A 股 · 四经理{mode === "research" ? "研究中心" : "交易工作台"}
          </h2>
          <p className="muted">
            四位经理共享行情，分别保留决策依据与观察名单。
          </p>
        </div>
        <div className="toolbar">
          <button onClick={() => setRevision((v) => v + 1)} disabled={loading}>
            {loading ? "读取中…" : "刷新数据"}
          </button>
          <button onClick={loadReports}>研究报告</button>
          {mode !== "research" && <button onClick={()=>setExitProtectionOpen(true)}>持仓退出保护</button>}
        </div>
      </header>
      {exitProtectionOpen && <ExitProtectionPanel token={token} onClose={()=>setExitProtectionOpen(false)}/>}
      <p className="notice">
        研究扫描和加入观察名单不会直接下单。独立执行、资金归属和经营证据状态以本页实际运行状态为准；证据不足保持观察。
      </p>
      {mode === "research" && (
        <section>
          <div className="run">
            <label>
              运行经理
              <select
                value={runManager}
                onChange={(e) => setRunManager(e.target.value)}
              >
                <option value="all">全部四位经理</option>
                {MANAGERS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              选股范围
              <select
                value={scope}
                onChange={(e) => setScope(e.target.value as typeof scope)}
              >
                <option value="shared">共享股票池（默认发现）</option>
                <option value="watchlist">经理观察名单</option>
              </select>
            </label>
            <label>Top N<input type="number" min={1} max={30} value={topN} onChange={e=>setTopN(Math.max(1,Math.min(30,Number(e.target.value)||1)))}/></label>
            <button
              className="primary"
              disabled={
                starting ||
                runs.some((r) =>
                  ["queued", "running", "pending"].includes(r.status),
                )
              }
              onClick={() => run()}
            >
              运行选股
            </button>
            <button
              disabled={
                starting ||
                runs.some((r) =>
                  ["queued", "running", "pending"].includes(r.status),
                )
              }
              onClick={() => run("trend_repair")}
            >
              运行趋势修复
            </button>
          </div>
          {runs.map((r) => (
            <p key={r.id} role="status">
              任务 {r.id}：{label(r.status)}{" "}
              {typeof r.progress === "number" ? `${r.progress}%` : ""}{" "}
              {r.cached ? "· 命中缓存" : ""}{" "}
              {r.processed !== undefined
                ? `已分析 ${r.processed} / ${value(r.max_symbols)}；可用股票池 ${value(r.eligible_count)}`
                : ""}{" "}
              {r.message} {r.error}
            </p>
          ))}
        </section>
      )}
      {error && (
        <p role="alert" className="error">
          {error}{" "}
          <button onClick={() => setRevision((v) => v + 1)}>重试读取</button>
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      <WorkbenchView
        researchToken={token}
        data={data}
        filters={filters}
        onFilter={(k, v) => setFilters((f) => ({ ...f, [k]: v }))}
        onWatch={watch}
        stockLabel={stockLabel}
      />
      {reports !== null && (
        <ReadableDialog title="研究报告" onClose={() => setReports(null)}>
            {reportsLoading ? (
              <p>读取报告中…</p>
            ) : reports.length ? (
              reports.map((r) => (
                <article key={r.id}>
                  <h3>{r.title}</h3>
                  <small>
                    {managerName(r.manager_id)} · {value(r.as_of)}
                  </small>
                  <p>{r.summary}</p>
                  <pre>{r.content}</pre>
                </article>
              ))
            ) : (
              <p>暂无可用报告。</p>
            )}
        </ReadableDialog>
      )}
    </div>
  );
}

function Evidence({ refs }: { refs?: Decision["evidence_refs"] }) {
  return (
    <>
      {refs?.length
        ? refs.map((r, i) =>
            typeof r === "string" ? (
              <span key={i}>{r}；</span>
            ) : (
              <span key={i}>
                {r.url?.startsWith("https://") ? (
                  <a href={r.url} target="_blank" rel="noopener noreferrer">
                    {r.title || "证据来源"}
                  </a>
                ) : (
                  r.title || "来源未提供"
                )}{" "}
                · {value(r.available_at)} · {value(r.status)}；
              </span>
            ),
          )
        : "未提供"}
    </>
  );
}
export function beijingTime(input?: string, explicitUTC = false) {
  if (!input) return "—";
  const zoned = /([zZ]|[+-]\d\d:\d\d)$/.test(input);
  if (!zoned && !explicitUTC) return input;
  const parsed = new Date(zoned ? input : input.replace(" ", "T") + "Z");
  if (!Number.isFinite(parsed.getTime())) return input;
  return (
    new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    }).format(parsed) + " 北京时间"
  );
}
export function operationCSV(rows: NonNullable<WorkbenchData["operations"]>) {
  const cell = (v: unknown) => {
    const t = v == null ? "" : String(v);
    return (
      '"' + (/^[\s]*[=+@-]/.test(t) ? "'" + t : t).replace(/"/g, '""') + '"'
    );
  };
  return (
    "\ufeff" +
    [
      [
        "股票代码",
        "名称",
        "经理",
        "决策时间",
        "提交时间（北京时间或原始未标时区）",
        "成交时间（旧聚合为北京时间记账时间）",
        "方向",
        "数量",
        "价格",
        "费用",
        "状态",
        "版本",
        "中文原因",
        "时间说明",
        "后续处理",
        "原始原因记录",
      ],
      ...rows.map((o) => [
        o.symbol,
        o.name,
        o.manager_name || managerName(o.manager_id),
        o.decision_time,
        beijingTime(
          o.submitted_at,
          o.submitted_timezone === "UTC" || !!o.time_note?.includes("UTC"),
        ),
        beijingTime(o.filled_at,o.legacy_aggregate===true),
        o.side,
        o.quantity,
        o.price,
        o.fee,
        o.status,
        o.version,
        describePaperOrder({status:o.status,rejection_reason:o.reason}).reason,
        o.time_note,
        describePaperOrder({status:o.status,rejection_reason:o.reason}).nextStep,
        o.reason,
      ]),
    ]
      .map((r) => r.map(cell).join(","))
      .join("\r\n")
  );
}
function downloadOperations(rows: NonNullable<WorkbenchData["operations"]>) {
  const url = URL.createObjectURL(
    new Blob([operationCSV(rows)], { type: "text/csv;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "A股实际操作.csv";
  a.click();
  URL.revokeObjectURL(url);
}
export function Watchlist({
  data,
  manager,
  symbol,
}: {
  data?: WorkbenchData;
  manager: string;
  symbol: string;
}) {
  const rows = (data?.watchlist || []).filter(
    (w) =>
      (!manager || w.manager_id === manager) &&
      (!symbol || `${w.name || ""} ${w.symbol}`.toLowerCase().includes(symbol.toLowerCase())),
  );
  return (
    <div>
      <h3>持久观察名单 · {rows.length} 条</h3>
      {rows.length ? (
        rows.map((w, i) => (
          <article key={`${w.manager_id}-${w.symbol}-${i}`}>
            <h3>
              {w.name || "名称未提供"} {w.symbol} · {managerName(w.manager_id)}
            </h3>
            <p>加入观察名单：{beijingTime(w.created_at)}</p>
            <details>
              <summary>历次观察记录（不是成交记录）</summary>
              {w.notes?.length ? (
                w.notes.map((n, j) => (
                  <p key={j}>
                    {beijingTime(n.created_at)} · {n.note === "Automatic research observation" ? "自动研究：继续观察该股。这是研究记录，不是买卖成交。" : n.note || "未填写观察说明"}
                  </p>
                ))
              ) : (
                <p>尚无后续观察记录。</p>
              )}
            </details>
          </article>
        ))
      ) : (
        <p className="empty">该经理当前没有已保存的观察记录。</p>
      )}
    </div>
  );
}
function RuntimeSummary({ data }: { data?: WorkbenchData }) {
  const r = data?.latest_run;
  const recommendations=r?.summary?.top_candidates;
  const recommendationCount=Array.isArray(recommendations)?recommendations.length:recommendations?Object.values(recommendations).reduce((sum,items)=>sum+items.length,0):undefined;
  const reasons: Record<string, number> = {};
  for (const e of r?.excluded || []) {
    const key = e.reason || "未提供排除原因";
    reasons[key] = (reasons[key] || 0) + 1;
  }
  return (
    <section>
      {data?.evidence_pipeline_status && <p className="notice">共享证据：{data.evidence_pipeline_status}</p>}
      {data?.account && (
        <p className="notice">
          {data.account.capital_policy?.version==='cn-shared-cash-v2' ? "四策略公共资金总账户" : data.account.independent_allocation ? "四经理及遗留总账户" : "旧聚合账户"} · 权益 {money(data.account.equity)} · 现金{" "}
          {money(data.account.cash)} · {data.account.valuation}
          {data.account.capital_policy?.version==='cn-shared-cash-v2'&&<> · 公共可用现金 {money(data.account.capital_policy.common_free)}（已扣全账户买单与费用预留，四策略共享一次） · 无杠杆可部署上限 {money(data.account.capital_policy.gross_cap??data.account.equity)} · 按整票与行业风险审批</>}
        </p>
      )}
      {data?.coverage && (
        <p>
          实际覆盖：已分析 {value(data.coverage.evaluated)} / 本批上限{" "}
          {value(data.coverage.limit)} · 可用 {value(data.coverage.eligible)} ·{" "}
          {data.coverage.mode}
        </p>
      )}
      {r && (
        <>
          <p>
            最新任务：{label(r.status)} · 已分析 {value(r.processed)} /{" "}
            {value(r.max_symbols)} · 可用股票池 {value(r.eligible_count)} · 本次
            报告推荐 {value(recommendationCount)}（各经理合计，决策记录保留全部已分析结果）
          </p>
          {Object.entries(reasons).map(([reason, count]) => (
            <p key={reason}>
              排除：{reason} · {count} 只
            </p>
          ))}
          {!!r.errors?.length && (
            <details>
              <summary>数据错误 · {r.errors.length} 条</summary>
              {r.errors.map((e, i) => (
                <p key={i}>
                  {e.symbol} · {e.error || "数据处理失败"}
                </p>
              ))}
            </details>
          )}
        </>
      )}
    </section>
  );
}

export function matchesLayer(d:Decision,layer?:string){const entry=d.raw_action==='entry'||d.raw_action==='candidate'||d.action==='拟买入';const shape=(d.shape_matched===true&&d.raw_action!=='reject')||entry;return !layer || (layer==='shape'?shape:layer==='evidence'?shape&&!entry:layer==='entry'?entry:true);}
