"""Bounded, read-only A-share strategy discovery; no execution/account writes."""
from datetime import datetime
import copy, math, threading, uuid
from concurrent.futures import ThreadPoolExecutor
_executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='cn-strategy-research')
_jobs = {}
_lock = threading.Lock()

def catalog():
 from aquant.live_api import strategy_catalog_payload, us_strategy_catalog, STRATEGY_CATALOG, ADVANCED_STRATEGY_DISPLAY_NAMES
 from aquant.cn_manager_runtime import MANAGERS
 from aquant import live_api
 GITHUB_STRATEGY_NAMES=getattr(live_api,'GITHUB_STRATEGY_NAMES',set(r['name'] for r in strategy_catalog_payload() if str(r.get('name','')).startswith('GitHub ')))
 cn_names={r["name"] for r in STRATEGY_CATALOG}|set(ADVANCED_STRATEGY_DISPLAY_NAMES.values())|set(GITHUB_STRATEGY_NAMES)|set(MANAGERS.values())
 us_names={r["name"] for r in us_strategy_catalog()}
 items=[]
 for row in strategy_catalog_payload():
  if row.get('name') in us_names or row.get('name') not in cn_names:continue
  if str(row.get('market','')).lower() in ('us','美股') or str(row.get('name','')).startswith('美股') or '美股' in str(row.get('type','')):continue
  r=dict(row);r['id']=r.get('id') or r.get('strategyKey') or r['name'];r['strategyKey']=r['id'];r['research_callable']=True
  gaps=required_gaps(r['id'],set(),{})
  if gaps:r.update(readiness='missing_data',readiness_required=gaps,description='当前仅可检查数据与规则缺口：'+'；'.join(gaps)+'。不会用价格代理判为本策略合格股票。')
  items.append(r)
 return items

def resolve(value, items=None):
 if items is None:
  from aquant.cn_manager_runtime import MANAGERS
  for ident,name in MANAGERS.items():
   if value in (ident,name):return dict(id=ident,name=name,strategyKey=ident)
 for row in catalog() if items is None else items:
  if value in (row['id'],row['name'],row.get('strategyKey')):return row
 raise ValueError('未知A股策略')

def current_enter(signal, day):
 at=next((getattr(signal,k,None) for k in ('signal_date','trade_date','date','timestamp') if getattr(signal,k,None) is not None),None)
 return (at is None or str(at)[:10]==day) and getattr(getattr(signal,'signal_type',None),'value',None)=='enter'

def required_gaps(key, columns, metadata):
 # These implementations use price proxies or are not implemented. Do not
 # advertise their price-only output as financial/industry qualification.
 blocked={'AShareGrowthQualityV1':'真实成长质量财务规则尚未接入', 'AShareEarningsRevisionV1':'真实盈利修正数据及规则尚未接入','AShareValueQualityV1':'估值质量规则尚未接入','AShareDividendLowVolV1':'真实股息数据及规则尚未接入','AShareIndustryRotationV1':'行业横截面轮动规则尚未接入','AShareSmallCapMomentumV1':'市值因子及小盘规则尚未接入'}
 if key in blocked:return [blocked[key]]
 if key=='AShareETFTrendRotationV1' and metadata.get('asset_type')!='etf':return ['ETF股票池']
 return []

def humanize(rt,value):
 text=str(value)
 translations={'early_right_repair_unconfirmed':'早期右侧修复尚未确认','relative_strength_insufficient':'相对基准强度不足','data_gap:70_complete_sessions_required':'至少需要70根完整日线','data_gap:aligned_benchmark_required':'缺少日期对齐的基准日线','data_gap:available_operating_evidence_required':'缺少决策时已核验可用的经营证据','prior_trend_or_material_adjustment_failed':'前期主升或实质调整条件不足','adverse_operating_evidence':'存在负面经营证据','prior_uptrend_adjustment_early_repair_with_relative_strength_and_operating_evidence':'前期主升、调整、早期修复、相对强度与经营证据全部满足'}
 return translations.get(text,getattr(rt,'human_reason',str)(text))

