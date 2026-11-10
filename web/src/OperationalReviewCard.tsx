export type OperationalReviewData={status?:string;priority_description?:string;priority_version?:string;health?:{status?:string;checked_at?:string;ledger_reconciled?:boolean;alerts?:{code:string;level:string;message:string}[]};funnel?:{checked_at?:string;scope?:string;managers?:Record<string,{counts:Record<string,number>;reasons:{code:string;message:string;count:number}[]}>;sample?:{manager:string;symbol:string;stage:string;code:string;message:string;note:string}[]}|null;overlap?:{symbol:string;managers:string[];market_value:number}[];evidence?:{checked_at?:string;verified_documents?:number;facts?:number;positive?:number;negative?:number;note?:string};minute?:{checked_at?:string;status?:string;research_only?:boolean;candidates?:number;data_gaps?:number;items?:{symbol:string;status:string;reasons:string[];signal_time?:string;expires_at?:string}[]}};
const names:Record<string,string>={trend_momentum:'趋势动量',breakout:'突破策略',volume_trend:'放量趋势',trend_repair:'趋势修复',legacy:'遗留仓'};
const status:Record<string,string>={outside_session:'非观察时段',completed:'已完成观察',data_unavailable:'分钟数据尚不可用',calendar_unverified:'交易日历待核验',non_trading_day:'非交易日',not_started:'等待首次观察',no_symbols:'暂无可观察标的',candidate:'条件齐全，仅观察',watch:'继续观察',data_gap:'数据不足'};
export function OperationalReviewCard({data}:{data?:OperationalReviewData}){
 if(!data)return null;
 if(data.status==='unavailable')return <section className="cn-operational-review">运行检查暂不可用；原有订单和账本仍可查看。</section>;
 const alerts=data.health?.alerts||[];
 return <section className="cn-operational-review" aria-label="运行检查">
  <div className="cn-review-head"><strong>运行检查</strong><span>{data.health?.ledger_reconciled===true?'账本核对通过':'等待账本核验'} · {alerts.length?`${alerts.length}项提醒`:'暂无已报告异常'}</span><small>{data.health?.checked_at||'等待服务器检查'}</small></div>
  <details><summary>查看决策漏斗、提醒和数据覆盖</summary><div className="cn-review-body">
   {!!alerts.length&&<div className="cn-review-alerts">{alerts.map(a=><p key={a.code}><strong>{a.level==='error'?'需要处理':'提醒'}：</strong>{a.message}</p>)}</div>}
   <h4>最近一轮为什么选、为什么没成交</h4>
   {!data.funnel?<p>等待新的盘中调度记录；不会把历史研究当作今天的执行漏斗。</p>:<><p>{data.funnel.checked_at} · {data.funnel.scope}</p><div className="cn-review-table" tabIndex={0} role="region" aria-label="最近一轮经理决策漏斗，可滚动"><table><thead><tr>{['经理','已评估','数据齐全','信号命中','行情通过','获得额度','本轮新单','本轮成交'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{Object.entries(data.funnel.managers||{}).map(([id,m])=><tr key={id}><td>{names[id]||id}</td>{['evaluated','data','signal','market','funding','order','fill'].map(s=><td key={s}>{m.counts[s]??0}</td>)}</tr>)}</tbody></table></div>
   <details><summary>未通过与继续观察的具体原因</summary><div className="cn-review-reasons">{Object.entries(data.funnel.managers||{}).map(([id,m])=><div key={id}><strong>{names[id]||id}</strong>{m.reasons.length?m.reasons.map(r=><p key={r.code}>{r.message} · {r.count}只</p>):<p>本轮没有已记录的拦截原因。</p>}</div>)}</div></details></>}
   <h4>候选优先级与重复敞口</h4><p>{data.priority_description}</p>
   {data.overlap?.length?<ul>{data.overlap.map(r=><li key={r.symbol}>{r.symbol} · {r.managers.map(m=>names[m]||m).join('、')} · 合计标记市值 {r.market_value.toLocaleString('zh-CN',{maximumFractionDigits:2})} 元</li>)}</ul>:<p>当前未发现跨经理同股持仓（含遗留仓）；这不代表不存在行业或风格相关风险。</p>}
   <h4>经营证据覆盖</h4><p>来源/身份/正文核验 {data.evidence?.verified_documents??0} 份 · 合格经营事实 {data.evidence?.facts??0} 条（正面 {data.evidence?.positive??0} / 不利 {data.evidence?.negative??0}）。{data.evidence?.note}</p>
   <h4>独立分钟观察 · 不下单</h4><p>{status[data.minute?.status||'not_started']||'状态待核验'} · 条件齐全 {data.minute?.candidates??0} 只 · 数据不足 {data.minute?.data_gaps??0} 只。使用完整同周期分钟柱，不改变日线经理的信号、资金或订单。</p>
   {!!data.minute?.items?.length&&<details><summary>查看分钟观察标的与缺口</summary><div className="cn-review-reasons">{data.minute.items.map(r=><p key={r.symbol}>{r.symbol} · {status[r.status]||'状态待核验'} · {r.reasons.join('；')}</p>)}</div></details>}
  </div></details>
 </section>;
}
