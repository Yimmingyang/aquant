"""Resumable independent repair scan. Writes a research DB, never trade ledgers."""
import json,os,sqlite3,time,hashlib
from pathlib import Path
from datetime import datetime,timedelta,timezone
from contextlib import contextmanager,closing
from collections import Counter
from aquant.cn_repair_discovery_data import query,fetch_pages,eligible_metadata,adjusted_history,day_text,calendar
CN=timezone(timedelta(hours=8));VERSION='independent-repair-market-v1'

def data_dir():return Path(os.getenv('AQUANT_DB_PATH','data/aquant.db')).parent
def active():return os.getenv('AQUANT_REPAIR_DISCOVERY_ENABLED','').lower() in ('true','1','yes')

def managers_for_frame(frame):
 managers=['trend_momentum','breakout','volume_trend','trend_repair']
 if not active():return managers
 return [m for m in managers if (m=='trend_repair' and frame.attrs.get('repair_discovery_allowed')) or (m!='trend_repair' and not frame.attrs.get('repair_discovery_only'))]

def latest_candidates(previous=None):
 if not active():return []
 p=snapshot();return execution_candidates(p,previous or p.get('as_of'))

def production_industry(symbol,day,fallback):
 path=Path(os.getenv('AQUANT_DB_PATH','data/aquant.db'))
 if path.exists():
  try:
   with closing(sqlite3.connect('file:'+str(path.resolve())+'?mode=ro',uri=True,timeout=2)) as db:
    row=db.execute("SELECT industry FROM paper_universe_rows WHERE symbol=? AND trade_date<=? AND coalesce(industry,'')!='' ORDER BY trade_date DESC LIMIT 1",(symbol,day)).fetchone()
   if row:return row[0]
  except sqlite3.Error:pass
 return fallback