def bar_gaps(frame):
 import pandas as pd
 required=['open','high','low','close','volume']
 if any(c not in frame for c in required):return ['缺少完整OHLCV字段']
 nums=frame[required].apply(pd.to_numeric,errors='coerce')
 if not all(math.isfinite(float(v)) for v in nums.to_numpy().flat):return ['OHLCV含非有限数值']
 if (nums[['open','high','low','close']]<=0).any().any() or (nums.volume<0).any():return ['OHLC价格非正数或成交量为负']
 if (nums.high<nums[['open','close','low']].max(axis=1)).any() or (nums.low>nums[['open','close','high']].min(axis=1)).any():return ['OHLC高低价格关系不一致']
 if 'complete' in frame and not frame['complete'].eq(True).all():return ['含未完成日线']
 return []

def finish_results(results, top_n):
 rank=lambda r:-(r.get('score') if isinstance(r.get('score'),(int,float)) else -1)
 return dict(results=results,candidates=sorted([r for r in results if r['action']=='entry'],key=rank)[:top_n],watch_candidates=[r for r in results if r['action']=='watch'][:top_n])

def evaluate_one(strategy,frame,benchmark,metadata,as_of,evidence=None,decision_time=None):
 from aquant import cn_manager_runtime as rt
 row=resolve(strategy);name=row['name'];key=row['id'];symbol=metadata.get('symbol','')
 import pandas as pd
 frame=frame.copy();frame['trade_date']=pd.to_datetime(frame['trade_date'],errors='coerce');frame=frame.sort_values('trade_date')
 invalid_dates=frame.trade_date.isna().any() or frame.trade_date.duplicated().any()
 frame=frame.loc[frame.trade_date.isna() | (frame.trade_date.dt.strftime('%Y-%m-%d')<=as_of)]
 result=dict(symbol=symbol,name=metadata.get('name') or symbol,strategy=name,strategy_id=key,action='unavailable',qualified=False,score=None,logic_score=None,score_available=False,checks=[],missing_data=[],features={},data_as_of=as_of,bars=[],source='共享THS历史日线缓存',execution_enabled=False)
 def finish(action,reasons,checks=None):
  result.update(action=action,qualified=action=='entry',action_label={'entry':'买入观察','watch':'技术形态观察 / 待经营证据' if result.get('technical_shape_watch') else '待确认','reject':'继续观察','unavailable':'数据不足'}[action],reasons=reasons,reason='；'.join(reasons))
  result['status']={'entry':'qualified','watch':'technical_shape_watch' if result.get('technical_shape_watch') else 'missing_data' if result.get('missing_data') else 'watch','reject':'reject','unavailable':'missing_data'}[action]
  if action=='unavailable' and not result['missing_data']:result['missing_data']=list(reasons)
  result['missing_data']=[humanize(rt,r) for r in result['missing_data']]
  result['checks']=checks or [dict(label=r,passed=None if action=='unavailable' else action=='entry',detail=r) for r in reasons]
  for step in result['checks']:
   for field in ('detail','value','rule'):
    if isinstance(step.get(field),str):step[field]='；'.join(humanize(rt,r) for r in step[field].split('；'))
   step.setdefault('value',step.get('detail',step.get('value')));step.setdefault('rule',step.get('detail',step.get('rule','固定策略条件')))
  passed=sum(step.get('passed') is True for step in result['checks']);total=len(result['checks']);unknown=sum(step.get('passed') is None for step in result['checks'])
  completion=dict(passed=passed,total=total,unknown=unknown,percent=round(passed/total*100,1) if total else None)
  result['partial_condition_completion']=completion;result['condition_completion']=dict(completion,ratio=passed/total if total else None)
  result['logic_steps']=result['checks'];result['data_source']=result['source'];result['price_chart']=result['bars'];result['signal_date']=as_of;return result
 if invalid_dates or frame.empty or str(frame.iloc[-1].trade_date.date())!=as_of:
  result['missing_data']=['完整筛选日期日线'];return finish('unavailable',result['missing_data'])
 gaps=bar_gaps(frame)
 if key in rt.MANAGERS and key!='trend_repair' and len(frame)<70:gaps.append('原生策略需要70根完整日线')
 if gaps:result['missing_data']=gaps;return finish('unavailable',gaps)
 frame['symbol']=symbol
 last=float(frame.iloc[-1]['close']);result['quote']=dict(latestClose=last,latestDate=as_of)
 result['bars']=[dict(date=str(r.trade_date.date()),close=float(r.close)) for r in frame.tail(70).itertuples()]
 result['checks']=[dict(label='完整日线截至筛选日',passed=True,detail=as_of)]
 if key in rt.MANAGERS:
  if key=='trend_repair':
   from aquant.cn_repair_strategy import evaluate_repair
   raw=evaluate_repair(frame,benchmark,evidence or [],decision_time or as_of+'T15:10:00+08:00',symbol=symbol)
   from aquant.cn_repair_entry_policy import apply_entry_policy
   raw=apply_entry_policy(raw,as_of,decision_time or rt.now().isoformat(),dict(run_mode='live' if decision_time or as_of==rt.latest_completed() else 'historical_replay'))
  else:raw=rt.native(key,frame,benchmark,metadata,as_of)
  result['features']=raw.get('features',raw.get('metrics',{}));score=result['features'].get('score')
  result['score']=score;result['logic_score']=score;result['score_available']=isinstance(score,(int,float))
  result.update(trigger=raw.get('trigger') or raw.get('contract'),invalidation=raw.get('invalidation') or (raw.get('contract') or {}).get('invalidation_price'),contract=raw.get('contract'),strategy_version=raw.get('strategy_version'),evidence=raw.get('evidence',[]),technical_shape_watch=raw.get('status')=='watch' and 'data_gap:available_operating_evidence_required' in raw.get('reasons',[]))
  result['missing_data']=[x for x in raw.get('reasons',[]) if 'data_gap' in x]
  checks=native_checks(key,frame,raw)
  human=lambda r:humanize(rt,r)
  return finish(raw.get('action',raw.get('status','reject')),[human(r) for r in raw.get('reasons',[])],checks)
 gaps=required_gaps(key,set(frame.columns),metadata)
 if gaps:result['missing_data']=gaps;return finish('unavailable',gaps)
 if name.startswith('GitHub '):
  from aquant.github_skills.adapter import research_result
  raw=research_result(symbol,name,frame,datetime.fromisoformat(as_of).date(),result['source'])
  result.update({k:v for k,v in raw.items() if k not in ('symbol','strategy','action','reason')})
  code=str(raw.get('action_code',raw.get('action',''))).lower()
  qualified=bool(raw.get('score_available')) and isinstance(raw.get('score'),(int,float)) and raw['score']>=65
  result['logic_score']=raw.get('score');result['missing_data']=list(raw.get('unavailable',{}));return finish('entry' if qualified else 'reject' if raw.get('score_available') else 'unavailable',[str(raw.get('reason',''))],raw.get('logic_steps'))
 from aquant.live_api import _strategy_by_name
 from aquant.strategy.advanced import ADVANCED_STRATEGY_DISPLAY_NAMES,_score
 allowed=set(ADVANCED_STRATEGY_DISPLAY_NAMES)|{'双均线趋势策略','RSI 反转策略'}
 if key not in allowed and name not in allowed:result['missing_data']=['本策略尚无独立筛选评估器'];return finish('unavailable',result['missing_data'])
 if len(frame)<(125 if key in ADVANCED_STRATEGY_DISPLAY_NAMES else 60):return finish('unavailable',['历史完整日线不足'])
 selected=_strategy_by_name(name);signals=selected.generate(frame)
 if key in ADVANCED_STRATEGY_DISPLAY_NAMES:
  value=float(_score(frame,key).iloc[-1]);score=round(value*100,2) if math.isfinite(value) else None
  result.update(score=score,logic_score=score,score_available=score is not None)
 latest=signals[-1] if signals else None;entry=latest is not None and current_enter(latest,as_of)
 exit_signal=latest is not None and getattr(getattr(latest,'signal_type',None),'value',None)=='exit'
 result['exit_signal']=exit_signal
 output=finish('entry' if entry else 'reject',[str(latest.reason) if latest else '当前完整日线未产生本策略入场信号'],[dict(label='本策略当前完整日线入场信号',passed=entry,detail=str(latest.reason) if latest else '无新入场信号')])
 if exit_signal:output.update(action_label='卖出 / 减仓观察',action_code='exit')
 return output

