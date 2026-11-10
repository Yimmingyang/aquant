"""Immutable, content-addressed input receipts; no orders, fills or inferred ticks.

Each observation is stored once. Snapshots reference observations so repeated full
minute responses do not multiply raw audit payloads. Receipt availability is the
actual receive time; replay never sees information arriving after its clock.
"""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
from statistics import median
import json,math
CN=ZoneInfo('Asia/Shanghai')
VERSION='cn-market-recording-v1'

def _json(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def _hash(value):return sha256(_json(value).encode()).hexdigest()
def _time(value):
 t=datetime.fromisoformat(str(value))
 if t.tzinfo is None:raise ValueError('Timezone required')
 return t.astimezone(CN)
def _number(value,positive=False):
 n=float(value)
 if not math.isfinite(n) or n<0 or (positive and n==0):raise ValueError('Invalid number')
 return n
def _session(t):
 m=t.hour*60+t.minute
 return 570<=m<690 or 780<=m<900

def ensure_schema(db):
 db.execute('CREATE TABLE IF NOT EXISTS cn_market_observations(receipt_id TEXT PRIMARY KEY,symbol TEXT NOT NULL,kind TEXT NOT NULL,event_time TEXT NOT NULL,received_at TEXT NOT NULL,source TEXT NOT NULL,price_coordinate TEXT NOT NULL,volume_unit TEXT NOT NULL,payload TEXT NOT NULL)')
 db.execute('CREATE INDEX IF NOT EXISTS cn_market_observation_lookup ON cn_market_observations(symbol,kind,event_time,received_at)')
 db.execute('CREATE INDEX IF NOT EXISTS cn_market_observation_clock ON cn_market_observations(symbol,event_time,received_at)')
 db.execute('CREATE TABLE IF NOT EXISTS cn_market_snapshots(snapshot_id TEXT PRIMARY KEY,symbol TEXT NOT NULL,event_time TEXT NOT NULL,received_at TEXT NOT NULL,source TEXT NOT NULL,price_coordinate TEXT NOT NULL,volume_unit TEXT NOT NULL,quote TEXT NOT NULL,closed_minutes TEXT NOT NULL,atr_receipt TEXT NOT NULL,quality TEXT NOT NULL,version TEXT NOT NULL)')
 db.execute('CREATE INDEX IF NOT EXISTS cn_market_snapshot_clock ON cn_market_snapshots(symbol,received_at DESC,event_time DESC)')

def record_snapshot(db,snapshot):
 """Write within caller transaction. Return durable reference; caller commits.

The snapshot_id is always computed locally, never trusted from external input.
Minute period boundaries must be explicit; ambiguous vendor labels are retained
as quality gaps by adapters rather than guessed here.
 """
 ensure_schema(db)
 s=dict(snapshot);symbol=str(s['symbol']);received=_time(s['received_at']);event=_time(s['event_time'])
 source=str(s['source']);coord=str(s.get('price_coordinate','unknown'));unit=str(s.get('volume_unit','unknown'))
 quality=dict(s.get('quality') or {});rejected=[]
 def observation(kind,row,event_time):
  row=dict(row);src=str(row.get('source') or source);at=_time(row.get('received_at') or received.isoformat())
  if at>received:raise ValueError('Observation received after snapshot')
  known=_time(row.get('known_at') or at.isoformat())
  if known>received:raise ValueError('Future availability')
  at=max(at,known)
  # Do not duplicate identical raw content just because it was polled again.
  row.pop('received_at',None)
  if kind=='minute':
   # First available clock is stored in the receipt column; repeated historical
   # downloads do not multiply unchanged price/volume content.
   for transient in ['fresh','source_age_seconds','checked_at','known_at']:row.pop(transient,None)
  payload=dict(source=src,price_coordinate=coord,volume_unit=unit,data=row)
  rid=_hash(dict(symbol=symbol,kind=kind,event_time=event_time,**payload))
  db.execute('INSERT OR IGNORE INTO cn_market_observations VALUES(?,?,?,?,?,?,?,?,?)',(rid,symbol,kind,event_time,at.isoformat(),src,coord,unit,_json(row)))
  return rid
 quote_ref=None;minute_refs=[];atr_ref=None
 q=s.get('quote')
 if q:
  try:
   qt=_time(q['source_time']);_number(q['last'],True)
   if qt>received:raise ValueError('Future quote')
   quote_ref=observation('quote',q,qt.isoformat())
  except (ValueError,TypeError,KeyError):rejected.append('invalid_quote')
 for row in s.get('closed_minutes') or []:
  try:
   start=_time(row['period_start']);end=_time(row['period_end'])
   if not row.get('is_closed') or end>received or end-start!=timedelta(minutes=1) or not _session(start) or end.date()!=start.date():raise ValueError('Unclosed/session minute')
   if unit!='shares' or coord=='unknown':raise ValueError('Unknown coordinate/units')
   prices={k:_number(row[k],True) for k in ('open','high','low','close')}
   if prices['low']>min(prices['open'],prices['close']) or prices['high']<max(prices['open'],prices['close']) or prices['low']>prices['high']:raise ValueError('OHLC')
   volume=_number(row['volume_shares']);amount=_number(row['amount_cny'])
   if (volume==0 and amount!=0) or (volume>0 and not prices['low']*.98<=amount/volume<=prices['high']*1.02):raise ValueError('Amount/share units inconsistent')
   minute_refs.append(observation('minute',row,end.isoformat()))
  except (ValueError,TypeError,KeyError):rejected.append('invalid_minute')
 atr=s.get('atr_receipt')
 if atr:
  # Official ATR verifier owns content validation; recorder preserves the exact
  # receipt and its known_at, including receipts before protection activation.
  try:
   available=_time(atr.get('known_at') or atr.get('available_at') or received.isoformat())
   if available>received:raise ValueError('Future ATR')
   atr_ref=observation('atr',atr,available.isoformat())
  except (ValueError,TypeError):rejected.append('invalid_atr_availability')
 if rejected:quality['rejected']={k:rejected.count(k) for k in set(rejected)}
 refs=dict(quote=quote_ref,closed_minutes=sorted(set(minute_refs)),atr_receipt=atr_ref)
 body=dict(symbol=symbol,event_time=event.isoformat(),received_at=received.isoformat(),source=source,price_coordinate=coord,volume_unit=unit,quality=quality,version=VERSION,**refs)
 sid=_hash(body)
 db.execute('INSERT OR IGNORE INTO cn_market_snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(sid,symbol,event.isoformat(),received.isoformat(),source,coord,unit,_json(quote_ref),_json(refs['closed_minutes']),_json(atr_ref),_json(quality),VERSION))
 return dict(snapshot_id=sid,**refs,quality=quality)

def _expected(day):
 return [day.replace(hour=m//60,minute=m%60,second=0,microsecond=0) for m in list(range(570,690))+list(range(780,900))]

def _build_recorded_context(store,symbol,now):
 """Read only. Unknown references never veto executable hard-risk decisions."""
 now=_time(now);out=dict(availability={'quote':False,'closed_minutes':False,'vwap':False,'historical_baseline':False,'fallback_reference_count':0,'fallback_reference_current_date':False},quality='insufficient',weak=None,vwap=None,baseline_sessions=0,closed_minute_count=0,minute_receipt_ids=[],missing_minutes=[],reason='recording_unavailable',version=VERSION,minute_source=None,minute_semantics=None,minute_period_semantics_verified=None,minute_source_time=None,minute_received_at=None,minute_source_status='not_recorded',minute_source_status_label='尚无已接收的分钟资料',primary_minute_source=None,primary_minute_status='not_recorded',minute_error_codes=[])
 with store._connect() as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='cn_market_observations'").fetchone():return out
  rows=db.execute('SELECT receipt_id,kind,event_time,received_at,source,price_coordinate,volume_unit,payload FROM cn_market_observations WHERE symbol=? AND received_at<=? AND event_time<=? AND event_time>=? ORDER BY received_at,event_time',(symbol,now.isoformat(),now.isoformat(),(now-timedelta(days=70)).isoformat())).fetchall()
  # Decision-only receipts may follow collection. Select the latest actual
  # minute-status receipt, rather than replacing it with absent metadata.
  status=db.execute("SELECT source,quality,received_at FROM cn_market_snapshots WHERE symbol=? AND received_at<=? AND event_time<=? AND json_extract(quality,'$.minute_status') IS NOT NULL ORDER BY received_at DESC,event_time DESC LIMIT 1",(symbol,now.isoformat(),now.isoformat())).fetchone()
  history_status=db.execute("SELECT quality,received_at FROM cn_market_snapshots WHERE symbol=? AND received_at<=? AND event_time<=? AND json_extract(quality,'$.history_status') IS NOT NULL ORDER BY received_at DESC,event_time DESC LIMIT 1",(symbol,now.isoformat(),now.isoformat())).fetchone()
 out.update(history_source='tushare_pro_stk_mins' if history_status else None,history_status='not_recorded',history_error_code=None,history_status_label='历史分钟尚未回填')
 if history_status:
  history_quality=json.loads(history_status[0]);hs=history_quality['history_status'];he=history_quality.get('history_error_code')
  out.update(history_status=hs,history_error_code=he,history_received_at=history_status[1],history_status_label={'ok':'历史分钟已回填，完整交易日另行校验','permission_denied':'历史分钟接口权限不足','empty':'历史分钟返回为空','unavailable':'历史分钟接口暂不可用','not_configured':'历史分钟接口未配置'}.get(hs,'历史分钟资料待核验')+('（'+str(he)+'）' if he is not None else ''))
 if status:
  source,quality,received=status;quality=json.loads(quality)
  out.update(primary_minute_source=quality.get('minute_source') or source,primary_minute_status=quality['minute_status'],minute_error_codes=quality.get('minute_error_codes') or [],minute_source=quality.get('fallback_source') or quality.get('minute_source') or source,minute_source_status=quality.get('fallback_status') or quality['minute_status'])
  out['minute_source_status_label']={'ok':'分钟资料已接收','partial':'分钟资料部分覆盖','stale':'分钟资料已过期','closed_snapshot':'收盘分钟快照','permission_denied':'分钟接口权限不足','unavailable':'分钟接口暂不可用','not_configured':'分钟接口未配置'}.get(out['minute_source_status'],'分钟资料待核验')
  if out['primary_minute_status']=='permission_denied':
   codes=','.join(str(code) for code in out['minute_error_codes'])
   out['minute_source_status_label']='主分钟接口权限不足'+('（'+codes+'）' if codes else '')+'；'+out['minute_source_status_label']
 quote=None;days={};latest_minute=None;fallback_refs={}
 for rid,kind,event,received,source,coord,unit,payload in rows:
  row=json.loads(payload)
  if kind=='minute':
   if latest_minute is None or (event,received)>latest_minute[:2]:latest_minute=(event,received,source,row)
   if row.get('period_semantics_verified') is False:fallback_refs[(source,row['period_start'])]=row
  if kind=='quote' and _time(event).date()==now.date():
   if quote is None or _time(event)>=_time(quote['source_time']):quote=dict(row,_coordinate=coord)
  if kind=='minute' and unit=='shares' and coord=='unadjusted' and row.get('period_semantics_verified') is not False:
   start=_time(row['period_start']);days.setdefault(start.date(),{})[start]=dict(row,_receipt=rid)
 if latest_minute:
  event,received,source,row=latest_minute
  out.update(minute_source=source,minute_semantics=row.get('bar_label_semantics') or 'explicit_period_boundaries',minute_period_semantics_verified=row.get('period_semantics_verified',True),minute_source_time=row.get('source_time') or event,minute_received_at=received)
  if _time(event).date()!=now.date() or (now-_time(event)).total_seconds()>180:
   out['minute_source_status']='stale';out['minute_source_status_label']+='；最近分钟资料已过期，截止'+str(out['minute_source_time'])
  if row.get('period_semantics_verified') is False:out['minute_source_status_label']+='；已录制备用分钟参考，周期标签待核验，量价判断保持未知'
 if fallback_refs:
  last_day=max(_time(row['period_start']).date() for row in fallback_refs.values())
  out['availability']['fallback_reference_count']=sum(_time(row['period_start']).date()==last_day for row in fallback_refs.values())
  out['availability']['fallback_reference_current_date']=last_day==now.date()
 if quote:
  age=(now-_time(quote['source_time'])).total_seconds()
  out['availability']['quote']=0<=age<=90
  try:
   vwap=_number(quote['amount_cny'],True)/_number(quote['volume_shares'],True)
   low=_number(quote['low'],True);high=_number(quote['high'],True)
   if not low<=vwap<=high or quote['_coordinate']!='unadjusted' or not out['availability']['quote']:raise ValueError('Inconsistent cumulative VWAP')
   out['vwap']=vwap;out['availability']['vwap']=True
  except (ValueError,TypeError,KeyError,ZeroDivisionError):pass
 today=days.get(now.date(),{});out['closed_minute_count']=len(today)
 complete_days=[day for day,minutes in days.items() if day<now.date() and all(t in minutes for t in _expected(now.replace(year=day.year,month=day.month,day=day.day)))]
 out['baseline_sessions']=min(20,len(complete_days));out['availability']['historical_baseline']=len(complete_days)>=5
 end=now.replace(minute=now.minute//5*5,second=0,microsecond=0)
 expected=[end-timedelta(minutes=i) for i in range(10,0,-1)]
 out['missing_minutes']=[t.isoformat() for t in expected if _session(t) and t not in today]
 if len([t for t in expected if _session(t)])!=10 or any(t not in today for t in expected):out['reason']='closed_window_incomplete';return out
 window=[today[t] for t in expected];out['availability']['closed_minutes']=True;out['minute_receipt_ids']=[b['_receipt'] for b in window]
 # Without a trustworthy cumulative quote, derive VWAP only from a complete
 # continuous session prefix. Missing bars are never filled with zero volume.
 if out['vwap'] is None:
  prefix=[t for t in _expected(now) if t<end]
  if all(t in today for t in prefix):
   volume=sum(float(today[t]['volume_shares']) for t in prefix)
   if volume>0:
    out['vwap']=sum(float(today[t]['amount_cny']) for t in prefix)/volume;out['availability']['vwap']=True
 history=[]
 for day,minutes in sorted(days.items(),reverse=True):
  if day>=now.date():continue
  full=_expected(now.replace(year=day.year,month=day.month,day=day.day))
  if not all(t in minutes for t in full):continue
  same=[t.replace(year=day.year,month=day.month,day=day.day) for t in expected]
  history.append(sum(float(minutes[t]['volume_shares']) for t in same))
  if len(history)==20:break
 out['baseline_sessions']=len(history)
 if len(history)<5:out['reason']='historical_baseline_insufficient';return out
 baseline=median(history);out['historical_same_window_median']=baseline
 if baseline<=0:out['reason']='historical_baseline_zero';return out
 out['availability']['historical_baseline']=True
 if out['vwap'] is None:out['reason']='vwap_unavailable';return out
 if not out['availability']['quote']:out['reason']='quote_stale_or_missing';return out
 down=sum(float(b['volume_shares']) for b in window if float(b['close'])<float(b['open']))
 ratio=down/baseline
 out.update(weak=bool(float(window[4]['close'])<out['vwap'] and float(window[9]['close'])<out['vwap'] and ratio>=1.5),down_volume_ratio=ratio,quality='ok',reason='evaluated')
 return out


def build_intraday_context(store,symbol,now):
 """An independently verified feed may fill an unknown signal, never veto risk."""
 base=_build_recorded_context(store,symbol,now)
 import os
 if os.getenv('AQUANT_CN_EM_MINUTES_ENABLED','false').lower() not in {'true','1','yes'} or type(base.get('weak')) is bool:return base
 from aquant.cn_em_minutes import context
 try:extra=context(store,symbol,now)
 except sqlite3.Error:return base
 if extra.get('weak') is not None or extra['baseline_sessions']>base.get('baseline_sessions',0):
  result=dict(base,**extra)
  result['availability']=dict(base.get('availability',{}),**extra['availability'])
  return result
 return base


def record_collected_inputs(store,quotes,minute_result,now):
 """Persist all collected symbols, including failed references and quote-only.

This runs before history filtering and before any decision. Failure propagates:
callers may not claim a durable input receipt when storage did not commit.
 """
 now=_time(now);by_symbol={}
 for bar in minute_result.get('items',[]):by_symbol.setdefault(bar['symbol'],[]).append(bar)
 symbols=set(quotes)|set(by_symbol)|set(minute_result.get('requested_symbols') or [])
 refs={}
 with store._connect() as db:
  for symbol in sorted(symbols):
   q=dict(quotes.get(symbol) or {})
   # Tencent stock adapter explicitly labels raw volume as lots; never guess
   # amount units or derive cash turnover from price times volume.
   if q.get('volume_raw_unit')=='lot' and q.get('volume_shares') is None:
    try:q['volume_shares']=_number(q['volume_raw'])*100
    except (ValueError,KeyError,TypeError):pass
   stamps=[q.get('received_at')]+[b.get('received_at') for b in by_symbol.get(symbol,[])]
   received=max([now]+[_time(t) for t in stamps if t])
   error_codes={b['error_code'] for b in minute_result.get('batches',[]) if b.get('error_code') is not None and (not b.get('symbols') or symbol in b['symbols'])}
   if minute_result.get('error_code') is not None:error_codes.add(minute_result['error_code'])
   fallback_batch=next((b for b in minute_result.get('fallback_batches',[]) if b.get('symbol')==symbol),None)
   has_fallback=bool(fallback_batch) or any(b.get('source')==minute_result.get('fallback_source') for b in by_symbol.get(symbol,[]) if minute_result.get('fallback_source'))
   quality=dict(minute_source=minute_result.get('source'),minute_status=minute_result.get('status'),minute_error_codes=sorted(error_codes,key=str),fallback_source=minute_result.get('fallback_source') if has_fallback else None,fallback_status=(fallback_batch.get('status') if fallback_batch else minute_result.get('fallback_status')) if has_fallback else None,quote_status='received' if q else 'missing',scope='all_collected_symbols_before_history_filter')
   refs[symbol]=record_snapshot(db,dict(symbol=symbol,event_time=(q.get('source_time') or now.isoformat()),received_at=received.isoformat(),source=minute_result.get('source') or 'collected_market_inputs',price_coordinate='unadjusted',volume_unit='shares',quote=q or None,closed_minutes=by_symbol.get(symbol,[]),atr_receipt=None,quality=quality))
 return refs



