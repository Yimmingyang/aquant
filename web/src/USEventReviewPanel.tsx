type Row = Record<string, unknown>;
const obj = (v: unknown): Row => v !== null && typeof v === 'object' && !Array.isArray(v) ? v as Row : {};
const list = (v: unknown): unknown[] => Array.isArray(v) ? v : [];
const str = (v: unknown, fallback = '未提供') => typeof v === 'string' && v ? v : fallback;
const count = (v: unknown) => typeof v === 'number' && Number.isFinite(v) ? String(v) : '—';
const time = (v: unknown) => {
 if (typeof v !== 'string' || !/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(v)) return '时间待核验';
 const date = new Date(v);
 return Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(date) : '时间待核验';
};
const safeUrl = (v: unknown) => { try { const url = new URL(str(v, '')); return url.protocol === 'https:' && !url.username && !url.password ? url.href : undefined; } catch { return undefined; } };
const sourceNames: Row = {earnings:'财报日历',macro:'宏观日历',bls:'BLS',fed:'美联储',sec_mapping:'SEC代码映射',sec:'SEC公告'};
const statuses: Row = {verified:'已核验',fetched:'已获取',cached:'缓存',partial:'部分可用',retained:'保留旧数据',unavailable:'不可用'};
const reviews: Row = {scheduled:'已排期，仍需核验',no_rule_hit:'未命中现有规则，仍需核验',confirmed_risk:'已确认风险',needs_review:'待人工核验'};
export function USEventReviewPanel({data}: {data?: unknown}) {
 const review = obj(data), sources = obj(review.sources), events = list(review.upcoming);
 return <details style={{marginTop:14}}><summary>事件核验与政策保护窗口 · {count(review.event_count)} 项</summary>
 <div className="us-scroll" style={{maxHeight:300,overflowY:'auto'}}>
 <p className="us-alert">事件覆盖不完整，当前单计划风险最多25美元；日历结果不能视为风险已全部排除。</p>
 <p className="us-muted">核验快照：{time(review.asof)}（北京时间） · {review.review_fresh === true ? '快照新鲜' : '快照时效待核验'} · 已检查 {count(review.symbols_checked)} 只。预计发布时间与策略政策保护窗口分别列示，保护窗口不代表公告时刻。</p>
 <table><thead><tr><th>来源 / 健康状态</th><th>获取时间（北京时间） / 范围</th></tr></thead><tbody>{Object.entries(sourceNames).map(([key,name]) => {const source = obj(sources[key]); return <tr key={key}><td>{String(name)} · {String(statuses[str(source.status)] || '状态待核验')}</td><td>{time(source.fetched_at)} · 检查 {count(source.symbols_checked)} 只 / 正文 {count(source.bodies_reviewed)} 份{typeof source.failures === 'number' || list(source.failures).length > 0 ? ` · ${typeof source.failures === 'number' ? count(source.failures) : list(source.failures).length} 项获取失败` : ''}</td></tr>;})}</tbody></table>
 {events.length === 0 && <p className="us-muted">暂无可展示事件；缺少记录不代表没有风险。</p>}
 {events.map((raw,index) => {const event = obj(raw), url = safeUrl(event.url), precision = str(event.timing_precision); return <article key={index} style={{borderTop:'1px solid currentColor',paddingTop:8,marginTop:8}}>
 <strong>{str(event.title,'事件标题待核验')}</strong> · {list(event.symbols).filter(v => typeof v === 'string').join(' / ') || '宏观 / 未指定代码'}
 <p className="us-muted">{str(event.source,'来源待核验')} · {String(reviews[str(event.review_status)] || '待人工核验')}{url && <> · <a href={url} target="_blank" rel="noopener noreferrer">查看原始来源</a></>}</p>
 <p>预计发布时间：{precision === 'expected_timestamp' ? `${time(event.starts_at)}（北京时间，预计）` : precision === 'date_only' ? `${str(event.source_date, str(event.starts_at,'').slice(0,10)) || '日期待核验'}（来源日期；仅日期，时刻未确认）` : precision === 'session_type' ? `${str(event.source_date, str(event.starts_at,'').slice(0,10)) || '日期待核验'}（来源日期；盘前/盘后时段，精确时刻未确认）` : '发布时间及精度待核验'}</p>
 <p>政策保护窗口：{time(event.block_start)} 至 {time(event.block_until)}（北京时间）</p>
 </article>;})}
 {list(review.limitations).filter(v => typeof v === 'string').map((limitation,index) => <p className="us-muted" key={index}>{String(limitation)}</p>)}
 </div></details>;
}