class DiscoveryStore:
 def __init__(self,path=None):
  self.path=Path(path or data_dir()/'cn-repair-discovery.sqlite3');self.path.parent.mkdir(parents=True,exist_ok=True)
  with self.connect() as db:
   db.executescript('''PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS raw_days(kind TEXT,day TEXT,PRIMARY KEY(kind,day));
    CREATE TABLE IF NOT EXISTS daily(symbol TEXT,day TEXT,open REAL,high REAL,low REAL,close REAL,vol REAL,PRIMARY KEY(symbol,day));
    CREATE TABLE IF NOT EXISTS factors(symbol TEXT,day TEXT,factor REAL,PRIMARY KEY(symbol,day));
    CREATE TABLE IF NOT EXISTS repair_results(day TEXT,symbol TEXT,payload TEXT,PRIMARY KEY(day,symbol));
    CREATE TABLE IF NOT EXISTS repair_state(day TEXT PRIMARY KEY,payload TEXT);
    CREATE TABLE IF NOT EXISTS repair_meta(day TEXT PRIMARY KEY,payload TEXT);''')
   db.execute('CREATE TABLE IF NOT EXISTS repair_suspensions(day TEXT PRIMARY KEY,payload TEXT NOT NULL,checked_at TEXT NOT NULL)')
   from aquant.cn_repair_events import initialize
   initialize(db)
 @contextmanager
 def connect(self):
  db=sqlite3.connect(self.path,timeout=5);db.row_factory=sqlite3.Row
  try:yield db;db.commit()
  finally:db.close()
 def cached_day(self,kind,day):
  with self.connect() as db:return bool(db.execute('SELECT 1 FROM raw_days WHERE kind=? AND day=?',(kind,day)).fetchone())
 def ingest(self,kind,day,rows):
  if len(rows)<1000:raise ValueError('daily_cross_section_incomplete')
  with self.connect() as db:
   if kind=='daily':
    values=[(r['ts_code'],day,*[r.get(k) for k in ['open','high','low','close','vol']]) for r in rows if day_text(r['trade_date'])==day]
    if len(values)<1000:raise ValueError('daily_date_mismatch')
    db.executemany('INSERT OR REPLACE INTO daily VALUES(?,?,?,?,?,?,?)',values)
   else:
    values=[(r['ts_code'],day,r.get('adj_factor')) for r in rows if day_text(r['trade_date'])==day]
    if len(values)<1000:raise ValueError('factor_date_mismatch')
    db.executemany('INSERT OR REPLACE INTO factors VALUES(?,?,?)',values)
   db.execute('INSERT OR REPLACE INTO raw_days VALUES(?,?)',(kind,day))
 def metadata(self,day,api=query):
  with self.connect() as db:r=db.execute('SELECT payload FROM repair_meta WHERE day=?',(day,)).fetchone()
  if r:return json.loads(r[0])
  rows=eligible_metadata(fetch_pages(api,'stock_basic',dict(list_status='L'),'ts_code,name,industry,list_date'))
  if len(rows)<1000:raise ValueError('stock_universe_incomplete')
  with self.connect() as db:db.execute('INSERT OR REPLACE INTO repair_meta VALUES(?,?)',(day,json.dumps(rows,ensure_ascii=False)))
  return rows
 def history(self,symbol,day):
  with self.connect() as db:
   rows=[dict(r) for r in db.execute('SELECT d.day trade_date,d.open,d.high,d.low,d.close,d.vol,f.factor adj_factor FROM daily d LEFT JOIN factors f ON f.symbol=d.symbol AND f.day=d.day WHERE d.symbol=? AND d.day<=? ORDER BY d.day DESC LIMIT 90',(symbol,day))]
  return adjusted_history(rows,day)
 def suspensions(self,day,api=query):
  with self.connect() as db:cached=db.execute('SELECT 1 FROM repair_suspensions WHERE day=?',(day,)).fetchone()
  if cached:return
  rows=fetch_pages(api,'suspend_d',dict(trade_date=day.replace('-','')),'ts_code,trade_date,suspend_timing,suspend_type')
  if any(day_text(r.get('trade_date'))!=day for r in rows):raise ValueError('suspension_date_mismatch')
  with self.connect() as db:db.execute('INSERT OR REPLACE INTO repair_suspensions VALUES(?,?,?)',(day,json.dumps(rows),datetime.now(CN).isoformat()))
 def backfill(self,symbol,day,start,api=query):
  params=dict(ts_code=symbol,start_date=start.replace('-',''),end_date=day.replace('-',''))
  daily=fetch_pages(api,'daily',params,'ts_code,trade_date,open,high,low,close,vol');factors=fetch_pages(api,'adj_factor',params,'ts_code,trade_date,adj_factor')
  if any(r.get('ts_code')!=symbol or not start<=day_text(r['trade_date'])<=day for r in daily+factors):raise ValueError('backfill_identity_mismatch')
  with self.connect() as db:
   db.executemany('INSERT OR REPLACE INTO daily VALUES(?,?,?,?,?,?,?)',[(symbol,day_text(r['trade_date']),*[r.get(k) for k in ['open','high','low','close','vol']]) for r in daily])
   db.executemany('INSERT OR REPLACE INTO factors VALUES(?,?,?)',[(symbol,day_text(r['trade_date']),r.get('adj_factor')) for r in factors])
 def done(self,day):
  with self.connect() as db:return {r[0] for r in db.execute('SELECT symbol FROM repair_results WHERE day=?',(day,))}
 def save_result(self,day,symbol,payload):
  with self.connect() as db:
   db.execute('INSERT OR REPLACE INTO repair_results VALUES(?,?,?)',(day,symbol,json.dumps(payload,ensure_ascii=False,allow_nan=False)))
   from aquant.cn_repair_events import freeze_result
   freeze_result(db,day,symbol,payload,datetime.now(CN).isoformat())
 def results(self,day):
  with self.connect() as db:return [json.loads(r[0]) for r in db.execute('SELECT payload FROM repair_results WHERE day=? ORDER BY symbol',(day,))]
 def save_state(self,day,payload):
  with self.connect() as db:db.execute('INSERT OR REPLACE INTO repair_state VALUES(?,?)',(day,json.dumps(payload,ensure_ascii=False,allow_nan=False)))

def review_shape(frame,benchmark,decision,symbol):
 from aquant.cn_repair_strategy import evaluate_repair
 return evaluate_repair(frame,benchmark,[],decision,symbol)

def execution_candidates(payload,previous):
 if not payload or payload.get('as_of')!=str(previous):return []
 return [r for r in payload.get('results',[]) if r.get('technical_match')]

