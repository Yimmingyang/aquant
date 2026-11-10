"""Stock-only reference batches and source-timed executable quotes."""
from datetime import datetime
from zoneinfo import ZoneInfo
import re
CN=ZoneInfo('Asia/Shanghai')
STOCK=re.compile(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ')
def chunks(symbols,size=60):
 symbols=list(dict.fromkeys(symbols));return [symbols[i:i+size] for i in range(0,len(symbols),size)]
def minute_reference(symbols,now,provider=None):
 if provider is None:
  from aquant.cn_tushare import fetch_rt_minutes
  provider=fetch_rt_minutes
 stocks=[s for s in dict.fromkeys(symbols) if STOCK.fullmatch(s)]
 result=dict(source='tushare_pro_rt_min',checked_at=now.isoformat(),status='not_requested',coverage='latest_minute_snapshot_only',items=[],requested_symbols=stocks,batches=[],execution_quote=False)
 responses=[]
 def fetch(batch):
  try:r=provider(batch,now=now)
  except Exception as exc:r=dict(status='unavailable',items=[],error_type=type(exc).__name__)
  result['batches'].append(dict(symbols=batch,**{k:r.get(k) for k in ['status','error_code','error_type','row_limit_reached'] if k in r}))
  # rt_min has no offset. Bisect capped batches, bounded by one request per
  # symbol; never silently treat a truncated response as complete coverage.
  if r.get('row_limit_reached') and len(batch)>1:
   middle=len(batch)//2;fetch(batch[:middle]);fetch(batch[middle:]);return
  responses.append(r)
 for batch in chunks(stocks):fetch(batch)
 if responses:
  statuses={r.get('status','unavailable') for r in responses}
  result['status']=next(iter(statuses)) if len(statuses)==1 else 'partial' if any(r.get('items') for r in responses) else 'permission_denied' if 'permission_denied' in statuses else 'unavailable'
  items={}
  for response in responses:
   for row in response.get('items',[]):items[(row.get('symbol'),row.get('source_time'))]=row
  result['items']=list(items.values())
  for k in ['frequency','volume_unit','amount_unit','latency_guarantee']:
   if k in responses[0]:result[k]=responses[0][k]
  stamps=[r.get('source_time') for r in responses if r.get('source_time')]
  if stamps:result['source_time']=min(stamps)
 return result

def quote_snapshot(symbols,provider=None):
 if provider is None:
  from aquant.cn_lab.sources import fetch_quotes
  provider=fetch_quotes
 result={}
 for batch in chunks(symbols):
  try:response=provider(batch)
  except Exception:response={'items':[]}
  received=datetime.now(CN).isoformat();wanted=set(batch)
  for row in response.get('items',[]):
   if row.get('symbol') in wanted:result[row['symbol']]=dict(row,received_at=received,source=row.get('source') or response.get('source') or 'unknown_quote')
 return result

def fallback_minutes(priority_symbols,remaining_symbols,now,provider=None,max_remaining=8):
 """Genuine vendor minutes only, bounded candidates and all held/pending.

Completion is conservatively label+one minute, retaining vendor semantics.
The reference is flagged separately from rt_min and never becomes a Tick.
 """
 from concurrent.futures import ThreadPoolExecutor
 from datetime import timedelta
 if provider is None:
  from aquant.cn_lab.sources import fetch_minutes
  provider=fetch_minutes
 priority=[s for s in dict.fromkeys(priority_symbols) if STOCK.fullmatch(s)]
 remaining=[s for s in dict.fromkeys(remaining_symbols) if STOCK.fullmatch(s) and s not in priority]
 offset=(now.hour*60+now.minute)*max_remaining%len(remaining) if remaining else 0
 selected=priority+(remaining+remaining)[offset:offset+min(max_remaining,len(remaining))]
 def fetch(symbol):
  try:r=provider(symbol)
  except Exception as exc:r=dict(status='unavailable',bars=[],error_type=type(exc).__name__)
  received=datetime.now(CN).isoformat();items=[]
  for raw in r.get('bars',[]):
   row=dict(raw);row['symbol']=symbol;row['source']='eastmoney_public_minutes';row['received_at']=received
   try:
    label=datetime.fromisoformat(row['source_time'])
    if label.tzinfo is None:continue
    row['period_start']=label.isoformat();row['period_end']=(label+timedelta(minutes=1)).isoformat()
    row['is_closed']=bool(row.get('is_closed')) and label+timedelta(minutes=1)<=now
    row['fresh']=label.date()==now.date() and 0<=(now-label).total_seconds()<=180
    # Conservative label intervals are retained but excluded from the strict
    # closed-five-minute signal unless semantics have been independently fixed.
    row['period_semantics_verified']=False
   except (KeyError,ValueError,TypeError):continue
   items.append(row)
  return dict(symbol=symbol,status=r.get('status'),source='eastmoney_public_minutes',received_at=received,items=items,error_type=r.get('error_type'))
 with ThreadPoolExecutor(max_workers=5) as pool:responses=list(pool.map(fetch,selected))
 return dict(source='eastmoney_public_minutes',requested_symbols=selected,items=[b for r in responses for b in r['items']],batches=[{k:v for k,v in r.items() if k!='items'} for r in responses],status='partial' if any(r['items'] for r in responses) else 'unavailable',volume_unit='shares',amount_unit='CNY',execution_quote=False)

def warm_minute_history(store,symbols,trading_days,now,provider=None,*,target_sessions=20,max_requests=4,max_daily_requests=24):
 """Bounded daily warmup from the supplied actual exchange calendar.

No backdating: historic prices become known only at the actual HTTP receive
clock. At most one bounded request per symbol/day; permission failures block
further history requests for that calendar day, without changing rt_min status.
 """
 from datetime import date,timedelta
 import json
 from aquant.cn_market_recording import ensure_schema,record_snapshot,_time,_expected
 if provider is None:
  from aquant.cn_tushare import fetch_history_minutes
  provider=fetch_history_minutes
 now=_time(now);target_sessions=min(20,max(5,int(target_sessions)))
 days=sorted({d.date() if isinstance(d,datetime) else date.fromisoformat(str(d)) for d in trading_days if (d.date() if isinstance(d,datetime) else date.fromisoformat(str(d)))<now.date()},reverse=True)[:target_sessions]
 symbols=[s for s in dict.fromkeys(symbols) if STOCK.fullmatch(s)]
 result=dict(source='tushare_pro_stk_mins',status='not_requested',requests=0,complete_sessions=0,batches=[],target_sessions=target_sessions,minimum_sessions=5,requested_trade_dates=[d.isoformat() for d in days])
 with store._connect() as db:
  ensure_schema(db)
  db.execute('CREATE TABLE IF NOT EXISTS cn_minute_history_sessions(symbol TEXT NOT NULL,trade_date TEXT NOT NULL,status TEXT NOT NULL,received_at TEXT NOT NULL,PRIMARY KEY(symbol,trade_date))')
  db.execute('CREATE TABLE IF NOT EXISTS cn_minute_history_attempts(symbol TEXT NOT NULL,request_day TEXT NOT NULL,received_at TEXT NOT NULL,status TEXT NOT NULL,error_code INTEGER,request_start TEXT NOT NULL,request_end TEXT NOT NULL,PRIMARY KEY(symbol,request_day))')
  db.commit()
  attempts=db.execute('SELECT symbol,status FROM cn_minute_history_attempts WHERE request_day=?',(now.date().isoformat(),)).fetchall()
  attempted={r[0] for r in attempts};blocked_status=next((r[1] for r in attempts if r[1] in ['permission_denied','not_configured']),None);blocked=bool(blocked_status)
  budget=max(0,min(int(max_requests),int(max_daily_requests)-len(attempts)))
  for symbol in symbols:
   complete={date.fromisoformat(r[0]) for r in db.execute("SELECT trade_date FROM cn_minute_history_sessions WHERE symbol=? AND status='complete' AND received_at<=?",(symbol,now.isoformat()))}
   result['complete_sessions']+=len(complete&set(days))
   missing=[d for d in days if d not in complete]
   if not missing or symbol in attempted or blocked or result['requests']>=budget:continue
   start=datetime.combine(min(missing),datetime.min.time(),CN).replace(hour=9,minute=30)
   end=datetime.combine(max(missing),datetime.min.time(),CN).replace(hour=15)
   # Claim the daily request before HTTP, releasing the writer lock while the
   # provider responds. Concurrent/restarted runs cannot repeat the same call.
   db.commit();db.execute('BEGIN IMMEDIATE')
   daily=db.execute('SELECT status FROM cn_minute_history_attempts WHERE request_day=?',(now.date().isoformat(),)).fetchall()
   if len(daily)>=max_daily_requests or any(x[0] in ['permission_denied','not_configured'] for x in daily):db.commit();break
   claimed=db.execute('INSERT OR IGNORE INTO cn_minute_history_attempts VALUES(?,?,?,?,?,?,?)',(symbol,now.date().isoformat(),now.isoformat(),'fetching',None,start.isoformat(),end.isoformat())).rowcount
   db.commit()
   if not claimed:continue
   try:r=provider(symbol,start,end,now=now)
   except Exception as exc:r=dict(status='unavailable',items=[],error_type=type(exc).__name__,received_at=datetime.now(CN).isoformat())
   received=max(now,_time(r.get('received_at') or datetime.now(CN).isoformat()));status=r.get('status','unavailable')
   result['requests']+=1
   db.execute('UPDATE cn_minute_history_attempts SET received_at=?,status=?,error_code=? WHERE symbol=? AND request_day=?',(received.isoformat(),status,r.get('error_code'),symbol,now.date().isoformat()))
   result['batches'].append(dict(symbol=symbol,status=status,error_code=r.get('error_code'),error_type=r.get('error_type'),received_at=received.isoformat(),start=start.isoformat(),end=end.isoformat()))
   grouped={}
   for row in r.get('items',[]):
    try:
     stamp=_time(row['period_start']);day=stamp.date()
     if row.get('symbol')!=symbol or day not in missing:continue
     grouped.setdefault(day,[]).append(dict(row,received_at=received.isoformat(),known_at=received.isoformat()))
    except (KeyError,ValueError,TypeError):continue
   for day in missing:
    rows=grouped.get(day,[]);stamp=datetime.combine(day,datetime.min.time(),CN)
    receipt=record_snapshot(db,dict(symbol=symbol,event_time=stamp.replace(hour=15).isoformat(),received_at=received.isoformat(),source='tushare_pro_stk_mins',price_coordinate='unadjusted',volume_unit='shares',quote=None,closed_minutes=rows,atr_receipt=None,quality=dict(history_status=status,history_error_code=r.get('error_code'),history_trade_date=day.isoformat())))
    accepted=set(receipt['closed_minutes']);starts={_time(b['period_start']) for b in rows if b.get('period_semantics_verified') is True}
    # Exactly240 accepted normalized records and explicit verified periods.
    complete_day=len(accepted)==240 and set(_expected(stamp))==starts
    day_status='complete' if complete_day else 'partial' if accepted else status if status!='ok' else 'empty'
    db.execute('INSERT INTO cn_minute_history_sessions VALUES(?,?,?,?) ON CONFLICT(symbol,trade_date) DO UPDATE SET status=excluded.status,received_at=excluded.received_at',(symbol,day.isoformat(),day_status,received.isoformat()))
    if complete_day:result['complete_sessions']+=1
   if status in ['permission_denied','not_configured']:blocked=True;blocked_status=status
  if result['batches']:result['status']=blocked_status if blocked else 'ok' if result['complete_sessions']>=5 else 'partial'
  elif blocked:result['status']=blocked_status
  elif result['complete_sessions']>=5:result['status']='cached'
 return result