def native_checks(key,frame,raw):
 from aquant.cn_strategy_contract import RULES
 if key=='trend_repair':
  metrics=raw.get('metrics',{});checks=[]
  for label,k,predicate in [('先前主升至少20%','prior_gain',lambda x:x>=.2),('调整8%至35%','adjustment',lambda x:.08<=x<=.35),('早期修复4%至15%','repair',lambda x:.04<=x<=.15),('20日相对强度至少1%','relative_strength_20',lambda x:x>=.01)]:
   v=metrics.get(k);checks.append(dict(label=label,passed=predicate(v) if v is not None else None,detail=f'{v:.2%}' if v is not None else '等待前置条件/数据'))
  checks.append(dict(label='已核验可用经营证据',passed=bool(raw.get('evidence')),detail='；'.join(raw.get('reasons',[]))))
  checks.append(dict(label='本策略全部严格入场条件',passed=raw.get('status')=='entry',detail='；'.join(raw.get('reasons',[]))))
  return checks
 names={'trend_momentum':'A股趋势动量策略','breakout':'突破策略','volume_trend':'放量趋势策略'}
 params=RULES[names[key]]['parameters'];c=frame.close;ma20=float(c.tail(20).mean());ma60=float(c.tail(60).mean());last=float(c.iloc[-1]);vol=float(frame.volume.iloc[-1]);baseline=float(frame.volume.iloc[-21:-1].mean());vr=vol/baseline if baseline else 0
 high=float(frame.high.iloc[-21:-1].max());checks=[]
 def add(label,passed,detail):checks.append(dict(label=label,passed=bool(passed),detail=detail))
 if key!='volume_trend':add('收盘突破前20日高点',last>high,f'{last:.3f} > {high:.3f}')
 if key=='trend_momentum':add('收盘 > MA20 > MA60',last>ma20>ma60,f'{last:.3f} / {ma20:.3f} / {ma60:.3f}')
 if key=='breakout':add('MA20 ≥ MA60×0.98',ma20>=ma60*.98,f'{ma20:.3f} / {ma60:.3f}')
 if key=='volume_trend':add('收盘 > MA20',last>ma20,f'{last:.3f} > {ma20:.3f}')
 add('本策略量比阈值',vr>=params['volume_ratio_min'],f"{vr:.3f} ≥ {params['volume_ratio_min']}")
 add('原生完整入场条件（含交易过滤）',raw.get('action')=='entry','；'.join(raw.get('reasons',[])))
 return checks