def snapshot(day=None,full=False):
 path=data_dir()/'cn-repair-discovery.sqlite3'
 if not path.exists():return dict(id='repair-market',strategy='趋势分歧修复',strategy_id='trend_repair',status='warming',as_of=None,source='独立沪深A股扫描',coverage={},results=[],candidates=[],watch_candidates=[])
 with closing(sqlite3.connect('file:'+str(path.resolve())+'?mode=ro',uri=True,timeout=2)) as db:
  row=db.execute('SELECT payload FROM repair_state'+(' WHERE day=?' if day else ' ORDER BY day DESC LIMIT 1'),(day,) if day else ()).fetchone()
 if not row:return dict(id='repair-market',strategy='趋势分歧修复',strategy_id='trend_repair',status='warming',as_of=day,coverage={},results=[])
 state=json.loads(row[0]);store=DiscoveryStore(path);rows=store.results(state['as_of'])
 from aquant.cn_repair_availability import annotate
 with store.connect() as db:rows=annotate(rows,db,state['as_of'])
 for r in rows:
  if not r.get('technical_match') and r.get('status')=='watch':r.update(raw_action=r.get('action'),action='reject',status='reject')
  if r.get('status')=='missing_data':r['action']='unavailable'
 state['group_counts']=dict(Counter(r.get('status','missing_data') for r in rows))
 coverage=state.setdefault('coverage',{});missing=state['group_counts'].get('missing_data',0)
 coverage.update(attempted=len(rows),evaluated=len(rows)-missing-state['group_counts'].get('not_applicable',0),failed=missing,not_applicable=state['group_counts'].get('not_applicable',0))
 if coverage.get('universe') and len(rows)>=coverage['universe']:state['status']='completed'
 elif rows:state['status']='running'
 state['candidates']=[r for r in rows if r.get('qualified')];state['watch_candidates']=[r for r in rows if r.get('technical_match') and r.get('status')=='technical_shape_watch']
 state['qualified']=len(state['candidates'])
 state['results']=rows if full else [r for r in rows if r.get('technical_match')]+[r for r in rows if not r.get('technical_match') and r.get('status')=='missing_data'][:100]+[r for r in rows if r.get('status')=='not_applicable']+[r for r in rows if not r.get('technical_match') and r.get('status') not in ('missing_data','not_applicable')][:100]
 state['technical_matches']=sum(bool(r.get('technical_match')) for r in rows)
 return state

