"""Authenticated A-share research orchestration. Never submits paper orders."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib, json, os, re, sqlite3, threading, uuid

CN=ZoneInfo('Asia/Shanghai')
MANAGERS={'trend_momentum':'A股趋势动量策略','breakout':'突破策略','volume_trend':'放量趋势策略','trend_repair':'趋势分歧修复'}
_lock=threading.Lock()
_active=None
_jobs={}

def now(): return datetime.now(CN)
def dbpath(): return os.getenv('AQUANT_DB_PATH','data/aquant.db')
def account_name(): return os.getenv('AQUANT_PAPER_DISPLAY_ACCOUNT','').strip() or 'system-paper-target-scenario-2026q3'
class ManagedConnection(sqlite3.Connection):
 def __exit__(self,*args):
  try:return super().__exit__(*args)
  finally:self.close()

def connect():
 db=sqlite3.connect(dbpath(),timeout=30,factory=ManagedConnection);db.row_factory=sqlite3.Row;return db

def load_json(name):
 try:
  path=Path(dbpath()).parent/name
  if path.stat().st_size>8_000_000:return {}
  obj=json.loads(path.read_text(encoding='utf8'));return obj if isinstance(obj,dict) else {}
 except (OSError,ValueError):return {}

def universe(as_of=None):
 with connect() as db:
  account=db.execute('SELECT id FROM paper_accounts WHERE name=?',(account_name(),)).fetchone()
  if not account:return [],None
  last=db.execute('SELECT max(trade_date) FROM paper_universe_rows WHERE account_id=?'+(' AND trade_date<=?' if as_of else ''), (account[0],as_of) if as_of else (account[0],)).fetchone()[0]
  rows=[] if not last else [dict(r) for r in db.execute('SELECT * FROM paper_universe_rows WHERE account_id=? AND trade_date=?',(account[0],last))]
 return rows,last

def latest_completed():
 rows,last=universe()
 today=now();cap=today.date() if (today.hour,today.minute)>=(15,10) else (today-timedelta(days=1)).date()
 if not last:return None
 return min(str(last),str(cap))

def prepare_rows(manager_id='all',scope='shared',as_of=None):
 rows,day=universe(as_of)
 if not rows: raise ValueError('尚无共享股票池，请等待盘后数据采集')
 watches=workbench().watchlist(None if manager_id=='all' else manager_id)
 watched={r['symbol'] for r in watches}
 by={r['symbol']:r for r in rows}
 if scope=='watchlist':
  return [dict(by.get(s,{}),symbol=s,source='经理持久观察池') for s in sorted(watched)],day
 from aquant.cn_policy import sleeve
 eligible=[r for r in rows if r.get('eligible') and sleeve(r.get('industry'))]
 # Persistent observers first; remaining slots alternate known-native candidates
 # and deterministic rotation of eligible stocks, never rank solely by today's gain.
 selected=sorted([r for r in eligible if r.get('selected')],key=lambda r:r['symbol'])
 rotating=sorted(eligible,key=lambda r:hashlib.sha256((str(day)+r['symbol']).encode()).hexdigest())
 output=[];seen=set()
 def add(r):
  if r['symbol'] not in seen: output.append(dict(r,source='共享持久股票池；观察优先与轮转覆盖',universe_as_of=day));seen.add(r['symbol'])
 for s in sorted(watched)[:25]:add(dict(by.get(s,{}),symbol=s))
 for i in range(max(len(selected),len(rotating))):
  if i<len(rotating):add(rotating[i])
  if i<len(selected):add(selected[i])
 return output,day

def frame_loader(day):
 def fetch(symbol):
  import pandas as pd
  from aquant.cn_lab.shared import CachedTHS
  start=str(datetime.fromisoformat(day).date()-timedelta(days=400))
  try:frame=CachedTHS(timeout=8).daily_bars(symbol,start,day)
  except Exception as exc:raise ValueError('共享日线获取失败：'+type(exc).__name__) from None
  if frame is None or frame.empty:raise ValueError('完整日线缺失')
  dates=pd.to_datetime(frame['trade_date'],errors='coerce')
  frame=frame.loc[dates.notna() & (dates.dt.strftime('%Y-%m-%d')<=day)].sort_values('trade_date').copy()
  if frame.empty or str(pd.Timestamp(frame.iloc[-1]['trade_date']).date())!=day:raise ValueError('日线未更新至筛选日期')
  frame['complete']=True
  frame.attrs['source']='共享THS历史日线缓存'
  return frame
 return fetch

def evidence(symbol,as_of):
 cutoff=datetime.fromisoformat(as_of)
 if cutoff.tzinfo is None:cutoff=cutoff.replace(tzinfo=CN)
 from aquant.cn_operating_facts import evidence_from_reviews
 result=evidence_from_reviews(load_json('cn-event-review-status.json').get('items',[]),symbol,cutoff)
 for name in ['cn-event-review-status.json','cn-news-status.json']:
  for item in load_json(name).get('items',[]):
   if item.get('symbol')!=symbol:continue
   at=item.get('available_at') or item.get('first_seen_at') or item.get('fetched_at')
   try:
    t=datetime.fromisoformat(str(at).replace('Z','+00:00'))
    if t.tzinfo is None:t=t.replace(tzinfo=CN)
    if t>cutoff:continue
   except (ValueError,TypeError):continue
   # Existing impact_status=review_required is a citation, never a positive fact.
   result.append(dict(published_at=item.get('published_at') or item.get('published_date'),kind='citation',source=item.get('source') or item.get('url') or name,
      available_at=t.isoformat(),detail=str(item.get('title') or '公告待核验'),
      url=item.get('url'),document_status=item.get('document_status','unverified'),
      impact_status=item.get('impact_status','review_required')))
 return result

def native(manager_id,frame,benchmark,metadata,as_of):
 from aquant.paper_trading import PaperTradingService
 service=object.__new__(PaperTradingService);service.enabled_strategies=set(list(MANAGERS.values())[:3])
 chosen=service._select_strategy(frame) or {}
 vote=next((r for r in chosen.get('strategy_votes',[]) if r['strategy']==MANAGERS[manager_id]),None)
 last=float(frame.iloc[-1]['close']);stop={'trend_momentum':.08,'breakout':.07,'volume_trend':.08}[manager_id]
 return dict(status='entry' if vote else 'reject',action='entry' if vote else 'reject',
    reasons=[vote['reason']] if vote else ['未满足本策略完整日线条件'],
    features=dict(score=vote['score'] if vote else None,last_close=last),strategy_version='native-fixed-20261016',
    trigger='完整日线条件已满足，独立执行仍待启用' if vote else '等待本策略完整日线条件',
    invalidation='收盘跌破冻结止损线或趋势退出',contract={'entry_reference':last,'invalidation_price':round(last*(1-stop),4)})

def benchmark_or_empty(fetch):
 try:return fetch('000300.SH')
 except Exception:return []

def workbench(rows=None,day=None):
 from aquant.cn_manager_research import ResearchWorkbench
 from aquant.cn_repair_strategy import evaluate_repair
 day=day or latest_completed() or str(now().date())
 fetch=frame_loader(day)
 return ResearchWorkbench(dbpath(),list_symbols=lambda:rows or [],load_frame=fetch,
  load_benchmark=lambda:benchmark_or_empty(fetch),load_evidence=evidence,native_evaluator=native,repair_evaluator=evaluate_repair,load_calendar=lambda:__import__('aquant.cn_lab.shared',fromlist=['CachedTHS']).CachedTHS(timeout=8).trading_days())

def start_run(body):
 global _active
 manager=body.get('manager_id','all');scope=body.get('scope','shared')
 if manager not in list(MANAGERS)+['all'] or scope not in ['shared','watchlist']:raise ValueError('选股范围或经理无效')
 try:top=int(body.get('top_n',10))
 except (ValueError,TypeError):raise ValueError('数量应为1至30')
 if not 1<=top<=30:raise ValueError('数量应为1至30')
 requested=str(body.get('as_of') or latest_completed() or '')
 try:datetime.strptime(requested,'%Y-%m-%d')
 except ValueError:raise ValueError('尚无有效完整日线日期')
 requested_day=requested
 if requested>str(now().date()):raise ValueError('不能以未来日线选股')
 if requested>str(latest_completed() or ''):
  if datetime.fromisoformat(requested).weekday()>=5:requested=latest_completed()
  else:raise ValueError('该日完整日线尚未就绪')
 with _lock:
  if _active and _active.is_alive():
   current=_jobs['current']
   if (current.get('manager_id'),current.get('scope'),current.get('as_of'),current.get('top_n'))==(manager,scope,requested,top):return dict(current,cached=True,message='相同选股任务运行中，复用任务')
   raise ValueError('另一个范围的选股正在运行，请等待完成后再运行本次任务')
  rows,day=prepare_rows(manager,scope,requested)
  if day!=requested:raise ValueError('该日没有共享股票池，未使用其他日期冒充')
  run_id=str(uuid.uuid4());job=dict(id=run_id,status='queued',progress=0,as_of=day,scope=scope,manager_id=manager,top_n=top,requested_day=requested_day,message='非交易日，使用最近完整交易日 '+day if requested_day!=day else '完整日线研究，最多深析50只')
  _jobs[run_id]=job;_jobs['current']=job
  def execute():
   try:
    job['status']='running'
    wb=workbench(rows,day)
    result=wb.run(run_mode='historical_replay' if requested!=str(latest_completed() or '') else 'live',decision_time=now().isoformat(),max_symbols=50,top_n=top,run_id=run_id,
       managers=list(MANAGERS) if manager=='all' else [manager],as_of=day)
    job.update(result);job['id']=run_id
   except Exception as exc:
    job.update(status='failed',error='选股任务失败：'+type(exc).__name__,message='数据未就绪或计算失败；未产生任何订单')
  _active=threading.Thread(target=execute,name='cn-manager-research',daemon=True);_active.start()
  return dict(job)

def job_status(run_id):
 result=workbench().status(run_id)
 result=result or _jobs.get(run_id) or dict(id=run_id,status='unknown',error='任务不存在')
 result=dict(result)
 result['progress']=min(100,round(100*result.get('processed',0)/max(1,min(result.get('max_symbols',50),len(result.get('scope',[])) or 50))))
 if result.get('status')=='completed_with_errors':result['status']='completed';result['message']='已结束，但有数据异常；请查看覆盖与排除原因'
 if result.get('status')=='failed':result['error']='数据源或计算未就绪，请查看运行报告'
 return result

REASONS={
 'prior_trend_or_material_adjustment_failed':'原上涨幅度或调整幅度未达到本版形态要求',
 'early_right_repair_unconfirmed':'调整后尚未确认早期右侧修复',
 'data_gap:70_complete_sessions_required':'不足70根完整日线',
 'data_gap:aligned_benchmark_required':'缺少同期基准日线，暂不能确认相对强弱',
 'relative_strength_insufficient':'相对基准强度未达到本版要求',
 'relative_strength_failed':'相对基准强度未达到本版要求',
 'adverse_operating_evidence':'存在明确负面经营证据，不能作为入场齐全候选',
 'data_gap:available_operating_evidence_required':'形态可跟踪，缺少已核验且当时可用的经营证据',
 'prior_uptrend_adjustment_early_repair_with_relative_strength_and_operating_evidence':'上涨后调整出现早期修复，相对强弱与经营证据条件齐全',
 'bounded_scope_limit':'达到本次50只深析上限，未分析此股票',
 'missing_daily_bar_at_cutoff':'日线未更新至本次筛选日期',
 'negative_operating_evidence':'存在负面经营证据',
}
def human_reason(value):
 value=str(value or '')
 if value in REASONS:return REASONS[value]
 if value.startswith('data_quality:'):return '行情质量校验未通过：'+value.split(':',1)[-1]
 if value.startswith('data_gap:'):return '数据缺口：'+value.split(':',1)[-1]
 return value

def research_checks(item):
 if item['manager_id']!='trend_repair':
  return [dict(label='原生完整日线规则',state='passed' if item.get('action')=='entry' else 'failed',value='；'.join(item.get('reasons',[])),rule='复用现有规则，各经理分别判断')]
 metrics=item.get('features',{})
 def check(label,key,rule,predicate):
  value=metrics.get(key)
  return dict(label=label,state='pending' if value is None else 'passed' if predicate(value) else 'failed',value='待计算/数据不足' if value is None else str(round(value*100,2))+'%',rule=rule)
 checks=[check('前期上涨','prior_gain','高点前20个交易日涨幅至少20%',lambda v:v>=.2),
  check('分歧调整','adjustment','从高点调整8%至35%',lambda v:.08<=v<=.35),
  check('早期修复','repair','低点后回升4%至15%，收盘收复此前3日收盘',lambda v:.04<=v<=.15)]
 bars=item.get('bars',[])
 if checks[2]['state']=='passed' and len(bars)>=4 and float(bars[-1]['close'])<=max(float(b['close']) for b in bars[-4:-1]):checks[2]['state']='failed'
 checks.append(check('相对强弱','relative_strength_20','20日表现强于基准至少1个百分点',lambda v:v>=.01))
 facts=[e for e in item.get('evidence',[]) if e.get('kind')=='operating']
 state='failed' if any(e.get('positive') is False for e in facts) else 'passed' if any(e.get('positive') is True for e in facts) else 'pending'
 checks.append(dict(label='经营与产业证据',state=state,value='存在已核验经营事实' if state=='passed' else '存在负面经营事实' if state=='failed' else '待补已核验事实，公告标题不代替结论',rule='决策当时已可用、180日内的来源和具体事实'))
 return checks

def projection(item):
 reasons=[human_reason(r) for r in item.get('reasons',[])]
 repair=item['manager_id']=='trend_repair';action=item.get('action','watch')
 status=item.get('status',action)
 matched=item.get('shape_matched',False)
 eligible=action in ['entry','candidate'] or status=='entry'
 phase=('入场条件齐全' if eligible else '形态匹配待证据' if matched and item.get('missing_evidence') else '修复待确认' if repair and action=='watch' else '形态排除' if action=='reject' else '继续观察')
 contract=item.get('contract') or {}
 trigger=item.get('trigger')
 if not isinstance(trigger,str): trigger='等待经营证据与相对强弱复核' if repair and not eligible else '等待独立执行链技术验收'
 evidence_refs=[dict(title=e.get('detail') or e.get('title') or '共享研究证据',url=e.get('url') or (e.get('source') if str(e.get('source','')).startswith('https://') else None),available_at=e.get('available_at'),published_at=e.get('published_at'),status=e.get('impact_status','待核查')) for e in item.get('evidence',[])]
 return dict(item,phase=phase,action='拟买入' if eligible else '继续观察' if action=='watch' else '未入选',
  reason='；'.join(reasons),trigger=trigger,invalidation=str(item.get('invalidation') or '等待入场合同形成；研究不代表买入'),
  status='独立执行待启用' if eligible else '未形成订单',evidence_time=item.get('decision_time'),
  evidence_refs=evidence_refs,gaps=([r for r in reasons if any(k in r for k in ['缺','不足','未更新'])]),
  entry_price=contract.get('entry_reference'),invalidation_price=contract.get('invalidation_price'),
  bars=[dict(b,date=str(b.get('trade_date') or b.get('date'))) for b in item.get('bars',[])],
  raw_action=action,raw_status=status,checks=research_checks(item))

def actual_operations(day):
 with connect() as db:
  acct=db.execute('SELECT id,cash FROM paper_accounts WHERE name=?',(account_name(),)).fetchone()
  if not acct:return [],None
  rows=[dict(r) for r in db.execute('''SELECT o.*,f.trade_date AS fill_trade_date,f.price AS actual_fill_price,f.commission,f.stamp_duty,f.notional,
    (SELECT name FROM paper_universe_rows u WHERE u.account_id=o.account_id AND u.symbol=o.symbol ORDER BY trade_date DESC LIMIT 1) AS name
    FROM paper_orders o LEFT JOIN paper_fills f ON f.order_id=o.id
    WHERE o.account_id=? AND (o.signal_date=? OR f.trade_date=? OR substr(o.created_at,1,10)=?) ORDER BY o.id DESC''',(acct[0],day,day,day))]
  pos=db.execute('SELECT coalesce(sum(quantity*last_price),0) FROM paper_positions WHERE account_id=?',(acct[0],)).fetchone()[0]
 output=[]
 for r in rows:
  output.append(dict(id=str(r['id']),manager_id=r.get('manager_id') or 'legacy',manager_name=MANAGERS.get(r.get('manager_id')) or ('迁移遗留仓 · 冻结合同' if r.get('manager_id')=='legacy' else '旧聚合引擎 · '+str(r.get('strategy_name') or '原策略')),
   symbol=r['symbol'],name=r.get('name') or '名称待同步',decision_time=None,submitted_at=r.get('created_at'),filled_at=r.get('filled_at'),
   signal_date=r['signal_date'],fill_trade_date=r.get('fill_trade_date'),side='买入' if r['side']=='buy' else '卖出',quantity=r['quantity'],
   price=r.get('actual_fill_price') if r['status']=='filled' else r.get('requested_price'),fee=None if r.get('commission') is None else r['commission']+(r.get('stamp_duty') or 0),
   status={'planned':'待执行','filled':'已成交','rejected':'已拒绝','cancelled':'已取消'}.get(r['status'],r['status']),
   reason=r.get('rejection_reason') or r.get('reason') or '原因未记录',legacy_aggregate=r.get('manager_id') not in MANAGERS,version=r.get('strategy_version'),
   time_note='原记录保留；缺少精确决策时间不补造，created_at为原SQLite时间（UTC）'))
 return output,dict(equity=round(acct[1]+pos,2),cash=acct[1],valuation='当前账本标记价；非实时行情',independent_allocation=False)

def candidate_layer(row,layer='shape'):
 entry=row.get('raw_action') in ['entry','candidate']
 shape=entry or (row.get('shape_matched') is True and row.get('raw_action')!='reject')
 return shape if layer=='shape' else shape and not entry if layer=='evidence' else entry if layer=='entry' else True

def research_display_day(filters,wb,complete_day):
 # Default to actual persisted analysis, not a date with no research. An explicit
 # date is exact and must never silently show another day's records.
 if filters.get('date'):return filters['date']
 with wb.connect() as db:
  last=db.execute('SELECT max(as_of) FROM research_decisions WHERE as_of<=?',(complete_day,)).fetchone()[0]
 return last or complete_day

def payload(filters=None):
 filters=filters or {};wb=workbench();complete_day=latest_completed() or str(now().date());day=research_display_day(filters,wb,complete_day)
 # Latest actual persisted decision per manager and security; earlier observations remain immutable.
 rows=wb.decisions(date=day)
 latest={}
 for row in rows:
  key=(row['manager_id'],row['symbol'])
  if key not in latest or row['recorded_at']>latest[key]['recorded_at']:latest[key]=row
 rows=list(latest.values());all_decisions=[projection(r) for r in rows]
 watches=wb.watchlist();operations,account=actual_operations(day)
 managers=[]
 for mid,name in MANAGERS.items():
  own=[r for r in rows if r['manager_id']==mid];candidates=[r for r in own if r.get('action') in ['entry','candidate']]
  count_watch=sum(w['manager_id']==mid for w in watches)
  managers.append(dict(id=mid,name=name,counts=dict(watch=count_watch,candidate=len(candidates),holdings=None,planned=0,filled=0,rejected=0),
    status='选股可用，独立执行待启用',capital=None,allocation=None,occupied=None,reserved=None,
    last_run=max((r['recorded_at'] for r in own),default=None),quote_time=max((r['as_of'] for r in own),default=None),
    summary=f'{len(own)}只已分析，{len(candidates)}只条件齐全，观察池{count_watch}只' if own else '该日尚无独立选股记录',
    empty_reason='资金与批次归属迁移尚未启用；研究按钮不会下单'))
 def keep(r):
  return all(not filters.get(k) or filters[k] in ['all','全部'] or str(r.get(field,''))==str(filters[k]) for k,field in [('manager','manager_id'),('action','action'),('status','status'),('phase','phase')]) and (not filters.get('symbol') or filters['symbol'].lower() in (str(r.get('symbol',''))+str(r.get('name',''))).lower()) and candidate_layer(r,filters.get('layer',''))
 decisions=[r for r in all_decisions if keep(r)]
 for card in managers:
  subset=[r for r in decisions if r['manager_id']==card['id']]
  card['counts']['candidate']=sum(candidate_layer(r) for r in subset)
  card['counts']['ready']=sum(candidate_layer(r,'entry') for r in subset)
  card['filtered_count']=len(subset)
  card['summary']=f"当前筛选{len(subset)}条判断，{card['counts']['candidate']}只候选，其中{card['counts']['ready']}只入场条件齐全；观察池为累计跟踪"
  card['count_scope']='候选包括形态匹配但证据待补，条件齐全单列；观察为累计跟踪，旧引擎成交不分配给经理'

 # Excluded rows stay auditable, but do not swamp the daily candidate worklist.
 decisions.sort(key=lambda r:(r['raw_action'] not in ['entry','candidate'],not r.get('shape_matched',False),-float(r.get('features',{}).get('score') or r.get('features',{}).get('repair') or 0),r['symbol']))
 for d in decisions:
  peers={r['symbol']:r for r in rows if d.get('industry') and d['industry'] not in ['unknown','未知','名称待同步'] and r['industry']==d['industry'] and r['symbol']!=d['symbol']}
  d['sector_peers']=[f"{r.get('name') or '名称待同步'} · {r['symbol']}（同行业，非同题材确认；仅本次覆盖；20日涨幅{str(round(r.get('features',{}).get('scope_return20',0)*100,2))+'%' if r.get('features',{}).get('scope_return20') is not None else '缺少'}）" for r in list(peers.values())[:8]]
 conflicts=[]
 for symbol in sorted({r['symbol'] for r in all_decisions}):
  own=[r for r in all_decisions if r['symbol']==symbol]
  if len({r['raw_action'] for r in own})>1:conflicts.append(dict(symbol=symbol,decisions=own))
 with wb.connect() as db:
  runs=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_runs ORDER BY updated_at DESC LIMIT 100')]
 latest_run=next((r for r in runs if r.get('cutoff')==day and (filters.get('manager') in [None,'','all','全部'] or filters['manager'] in r.get('managers',[]))),None)
 price_series={}
 for d in decisions:
  if d['symbol'] not in price_series:
   price_series[d['symbol']]=[{k:b.get(k) for k in ['date','open','high','low','close']} for b in d.get('bars',[])]
  d.pop('bars',None)
 conflicts=[dict(symbol=c['symbol'],decisions=[{k:d.get(k) for k in ['id','manager_id','symbol','name','phase','action','raw_action','reason','strategy_version']} for d in c['decisions']]) for c in conflicts]
 if latest_run:
  latest_run=dict(latest_run)
  summary=dict(latest_run.get('summary') or {})
  summary['top_candidates']={mid:[{k:d.get(k) for k in ['id','symbol','name','manager_id','action']} for d in group] for mid,group in summary.get('top_candidates',{}).items()}
  latest_run['summary']=summary
 intraday=load_json('cn-intraday-status.json')
 result=dict(as_of=day,research_date=day,latest_completed_date=complete_day,
  research_notice=(f'当前展示最近已有研究：{day}；最新完整日线为{complete_day}，尚未生成对应研究。历史判断仅供复盘，不代表当日新信号；下方实际操作按执行日期单独展示。' if day!=complete_day and not filters.get('date') else f'正在查看指定研究日期：{day}。' if filters.get('date') else None),today=str(now().date()),quote_time=(latest_run or {}).get('cutoff'),cutoff=(latest_run or {}).get('cutoff'),
  execution_status='旧聚合账户持续运行；四经理独立执行待启用',market_status='已收盘/非交易时段' if now().weekday()>4 or not (9<=now().hour<15) else '盘中；本工作台仅用完整日线研究',
  managers=managers,decisions=decisions,operations=[r for r in operations if (filters.get('manager') in [None,'','all','全部'] or r['manager_id']==filters['manager']) and (not filters.get('symbol') or filters['symbol'].lower() in (str(r['symbol'])+str(r.get('name',''))).lower()) and (not filters.get('status') or r['status']==filters['status'])],account=account,
  conflicts=conflicts,watchlist=watches,latest_run=latest_run,price_series=price_series,
  empty_reason='该日没有独立研究记录。可在策略中心运行选股；旧账户操作在下表单独保留。' if not rows else None,
  coverage=dict(evaluated=(latest_run or {}).get('processed',0),eligible=(latest_run or {}).get('eligible_count',0),limit=50,mode='共享股票池：观察优先、原候选与确定轮转；非全市场逐股深析'),
  intraday_checked_at=intraday.get('checked_at'),evidence_pipeline_status='公告全文按报告期与数值比较提取已核验经营事实；不确定内容保留待审查引用，缺失证据保持观察',independent_execution_enabled=False)
 from aquant.cn_manager_view import augment
 return augment(result,filters,connect,now,actual_operations,MANAGERS)

def reports():
 wb=workbench()
 with wb.connect() as db:
  rows=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_runs ORDER BY updated_at DESC LIMIT 30')]
 items=[]
 for r in rows:
  summary=r.get('summary') or {}
  lines=[f"交易日：{r.get('cutoff')}；任务编号：{r['id']}",f"分析{r.get('processed',0)}只，数据/计算异常{len(r.get('errors',[]))}项；本次研究未创建订单。",'覆盖仅限本批共享股票池，结果不代表全市场。']
  for mid in r.get('managers',[]):
   counts=summary.get('manager_counts',{}).get(mid,{})
   top=summary.get('top_candidates',{}).get(mid,[])
   lines.append(f"【{MANAGERS.get(mid,mid)}】入场齐全{counts.get('entry',0)}，观察{counts.get('watch',0)}，未入选{counts.get('reject',0)}。")
   for d in top:
    lines.append(f"- {d.get('name') or '名称待同步'} {d['symbol']}：{'条件齐全' if d['action']=='entry' else '形态候选，待确认'}；{'；'.join(human_reason(x) for x in d.get('reasons',[]))}；版本{d.get('strategy_version')}；决策{d['id']}")
  lines.append(f"同股观点分歧：{len(summary.get('conflicts',[]))}只；需补充证据的判断：{summary.get('missing_evidence',0)}条。")
  for c in summary.get('conflicts',[]):lines.append(c['symbol']+'：'+'；'.join(MANAGERS.get(mid,mid)+' '+action for mid,action in c.get('intents',{}).items()))
  attached=[d.get('shared_research_ref') for d in wb.decisions(run_id=r['id']) if d.get('shared_research_ref')]
  if attached:
   counts=[x.get('coverage') or {} for x in attached if x.get('status')=='available']
   lines.append(f"共享研究附件：{len(counts)}/{len(attached)}可用；每条原决策保留证据去重、支持/反面/未知与知识截止，不改变分数或下单。请在完整判断展开查看；研究观察不等于交易胜率。")
  lines.append('复查重点：补齐证据与异常数据，再对照原预期持续跟踪。本报告为规则研究复盘，成交需核对经理实际订单流水，不能用本研究报告替代交易绩效或宣称策略有效。')
  items.append(dict(id=r['id'],title='四策略选股与研究复盘',as_of=r.get('cutoff'),summary=f"状态 {r['status']}；分析{r.get('processed',0)}只；异常{len(r.get('errors',[]))}项；未创建订单",content='\n'.join(lines),kind='research'))
 return dict(reports=items,upgrades=[],upgrade_status='尚无通过验证并激活的四经理策略升级',weekly_status='研究报告已留存；独立绩效从实际迁移激活后成交计算，不能沿用旧账户历史收益')

def request(method,path,body=None,query=None):
 if method=='GET' and path=='/api/cn-managers/exits':
  from aquant.cn_exit_status import payload as exit_payload
  return exit_payload(dbpath(),account_name(),now().isoformat())
 if path.startswith('/api/cn-managers/repair-review/'):
  from aquant.cn_repair_weekly import request as weekly_request
  return weekly_request(method,path,body,query)
 body=body or {};query=query or {}
 flat={k:v[0] if isinstance(v,list) and v else v for k,v in query.items()}
 if method=='GET' and path=='/api/cn-managers/research-context':
  from aquant.cn_shared_research import review_request
  return review_request(query)
 if method=='GET' and path=='/api/cn-managers/workbench':return payload(flat)
 if method=='GET' and path=='/api/cn-managers/runs':return job_status(flat.get('id',''))
 if method=='GET' and path=='/api/cn-managers/reports':return reports()
 if method=='GET' and path=='/api/cn-managers/watchlist':return dict(items=workbench().watchlist(flat.get('manager_id')))
 if method=='POST' and path=='/api/cn-managers/runs':return start_run(body)
 if method=='POST' and path=='/api/cn-managers/watchlist':
  symbol=str(body.get('symbol','')).upper()
  if not re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ',symbol):raise ValueError('A股代码无效')
  mid=body.get('manager_id');decision_id=body.get('decision_id')
  if mid not in MANAGERS:raise ValueError('经理无效')
  if decision_id:
   with workbench().connect() as db:
    found=db.execute('SELECT 1 FROM research_decisions WHERE id=? AND manager_id=? AND symbol=?',(decision_id,mid,symbol)).fetchone()
   if not found:raise ValueError('决策不属于该经理或股票')
  return workbench().observe(mid,symbol,str(body.get('note',''))[:500],decision_id)
 raise ValueError('不支持的研究操作')

def catalog():
 return [dict(id=mid,strategyKey=mid,name=name,type='A股独立研究',description='主升后调整的早期右侧修复；形态、经营证据与入场齐全分层展示' if mid=='trend_repair' else '复用已固定的原生完整日线条件，独立保留研究判断',signals=['完整日线研究','观察池持久跟踪','研究运行不下单'],version='trend-repair-0.1.0' if mid=='trend_repair' else 'native-fixed-20261016',research_callable=True,independent_execution_enabled=False) for mid,name in MANAGERS.items()]