def _context():
 from aquant import cn_manager_runtime as rt
 day=rt.latest_completed()
 if not day:raise ValueError('尚无完整交易日共享数据')
 return rt,day,rt.frame_loader(day)

def presentation(result):
 result=dict(result);result['action_code']=result.get('action_code',result['action']);result['action']=result['action_label']
 return result

def analysis(symbol,strategy):
 rt,day,fetch=_context();symbol=symbol.strip().upper()
 rows,_=rt.universe(day);metadata=next((dict(r) for r in rows if r['symbol']==symbol),{'symbol':symbol})
 return presentation(evaluate_one(strategy,fetch(symbol),rt.benchmark_or_empty(fetch),metadata,day,rt.evidence(symbol,day+'T15:10:00+08:00')))

def compare(symbols,strategies):
 names=list(dict.fromkeys(x.strip() for x in strategies.split(',') if x.strip()));symbols=list(dict.fromkeys(x.strip().upper() for x in symbols.split(',') if x.strip()))
 if not names or not symbols:raise ValueError('请选择股票和策略')
 if len(symbols)>20 or len(names)>64:raise ValueError('最多20只股票及64个策略')
 for name in names:resolve(name)
 rt,day,fetch=_context();benchmark=rt.benchmark_or_empty(fetch);rows,_=rt.universe(day);by={r['symbol']:r for r in rows};items=[]
 for symbol in symbols:
  frame=fetch(symbol);evidence=rt.evidence(symbol,day+'T15:10:00+08:00')
  votes=[presentation(evaluate_one(n,frame,benchmark,by.get(symbol,{'symbol':symbol}),day,evidence)) for n in names]
  scores=[r['score'] for r in votes if r.get('score_available') and r.get('score') is not None]
  items.append(dict(symbol=symbol,strategies=votes,combined=dict(score=round(sum(scores)/len(scores),2) if scores else None,score_available=bool(scores),scored_votes=len(scores),total_votes=len(votes),buy_votes=sum(r['qualified'] for r in votes),sell_votes=sum(r.get('exit_signal',False) for r in votes),action='研究观察',target_weight_cap=0,method='available_strategy_score_mean; missing scores excluded',overlap_notice='策略评分口径不同，平均分不是胜率')))
 return dict(status='ok',mode='research_only',items=items,symbols=symbols,strategies=names,data_as_of=day,allocation=dict(max_single_position=0,max_total_exposure=0,max_holdings=0,cash_weight=1,method='research_only_no_allocation'))