def refresh_evidence(row,fetch,benchmark,decision):
 from aquant.cn_repair_strategy import evaluate_repair
 from aquant.cn_manager_runtime import evidence
 symbol=row['symbol'];frame=fetch(symbol)
 facts=evidence(symbol,decision);raw=evaluate_repair(frame,benchmark,facts,decision,symbol)
 baseline=raw
 from aquant.cn_repair_entry_policy import apply_entry_policy,signal_factor
 from aquant.cn_repair_events import anchor_from_frame
 raw=apply_entry_policy(raw,row['data_as_of'],decision,dict(run_mode=row.get('run_mode')))
 frozen_anchor=anchor_from_frame(frame,decision)
 metrics=raw.get('metrics',{});checks=[]
 def add(label,passed,value,rule):checks.append(dict(label=label,passed=passed,value=value,rule=rule,detail=str(value)+'；'+rule))
 add('前期主升',metrics.get('prior_gain',0)>=.20,metrics.get('prior_gain'),'峰值前20日涨幅至少20%')
 add('实质调整',.08<=metrics.get('adjustment',0)<=.35,metrics.get('adjustment'),'峰值后回撤8%至35%')
 add('早期右侧修复',.04<=metrics.get('repair',0)<=.15 and float(frame.iloc[-1]['close'])>float(frame.iloc[-2]['close']) and float(frame.iloc[-1]['close'])>float(frame.iloc[-4:-1]['close'].max()),metrics.get('repair'),'低点后反弹4%至15%，收复此前3日收盘')
 relative=metrics.get('relative_strength_20');add('相对强度',None if relative is None else relative>=.01,relative,'对齐基准的20日相对收益至少1个百分点')
 reason=(raw.get('reasons') or ['unknown'])[0];positive=bool(raw.get('evidence'));add('已核验经营事实',True if positive else False if reason=='adverse_operating_evidence' else None,len(raw.get('evidence',[])),'真实可用的正向经营事实，并排除已核验负面经营事实；标题不作为经营事实')
 done=sum(c['passed'] is True for c in checks);unknown=sum(c['passed'] is None for c in checks)
 final=dict(row,strategy='趋势分歧修复',strategy_id='trend_repair',strategy_version=raw['strategy_version'],score=None,logic_score=None,score_available=False,checks=checks,logic_steps=checks,partial_condition_completion=dict(passed=done,total=len(checks),unknown=unknown),quote=dict(latestClose=float(frame.iloc[-1]['close']),latestDate=row['data_as_of']),trigger=raw.get('contract'),invalidation=(raw.get('contract') or {}).get('invalidation_price'),bars=[dict(date=str(r['trade_date'])[:10],close=float(r['close'])) for r in frame.tail(70).to_dict('records')])
 from aquant.cn_policy import sleeve
 raw_action=raw.get('action',raw.get('status'));reasons=raw.get('reasons') or [];match=raw_action=='entry' or reasons[:1] in [['data_gap:available_operating_evidence_required'],['adverse_operating_evidence']]
 industry=production_industry(symbol,row['data_as_of'],row.get('industry'));allowed=bool(sleeve(industry))
 final.update(industry=industry,discovery_industry=row.get('discovery_industry',row.get('industry')),technical_match=match,action=raw_action,qualified=raw_action=='entry',status='qualified' if raw_action=='entry' else 'technical_shape_watch' if match and raw_action=='watch' else 'reject',evidence=raw.get('evidence',[]),contract=raw.get('contract'),features=raw.get('metrics',{}),evidence_checked_at=decision,source='Tushare全池复权初筛 → 现有THS完整日线复核 → 官方经营事实',production_eligible=raw_action=='entry' and allowed,production_note='仍需经理独立资金、行业及总仓位、实时价格和T+1复核' if allowed else '研究范围保留；当前科技/防御生产行业范围以外，不自动买入')
 from aquant.cn_strategy_lab import humanize
 from aquant import cn_manager_runtime as rt
 final['reasons']=[humanize(rt,r) for r in reasons];final['reason']='；'.join(final['reasons']);final['missing_data']=[humanize(rt,r) for r in reasons if r.startswith('data_gap:')]
 final.update(anchor=frozen_anchor,anchor_factor=signal_factor(symbol,row['data_as_of'],(baseline.get('contract') or {}).get('entry_reference')),baseline_qualified=baseline.get('status')=='entry',baseline_version=baseline.get('strategy_version'),entry_policy=raw.get('entry_policy'),operating_evidence=facts,adverse_operating_evidence=any(e.get('kind')=='operating' and e.get('positive') is False for e in facts))
 final['technical_source_confirmed']=True;return final

