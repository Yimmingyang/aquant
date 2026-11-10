"""Independent public 5m volume history + cross-checked current 1m OHLC.

Historical 1m open=0 is never repaired. The historical denominator uses real
5m volumes for the identical 10m window. No OpenD, trades, synthetic ticks or
backdated availability. Raw responses are immutable receipts.
"""
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from statistics import median
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import json,math,sqlite3
CN=ZoneInfo('Asia/Shanghai');SOURCE='eastmoney_validated_5m'
def stamp(s):
 d=datetime.fromisoformat(str(s));return d.replace(tzinfo=CN) if d.tzinfo is None else d.astimezone(CN)
def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def schema(db):
 db.execute('CREATE TABLE IF NOT EXISTS cn_em_observations(id TEXT PRIMARY KEY,symbol TEXT NOT NULL,kind TEXT NOT NULL,event_time TEXT NOT NULL,received_at TEXT NOT NULL,payload TEXT NOT NULL)')
 db.execute('CREATE INDEX IF NOT EXISTS cn_em_lookup ON cn_em_observations(symbol,kind,event_time,received_at)')
 db.execute('CREATE TABLE IF NOT EXISTS cn_em_attempts(symbol TEXT NOT NULL,bucket TEXT NOT NULL,status TEXT NOT NULL,received_at TEXT NOT NULL,PRIMARY KEY(symbol,bucket))')
