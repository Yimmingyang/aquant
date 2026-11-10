"""Minute-polled paper execution using source-timed quotes, never real orders."""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import json,os,math
import pandas as pd
from aquant.paper_trading import PaperTradingStore,PaperTradingService,Order,OrderSide
from aquant.paper_schedule import serialized_paper_run
from aquant.cn_policy import enabled as policy_enabled,entry_rejection,sleeve,LIMITS
CN=ZoneInfo('Asia/Shanghai')

def fresh_quote(quote,now):
 try:
  stamp=datetime.fromisoformat(quote['source_time'])
  if stamp.tzinfo is None:return False
  age=(now-stamp).total_seconds();price=float(quote['last'])
  return stamp.astimezone(CN).date()==now.date() and 0<=age<=90 and math.isfinite(price) and price>0
 except (KeyError,ValueError,TypeError):return False

def execute_tick(service,now,frames,quotes,entry_symbols):
 hm=(now.hour,now.minute)
 if not ((9,31)<=hm<(11,30) or (13,1)<=hm<(15,0)):return {'status':'outside_session','filled':0,'planned':0,'rejected':0}
 store=service.store;account=store.ensure_account(service.account_name,service.config.initial_cash)
 with store._connect() as db:
  fm=db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone()
  if fm and db.execute('SELECT 1 FROM fm_allocation WHERE account_id=?',(account.id,)).fetchone():
   from aquant.cn_manager_execution import execute_tick as manager_tick, enabled
   if not enabled():return {'status':'manager_frozen_disabled','filled':0,'planned':0,'rejected':0}
   return manager_tick(service,now,frames,quotes,entry_symbols)

 valid={s:f for s,f in frames.items() if not f.empty and fresh_quote(quotes.get(s,{}),now) and pd.Timestamp(f.iloc[-1]['trade_date']).date()==now.date()}
 if not valid:return {'status':'no_fresh_data','filled':0,'planned':0,'rejected':0}
 from aquant.cn_portfolio_guard import enabled as guard_enabled,evaluate_guard
 portfolio_guard={'allowed':True,'reason':'disabled'}
 if guard_enabled():
  try:
   with store._connect() as db:
    db.execute('BEGIN IMMEDIATE')
    portfolio_guard=evaluate_guard(db,account.id,quotes,now,service.config.max_drawdown_stop)
  except Exception as exc:
   portfolio_guard={'allowed':False,'reason':'guard_unavailable','error_type':type(exc).__name__}

 store.release_t_plus_one(account.id,now.date())
 store.refresh_prices(account.id,{s:float(quotes[s]['last']) for s in valid})
 # Intraday never routes daily strategies on incomplete daily volume.
 service.strategy_version='intraday_confirm_v2'
 planned=0
 pending=store.planned_orders(account.id)
 pending_sells={str(r['symbol']) for r in pending if r['side']=='sell'}
 for detail in store.position_details(account.id):
  symbol=str(detail['symbol'])
  if symbol not in valid or symbol in pending_sells:continue
  price=float(quotes[symbol]['last']);stop=float(detail.get('stop_loss_price') or 0);take=float(detail.get('take_profit_price') or 0)
  reason='intraday_stop_loss' if stop and price<=stop else 'intraday_take_profit' if take and price>=take else None
  if reason:
   quantity=int(detail['available_quantity'] or detail['quantity'])
   planned+=int(store.plan_order(account.id,Order(symbol,OrderSide.SELL,quantity,price,reason=reason),now.date(),service.strategy_version,strategy_name=str(detail.get('strategy_name') or '风险退出')))
 filled=rejected=0
 for record in store.planned_orders(account.id):
  symbol=str(record['symbol'])
  if symbol not in valid:continue
  bar=valid[symbol].iloc[-1].copy();price=float(quotes[symbol]['last']);bar['open']=price
  side=OrderSide(str(record['side']));positions=store.positions(account.id)
  order=Order(symbol,side,int(record['quantity']),price,reason=str(record['reason'])+'; intraday_current_quote='+quotes[symbol]['source_time'])
  if side==OrderSide.BUY:
   if not portfolio_guard['allowed']:
    record_check(store,record,now,quotes[symbol],portfolio_guard['reason']);continue
   history=valid[symbol][pd.to_datetime(valid[symbol]['trade_date']).dt.date<now.date()]
   expected=valid[symbol].attrs.get('previous_trade_date')
   previous=pd.Timestamp(history.iloc[-1]['trade_date']).date() if not history.empty else None
   failure=entry_rejection(dict(record),price,expected or previous)
   if previous is None or (expected is not None and previous!=expected):failure='entry_completed_daily_missing'
   if failure:
    store.reject_order(int(record['id']),failure);rejected+=1
    record_check(store,record,now,quotes[symbol],failure);continue
   if policy_enabled():
    bucket=sleeve(valid[symbol].attrs.get('industry'))
    positions_now=store.positions(account.id)
    equity=store._account_by_id(account.id).cash+sum(p.market_value for p in positions_now.values())
    from aquant.cn_policy import sleeve_usage
    # Existing holdings are all charged to aggregate risk; no forced style rotation.
    used=sleeve_usage(store,account.id,valid)
    own_requested=record['quantity']*float(record['requested_price'])
    prospective=record['quantity']*price*(1+service.config.slippage_bps/10000)
    # Pending orders reserve capital too; reject instead of silently resizing frozen orders.
    all_reserved=sum(r['quantity']*float(r['requested_price'] or 0) for r in store.planned_orders(account.id) if r['side']=='buy')
    total=sum(p.market_value for p in positions_now.values())+all_reserved-own_requested+prospective
    if bucket is None or 'policy=tech_core_v1' not in str(record['reason']):failure='entry_policy_revalidation_required'
    elif used[bucket]-own_requested+prospective>equity*LIMITS[bucket]+1e-6:failure='entry_sleeve_budget'
    elif total>equity*min(.40,service.config.max_total_exposure)+1e-6:failure='entry_aggregate_budget'
    if failure:
     store.reject_order(int(record['id']),failure);rejected+=1;record_check(store,record,now,quotes[symbol],failure);continue
   if symbol not in positions and len(positions)>=service.config.max_holdings:
    record_check(store,record,now,quotes[symbol],'max_holdings');continue
   decision=service.risk.check_order(order,store._account_by_id(account.id).cash,positions)
   if not decision.allowed:
    record_check(store,record,now,quotes[symbol],decision.reason_code);continue
  outcome=service.execution.execute_order(order,bar,store._account_by_id(account.id).cash,positions)
  if outcome.fill is None:
   record_check(store,record,now,quotes[symbol],str(outcome.reason_code or 'execution_blocked'));continue
  # Atomic core apply_fill checks order status, cash and T+1 again.
  if store.apply_fill(account.id,int(record['id']),outcome.fill,now.date()):
   filled+=1
   record_check(store,record,now,quotes[symbol],'filled')
   with store._connect() as db:
    db.execute('CREATE TABLE IF NOT EXISTS paper_intraday_fill_evidence(order_id INTEGER PRIMARY KEY,source_time TEXT,observed_at TEXT,quoted_price REAL,signal_basis TEXT)')
    db.execute('INSERT OR IGNORE INTO paper_intraday_fill_evidence VALUES(?,?,?,?,?)',(int(record['id']),quotes[symbol]['source_time'],now.isoformat(),price,valid[symbol].attrs.get('ohlcv_source','eastmoney_completed_minutes')))
  else:
   rejected+=1
   with store._connect() as db:
    latest=db.execute('SELECT rejection_reason FROM paper_orders WHERE id=?',(record['id'],)).fetchone()
   record_check(store,record,now,quotes[symbol],str(latest['rejection_reason'] or 'atomic_fill_rejected'))
 return {'status':'completed','filled':filled,'planned':planned,'rejected':rejected,'fresh_symbols':len(valid),'signal_basis':'frozen_completed_daily_plus_intraday_price_confirmation','execution':'current_source_quote_plus_costs','portfolio_guard':portfolio_guard}