def run(now=None,max_days=8,max_symbols=600,store=None,api=query):
 now=now or datetime.now(CN);store=store or DiscoveryStore();started=time.monotonic();days=calendar(now);day=days[-1];decision=now.isoformat()
 try:store.suspensions(day,api)
 except ValueError:pass
 rows=store.metadata(day,api);state=dict(id='repair-market:'+day,strategy='趋势分歧修复',strategy_id='trend_repair',status='warming',scan_mode='independent_market',as_of=day,checked_at=decision,source='Tushare官方全市场日线及复权因子；THS完整日线复核',scope_description='沪深上市非ST普通A股；不以原三策略、当日涨幅或科技行业预先截断；不含北交所',coverage=dict(universe=len(rows),limit=len(rows),attempted=0,evaluated=0,failed=0),execution='仅修复经理专属纸面资金；入场仍需完整证据及成交前复核',version=VERSION,errors=[])
 pending=[d for d in days if not all(store.cached_day(k,d) for k in ['daily','adj_factor'])]
 state['history_days_total']=len(days);state['history_days_ready']=len(days)-len(pending);store.save_state(day,state)
 for d in pending[:max_days]:
  for kind,fields in [('daily','ts_code,trade_date,open,high,low,close,vol'),('adj_factor','ts_code,trade_date,adj_factor')]:
   if not store.cached_day(kind,d):store.ingest(kind,d,fetch_pages(api,kind,dict(trade_date=d.replace('-','')),fields))
  state['history_days_ready']+=1;state['checked_at']=datetime.now(CN).isoformat();store.save_state(day,state)
  if time.monotonic()-started>65:break
 if state['history_days_ready']<len(days):return state
 from aquant.cn_manager_runtime import frame_loader,benchmark_or_empty
 fetch=frame_loader(day);benchmark=benchmark_or_empty(fetch)
 if not len(benchmark):raise ValueError('aligned_benchmark_unavailable')
 done=store.done(day)
 from aquant.cn_repair_availability import annotate
 with store.connect() as db:classified=annotate(store.results(day),db,day)
 def retry_due(r):
  try:return (now-datetime.fromisoformat(r.get('checked_at',decision))).total_seconds()>=1800
  except (ValueError,TypeError):return True
 retry=[r for r in classified if r.get('status')=='missing_data' and (not r.get('checked_at') or retry_due(r))][:5];retry_ids={r['symbol'] for r in retry}
 remaining=[r for r in rows if r['symbol'] not in done]+[r for r in rows if r['symbol'] in retry_ids];state['status']='running';store.save_state(day,state)
 for meta in remaining[:max_symbols]:
  symbol=meta['symbol']
  try:
   if symbol in retry_ids:store.backfill(symbol,day,days[0],api)
   frame=store.history(symbol,day);raw=review_shape(frame,benchmark,decision,symbol);code=(raw.get('reasons') or ['unknown'])[0];match=raw.get('status')=='entry' or code in ['data_gap:available_operating_evidence_required','adverse_operating_evidence']
   from aquant.cn_strategy_lab import humanize
   from aquant import cn_manager_runtime as rt
   row=dict(meta,data_as_of=day,action=raw['status'],status='technical_shape_watch' if match else 'missing_data' if code.startswith('data_gap:') else 'watch' if raw['status']=='watch' else 'reject',technical_match=match,qualified=False,features=raw.get('metrics',{}),reason=humanize(rt,code),reasons=[humanize(rt,code)],missing_data=[humanize(rt,code)] if code.startswith('data_gap:') else [],checks=[],strategy_version=raw['strategy_version'],checked_at=decision)
   from aquant.cn_repair_events import anchor_from_frame
   row.update(run_mode='live',quote=dict(latestClose=float(frame[-1]['close']) if isinstance(frame,list) else float(frame.iloc[-1]['close'])),anchor=anchor_from_frame(frame,decision) if match else None)
   if match:
    try:row=refresh_evidence(row,fetch,benchmark,decision)
    except Exception as exc:row.update(status='missing_data',reason='形态初筛匹配，但现有日线源复核失败：'+type(exc).__name__,technical_source_confirmed=False)
  except Exception as exc:row=dict(meta,data_as_of=day,action='unavailable',status='missing_data',technical_match=False,qualified=False,reason='完整日线或复权核验缺失：'+str(exc)[:80])
  row['checked_at']=decision
  store.save_result(day,symbol,row)
  if time.monotonic()-started>65:break
 values=store.results(day);counts=Counter(r['status'] for r in values)
 state.update(status='completed' if len(values)>=len(rows) else 'running',checked_at=datetime.now(CN).isoformat(),technical_matches=sum(bool(r.get('technical_match')) for r in values),qualified=counts['qualified'],group_counts=dict(counts))
 state['coverage'].update(attempted=len(values),evaluated=len(values)-counts['missing_data'],failed=counts['missing_data']);store.save_state(day,state)
 # Refresh real facts independently of scope completion; old rejected shapes are not turned into entries.
 for row in sorted([r for r in values if r.get('technical_match')],key=lambda r:r.get('evidence_checked_at',''))[:12]:
  if time.monotonic()-started>80:break
  try:store.save_result(day,row['symbol'],refresh_evidence(dict(row,run_mode='live'),fetch,benchmark,decision))
  except Exception:pass
 return snapshot(day)

def main():
 import fcntl
 lock=data_dir()/'cn-repair-discovery.lock';lock.parent.mkdir(parents=True,exist_ok=True)
 with lock.open('a') as f:
  try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return
  try:
   result=run();print(json.dumps({k:v for k,v in result.items() if k not in ('results','candidates','watch_candidates')},ensure_ascii=False))
  except Exception as exc:
   store=DiscoveryStore()
   with store.connect() as db:
    row=db.execute('SELECT day,payload FROM repair_state ORDER BY day DESC LIMIT 1').fetchone()
   if row:
    state=json.loads(row['payload']);state.update(error_type=type(exc).__name__,error_reason=str(exc)[:100],checked_at=datetime.now(CN).isoformat());store.save_state(row['day'],state)
   print(json.dumps(dict(status='unavailable',error_type=type(exc).__name__),ensure_ascii=False));raise
if __name__=='__main__':main()