def ends(day):return [day.replace(hour=n//60,minute=n%60,second=0,microsecond=0) for n in list(range(575,691,5))+list(range(785,901,5))]
def parse(raw,kind,received):
 row=raw.split(',');t=stamp(row[0]);prices=[float(x) for x in row[1:5]];volume=float(row[5])*100;amount=float(row[6])
 if t.second or t.microsecond or t>received or not all(math.isfinite(x) and x>0 for x in prices) or not all(math.isfinite(x) and x>=0 for x in [volume,amount]):raise ValueError('invalid_values')
 op,close,high,low=prices
 if not low<=min(op,close)<=max(op,close)<=high or (volume==0 and amount!=0) or (volume>0 and not low*.98<=amount/volume<=high*1.02):raise ValueError('invalid_units_or_ohlc')
 if kind=='5m' and t not in ends(t):raise ValueError('non_session_bar')
 minute=t.hour*60+t.minute
 if kind=='1m' and not(571<=minute<=690 or 781<=minute<=900):raise ValueError('auction_or_lunch')
 return dict(time=t.isoformat(),open=op,close=close,high=high,low=low,volume_shares=volume,amount_cny=amount)
def record(db,symbol,payload,received,*,calendar):
 schema(db);received=stamp(received);calendar={str(x)[:10] for x in calendar};refs=[];rejected=0
 rawid=sha256(encode(dict(symbol=symbol,raw=payload)).encode()).hexdigest()
 db.execute('INSERT OR IGNORE INTO cn_em_observations VALUES(?,?,?,?,?,?)',(rawid,symbol,'raw',received.isoformat(),received.isoformat(),encode(payload)))
 for kind,key,field in [('5m','klines','klines'),('1m','trends','trends')]:
  for raw in ((payload.get(key) or {}).get('data') or {}).get(field,[]):
   try:
    row=parse(raw,kind,received)
    if row['time'][:10] not in calendar:raise ValueError('calendar_unverified')
    rid=sha256(encode(dict(symbol=symbol,kind=kind,row=row)).encode()).hexdigest()
    db.execute('INSERT OR IGNORE INTO cn_em_observations VALUES(?,?,?,?,?,?)',(rid,symbol,kind,row['time'],received.isoformat(),encode(row)));refs.append(rid)
   except (ValueError,TypeError,IndexError):rejected+=1
 return dict(receipts=sorted(set(refs)),rejected_rows=rejected,raw_receipt=rawid)
def context(store,symbol,now,quote=None):
 now=stamp(now);out=dict(weak=None,quality='insufficient',reason='recording_unavailable',baseline_sessions=0,closed_minute_count=0,vwap=None,minute_source=SOURCE,minute_source_status_label='东财分钟按闭合周期及量额交叉核验',history_status_label='历史5分钟量能基准待核验',availability=dict(quote=False,closed_minutes=False,vwap=False,historical_baseline=False),minute_period_semantics_verified=False)
 with store._connect() as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='cn_em_observations'").fetchone():return out
  records=db.execute("SELECT id,kind,event_time,received_at,payload FROM cn_em_observations WHERE symbol=? AND kind IN ('5m','1m') AND received_at<=? AND event_time<=? AND event_time>=? ORDER BY received_at,rowid",(symbol,now.isoformat(),now.isoformat(),(now-timedelta(days=70)).isoformat())).fetchall()
  if quote is None and db.execute("SELECT 1 FROM sqlite_master WHERE name='cn_market_observations'").fetchone():
   q=db.execute("SELECT payload FROM cn_market_observations WHERE symbol=? AND kind='quote' AND event_time<=? AND received_at<=? ORDER BY event_time DESC,received_at DESC LIMIT 1",(symbol,now.isoformat(),now.isoformat())).fetchone()
   if q:quote=json.loads(q[0])
 five={};one={}
 for rid,kind,event,received,body in records:
  row=json.loads(body);row.update(receipt_id=rid,received_at=received);t=stamp(event)
  (five if kind=='5m' else one)[t]=row
 days=sorted({t.date() for t in five if t.date()<now.date()},reverse=True)
 full=[d for d in days if all(t in five for t in ends(datetime.combine(d,datetime.min.time(),CN)))][:20]
 out['baseline_sessions']=len(full);out['availability']['historical_baseline']=len(full)>=5
 out['history_status_label']=f'东财历史5分钟量能基准：{len(full)}个完整交易日；未使用缺开盘价的历史1分钟形态'
 if five:
  latest=max(five);out.update(minute_source_time=latest.isoformat(),minute_received_at=five[latest]['received_at'])
 if len(full)<5:out['reason']='historical_baseline_insufficient';return out
 end=now.replace(minute=now.minute//5*5,second=0,microsecond=0)
 window=[end-timedelta(minutes=i) for i in range(9,-1,-1)]
 # Opening auction is included in the vendor's09:35 five-minute candle.
 # Skip this ambiguous down-minute comparison rather than invent auction OHLC.
 if end.hour==9 and end.minute<=40:out['reason']='em_auction_window';return out
 if end not in ends(end) or end-timedelta(minutes=5) not in ends(end):out['reason']='closed_window_incomplete';return out
 if not all(t in one for t in window) or end not in five or end-timedelta(minutes=5) not in five:out['reason']='closed_window_incomplete';return out
 for stop in [end-timedelta(minutes=5),end]:
  rows=[one[stop-timedelta(minutes=i)] for i in range(4,-1,-1)];k=five[stop]
  volume=sum(r['volume_shares'] for r in rows);amount=sum(r['amount_cny'] for r in rows)
  if abs(volume-k['volume_shares'])>100 or abs(amount-k['amount_cny'])>max(1,k['amount_cny']*.00001) or abs(rows[-1]['close']-k['close'])>.000001:
   out['reason']='em_crosscheck_failed';return out
 out['closed_minute_count']=10;out['availability']['closed_minutes']=True;out['minute_period_semantics_verified']=True
 prefix=[t for t in ends(end) if t<=end]
 if not all(t in five for t in prefix):out['reason']='vwap_unavailable';return out
 volume=sum(five[t]['volume_shares'] for t in prefix);amount=sum(five[t]['amount_cny'] for t in prefix)
 if volume<=0:out['reason']='vwap_unavailable';return out
 out['vwap']=amount/volume;out['availability']['vwap']=True
 baselines=[sum(five[t.replace(year=d.year,month=d.month,day=d.day)]['volume_shares'] for t in [end-timedelta(minutes=5),end]) for d in full]
 base=median(baselines)
 if base<=0:out['reason']='historical_baseline_zero';return out
 try:
  age=(now-stamp(quote['source_time'])).total_seconds();price=float(quote['last'])
  if not(0<=age<=90 and math.isfinite(price) and price>0):raise ValueError()
 except (TypeError,ValueError,KeyError):out['reason']='quote_stale_or_missing';return out
 out['availability']['quote']=True
 down=sum(one[t]['volume_shares'] for t in window if one[t]['close']<one[t]['open'])
 out.update(weak=bool(five[end]['close']<out['vwap'] and five[end-timedelta(minutes=5)]['close']<out['vwap'] and down/base>=1.5),quality='ok',reason='evaluated',down_volume_ratio=down/base,historical_same_window_median=base,minute_receipt_ids=[one[t]['receipt_id'] for t in window],history_receipt_ids=[five[t.replace(year=d.year,month=d.month,day=d.day)]['receipt_id'] for d in full for t in [end-timedelta(minutes=5),end]])
 return out
def fetch(symbol,now,history=True):
 from aquant.cn_lab.sources import _get,_secid,normalize_symbol,INDEXES
 symbol=normalize_symbol(symbol)
 if symbol in INDEXES or symbol.endswith('.BJ'):raise ValueError('stock_units_only')
 base='https://push2his.eastmoney.com/api/qt/stock/';sec=_secid(symbol)
 trends,_=_get(base+'trends2/get?'+urlencode(dict(secid=sec,fields1='f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11',fields2='f51,f52,f53,f54,f55,f56,f57,f58',ndays=5 if history else 1,iscr=0)))
 klines,_=_get(base+'kline/get?'+urlencode(dict(secid=sec,klt=5,fqt=0,fields1='f1,f2,f3,f4,f5,f6',fields2='f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61',beg=(now-timedelta(days=60)).strftime('%Y%m%d'),end=now.strftime('%Y%m%d'),lmt=2000 if history else 55)))
 if not (trends.get('data') and klines.get('data')):raise ValueError('empty_provider_response')
 return dict(trends=trends,klines=klines)
def collect(store,priority,remaining,calendar,now,provider=None):
 from aquant.cn_intraday_inputs import STOCK
 now=stamp(now);bucket=now.replace(minute=now.minute//5*5,second=0,microsecond=0).isoformat()
 priority=[s for s in dict.fromkeys(priority) if STOCK.fullmatch(s)];other=[s for s in dict.fromkeys(remaining) if STOCK.fullmatch(s) and s not in priority]
 offset=(now.hour*12+now.minute//5)*8%len(other) if other else 0
 wanted=priority+(other+other)[offset:offset+min(8,len(other))];claimed=[];seeded=set()
 with store._connect() as db:
  schema(db);db.commit();db.execute('BEGIN IMMEDIATE')
  for symbol in wanted:
   if db.execute("SELECT 1 FROM cn_em_attempts WHERE symbol=? AND bucket LIKE ? AND status='received' LIMIT 1",(symbol,now.date().isoformat()+'%')).fetchone():seeded.add(symbol)
   if db.execute('INSERT OR IGNORE INTO cn_em_attempts VALUES(?,?,?,?)',(symbol,bucket,'fetching',now.isoformat())).rowcount:claimed.append(symbol)
 result=dict(source=SOURCE,requests=len(claimed),failed=0,accepted_records=0)
 def call(s):
  try:return s,provider(s,now) if provider is not None else fetch(s,now,history=s not in seeded),None
  except Exception as exc:return s,None,type(exc).__name__
 with ThreadPoolExecutor(max_workers=5) as pool:responses=list(pool.map(call,claimed))
 for symbol,raw,error in responses:
  received=max(now,datetime.now(CN))
  with store._connect() as db:
   if raw is not None:
    db.execute('SAVEPOINT optional_em_record')
    try:
     proof=record(db,symbol,raw,received,calendar=calendar);result['accepted_records']+=len(proof['receipts'])
     if not proof['receipts']:raise ValueError('no_valid_records')
     db.execute('RELEASE optional_em_record')
    except (ValueError,TypeError,AttributeError,KeyError):
     db.execute('ROLLBACK TO optional_em_record');db.execute('RELEASE optional_em_record');error='invalid_response'
   if error:result['failed']+=1
   db.execute('UPDATE cn_em_attempts SET status=?,received_at=? WHERE symbol=? AND bucket=?',('received' if not error else error,received.isoformat(),symbol,bucket))
 return result