def record_check(store,record,now,quote,decision):
 with store._connect() as db:
  db.execute('CREATE TABLE IF NOT EXISTS paper_entry_checks(order_id INTEGER PRIMARY KEY, account_id INTEGER, symbol TEXT, signal_date TEXT, observed_at TEXT, source_time TEXT, quoted_price REAL, decision TEXT, policy TEXT)')
  db.execute('INSERT OR REPLACE INTO paper_entry_checks VALUES(?,?,?,?,?,?,?,?,?)',(int(record['id']),int(record['account_id']),str(record['symbol']),str(record['signal_date']),now.isoformat(),quote.get('source_time'),float(quote['last']),decision,'tech_core_v1'))

def collect(now,store):
 from aquant.cn_lab.store import CNLabStore
 from aquant.cn_lab.shared import CachedTHS
 from aquant.cn_lab.sources import fetch_quotes
 from aquant.cn_tushare import save_status
 from aquant.cn_intraday_inputs import minute_reference,quote_snapshot
 from aquant.research.worker import _dynamic_universe,_dynamic_fetcher
 from aquant.data.providers import infer_a_share_price_limits
 cache=CNLabStore();provider=CachedTHS(timeout=8)
 if now.date() not in set(provider.trading_days()):return None
 forced=set();priority=set()
 for name in account_names():
  account=store.account(name)
  if account:
   forced.update(store.positions(account.id));forced.update(str(r['symbol']) for r in store.planned_orders(account.id));priority.update(store.positions(account.id));priority.update(str(r['symbol']) for r in store.planned_orders(account.id))
 from aquant.cn_manager_execution import observation_symbols,native_observation_symbols
 native_scope=native_observation_symbols(store)
 forced.update(observation_symbols(store))
 day=now.date();previous=max(d for d in provider.trading_days() if d<day)
 from aquant.cn_repair_discovery import latest_candidates
 repair_rows=latest_candidates(previous);repair_symbols={r['symbol'] for r in repair_rows}
 # Only frozen orders and existing holdings need intraday execution reads.
 # The broader technology/defense candidate research belongs to post-close.
 with store._connect() as db:
  lookup={r['symbol']:dict(r) for r in db.execute('SELECT symbol,name,industry FROM paper_universe_rows ORDER BY trade_date')}
 for r in repair_rows:lookup[r['symbol']]=dict(lookup.get(r['symbol'],{}),**{k:r[k] for k in ['symbol','name','industry'] if r.get(k)})
 rows=[dict(lookup.get(symbol,{}),symbol=symbol) for symbol in sorted(forced)]
 entries=set();chosen=sorted(forced)
 store._repair_only_symbols=set(chosen)-set(native_scope)
 if not chosen:return {},{},entries,[]
 minute_result=minute_reference(chosen,now)
 # The bounded fallback is target-account opt-in through the shared deploy flag.
 if os.getenv('AQUANT_PAPER_TARGET_ENABLED','false').lower() in {'true','1','yes'} and os.getenv('AQUANT_CN_MINUTE_FALLBACK_ENABLED','true').lower() in {'true','1','yes'} and minute_result.get('status') in {'permission_denied','not_configured','unavailable'}:
  from aquant.cn_intraday_inputs import fallback_minutes
  fallback=fallback_minutes(sorted(priority),chosen,datetime.now(CN))
  minute_result['items'].extend(fallback['items']);minute_result['fallback_status']=fallback['status'];minute_result['fallback_source']=fallback['source'];minute_result['fallback_batches']=fallback['batches']
 save_status(minute_result)
 store._market_reference_status={k:minute_result.get(k) for k in ['status','fallback_status','fallback_source','source']}
 # Historic minute access is separately permissioned. Warm complete sessions
 # before executable quotes, retaining actual receive clocks and bounded cost.
 if os.getenv('AQUANT_PAPER_TARGET_ENABLED','false').lower() in {'true','1','yes'} and os.getenv('AQUANT_CN_MINUTE_HISTORY_ENABLED','true').lower() in {'true','1','yes'}:
  from aquant.cn_intraday_inputs import warm_minute_history
  history_symbols=sorted(priority)+[s for s in chosen if s not in priority]
  store._market_reference_status['history']=warm_minute_history(store,history_symbols,provider.trading_days(),datetime.now(CN))
 if os.getenv('AQUANT_PAPER_TARGET_ENABLED','false').lower() in {'true','1','yes'} and os.getenv('AQUANT_CN_EM_MINUTES_ENABLED','false').lower() in {'true','1','yes'}:
  from aquant.cn_em_minutes import collect as collect_em
  target=store.account('system-paper-target-scenario-2026q3')
  target_priority=set(store.positions(target.id))|{str(r['symbol']) for r in store.planned_orders(target.id)} if target else set()
  store._market_reference_status['eastmoney_validated']=collect_em(store,sorted(target_priority),chosen,provider.trading_days(),datetime.now(CN))
 minute_lookup={}
 for bar in minute_result.get("items",[]):
  if bar.get("fresh"):minute_lookup.setdefault(bar["symbol"],[]).append(bar)
 fetch=_dynamic_fetcher(rows);frames={};missing=[]
 def load(symbol):
  def history():
   f=fetch(symbol,(day-timedelta(days=430)).isoformat(),previous.isoformat())
   return json.loads(f.to_json(orient='records',date_format='iso'))
  hist=cache.cached('intraday-history:'+symbol+':'+previous.isoformat(),history,86400)['data']
  frame=pd.DataFrame(hist)
  if frame.empty:return symbol,None
  frame['trade_date']=pd.to_datetime(frame['trade_date'],errors='coerce');frame=frame[frame.trade_date.dt.date<day]
  frame.attrs['previous_trade_date']=previous;frame.attrs['industry']=str(lookup.get(symbol,{}).get('industry') or '')
  frame.attrs['repair_discovery_only']=symbol not in native_scope
  frame.attrs['repair_discovery_allowed']=symbol in repair_symbols
  bars=minute_lookup.get(symbol,[])
  if bars:
   frame.attrs['minute_reference_source']=bars[-1].get('source') or 'tushare_pro_rt_min'
   frame.attrs['minute_reference_time']=bars[-1]['source_time']
   frame.attrs['minute_reference_count']=len(bars)
  # rt_min can return just the latest minute; it is NOT cumulative session OHLCV.
  # The current execution bar is built below from the separately timed stock quote.
  return symbol,frame

 with ThreadPoolExecutor(max_workers=5) as pool:
  futures={pool.submit(load,s):s for s in chosen}
  for future in as_completed(futures):
   try:
    s,f=future.result()
    if f is not None:frames[s]=f
    else:missing.append(futures[future])
   except Exception:missing.append(futures[future])
 # Fetch executable prices last so history warmup cannot silently age them.
 quotes=quote_snapshot(chosen)
 from aquant.cn_market_recording import record_collected_inputs
 store._market_input_receipts=record_collected_inputs(store,quotes,minute_result,datetime.now(CN))
 for symbol,frame in frames.items():
  q=quotes.get(symbol,{});name=str(q.get('name') or lookup.get(symbol,{}).get('name') or '').upper()
  if pd.Timestamp(frame.iloc[-1]['trade_date']).date()<day:
   # Tencent stock field 6 is explicitly labelled lots by the source adapter.
   # Preserve the vendor cumulative volume; never project end-of-day volume.
   try:
    volume=float(q['volume_raw'])*100
    prices={k:float(q[k]) for k in ['open','high','low','last']}
    if q.get('volume_raw_unit')!='lot' or volume<=0 or not all(math.isfinite(v) and v>0 for v in prices.values()):continue
    part={'trade_date':pd.Timestamp(day),'open':prices['open'],'high':prices['high'],'low':prices['low'],'close':prices['last'],'volume':volume,'symbol':symbol}
    attrs=dict(frame.attrs);frame=pd.concat([frame,pd.DataFrame([part])],ignore_index=True);frame.attrs.update(attrs)
    frame.attrs['minute_source_time']=q['source_time'];frame.attrs['ohlcv_source']='tencent_cumulative_stock_quote_lots_to_shares'
    frames[symbol]=frame
   except (KeyError,TypeError,ValueError):continue
  limits=infer_a_share_price_limits(symbol,q.get('prev_close'),is_st=('ST' in name) if name else None,is_new_listing=False if len(frame)>=120 else None,reference_price_source='snapshot_prev_price')
  for key,value in limits.items():frame.loc[frame.index[-1],key]=value
  frame.loc[frame.index[-1],'is_suspended']=False if name and float(frame.iloc[-1]['volume'])>0 else None
 return frames,quotes,entries,missing