def start_run(body):
 row=resolve(str(body.get('strategy','')));top_n=max(1,min(int(body.get('top_n',10)),50))
 if row['id']=='trend_repair':
  from aquant.cn_repair_discovery import active,snapshot
  if active():return snapshot()
 rt,day,fetch=_context();rows,poolday=rt.prepare_rows(as_of=day)
 rows=list({r['symbol']:r for r in rows}.values());run=dict(id=str(uuid.uuid4()),status='queued',strategy=row['name'],strategy_id=row['id'],top_n=top_n,as_of=day,coverage_limit=50,coverage=dict(universe=len(rows),attempted=0,evaluated=0,failed=0,limit=50),results=[],candidates=[],watch_candidates=[],errors=[],source='共享持久股票池；观察优先与轮转覆盖',pool_as_of=poolday)
 with _lock:
  for existing in _jobs.values():
   if existing['status'] in ('queued','running') and (existing['strategy_id'],existing['as_of'],existing.get('top_n',10))==(row['id'],day,top_n):return copy.deepcopy(existing)
  for key in list(_jobs):
   if len(_jobs)<30:break
   if _jobs[key]['status'] not in ('queued','running'):del _jobs[key]
  if len(_jobs)>=30:raise ValueError('待处理的筛选任务较多，请稍后再提交；已提交的任务会继续运行')
  _jobs[run['id']]=run
 def execute():
  results=[];errors=[]
  try:
   with _lock:run['status']='running'
   benchmark=rt.benchmark_or_empty(fetch)
   for metadata in rows[:50]:
    try:results.append(evaluate_one(row['id'],fetch(metadata['symbol']),benchmark,metadata,day,rt.evidence(metadata['symbol'],day+'T15:10:00+08:00')))
    except Exception as exc:errors.append(dict(symbol=metadata['symbol'],reason=type(exc).__name__+'：本股数据或策略评估失败'))
    with _lock:run['coverage'].update(attempted=len(results)+len(errors),evaluated=len(results),failed=len(errors))
   with _lock:run.update(finish_results(results,top_n));run.update(errors=errors,status='completed')
  except Exception as exc:
   with _lock:run.update(status='failed',errors=[dict(reason=type(exc).__name__+'：筛选运行失败')])
 try:_executor.submit(execute)
 except RuntimeError:
  with _lock:run['status']='failed'
  raise ValueError('研究服务正在重启，请稍后重新提交')
 with _lock:return copy.deepcopy(run)

def request(method,path,body=None,query=None):
 query=query or {};arg=lambda k:(query.get(k) or [''])[0]
 if method=='GET' and path.endswith('/research-context'):
  from aquant.cn_shared_research import review_request
  return review_request(query)
 if method=='GET' and path.endswith('/repair-scan'):
  from aquant.cn_repair_discovery import snapshot
  return snapshot()
 if method=='GET' and path.endswith('/catalog'):
  items=catalog();return dict(items=items,strategies=items)
 if path.endswith('/runs'):
  if method=='POST':return start_run(body or {})
  if arg('id').startswith('repair-market'):
   from aquant.cn_repair_discovery import snapshot
   return snapshot(arg('id').split(':',1)[1] if ':' in arg('id') else None)
  with _lock:
   if arg('id') not in _jobs:raise ValueError('筛选运行不存在或服务已重启')
   return copy.deepcopy(_jobs[arg('id')])
 if method=='GET' and path.endswith('/analysis'):return analysis(arg('symbol'),arg('strategy'))
 if method=='GET' and path.endswith('/compare'):return compare(arg('symbols'),arg('strategies'))
 raise ValueError('未知策略研究接口')