def account_names():
 names=[os.getenv('AQUANT_PAPER_ACCOUNT','system-paper-router-v2')]
 if os.getenv('AQUANT_PAPER_TARGET_ENABLED','false').lower() in {'true','1','yes'}:names.append('system-paper-target-scenario-2026q3')
 return list(dict.fromkeys(names))

@serialized_paper_run
def account_tick(*,account_name_override,now,store,frames,quotes,entries):
 return execute_tick(PaperTradingService(store,account_name=account_name_override),now,frames,quotes,entries)

def main():
 now=datetime.now(CN);hm=(now.hour,now.minute)
 result={'checked_at':now.isoformat(),'mode':'paper_only','intraday_enabled':os.getenv('AQUANT_PAPER_INTRADAY_ENABLED','false').lower()=='true','accounts':[]}
 if not ((9,31)<=hm<(11,30) or (13,1)<=hm<(15,0)):result['status']='outside_session'
 elif os.getenv('AQUANT_PAPER_INTRADAY_ENABLED','false').lower()!='true':result['status']='disabled'
 else:
  store=PaperTradingStore();inputs=collect(now,store)
  if inputs is None:result['status']='non_trading_day'
  else:
   frames,quotes,entries,missing=inputs
   current=datetime.now(CN)
   frames={s:f for s,f in frames.items() if s=='000300.SH' or f.attrs.get('minute_source_time') and 0<=(current-datetime.fromisoformat(f.attrs['minute_source_time'])).total_seconds()<=180}
   store._manager_input_issues={s:'history_unavailable' for s in missing if s!='000300.SH'}
   for s in set(inputs[0])-set(frames):
    if s!='000300.SH':store._manager_input_issues[s]='stale/future/invalid quote'
   for name in account_names():
    value=account_tick(account_name_override=name,now=datetime.now(CN),store=store,frames=frames,quotes=quotes,entries=entries)
    result['accounts'].append({'account':name,**value})
   result.update(status='completed',missing_symbols=sorted(store._manager_input_issues),minute_primary=getattr(store,'_market_reference_status',{}).get('fallback_source') or 'tushare_pro_rt_min',minute_reference_status=getattr(store,'_market_reference_status',{}),market_input_receipt_count=len(getattr(store,'_market_input_receipts',{})),minute_reference_fresh_symbols=sum(bool(f.attrs.get('minute_reference_time')) for f in frames.values()))
 path=Path('data/cn-intraday-status.json');path.parent.mkdir(exist_ok=True)
 temp=path.with_suffix('.next');temp.write_text(json.dumps(result,ensure_ascii=False));temp.replace(path)
 print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()


