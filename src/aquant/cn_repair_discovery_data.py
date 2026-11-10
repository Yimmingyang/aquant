"""Official daily cross-sections for independent repair discovery; no order access."""
import json,os,re,math
from datetime import datetime
from urllib.request import Request,build_opener

def query(api,params,fields):
 from aquant.cn_tushare import NoRedirect
 token=os.getenv('TUSHARE_TOKEN','').strip()
 if not token:raise ValueError('tushare_not_configured')
 body=dict(api_name=api,token=token,params=params,fields=fields)
 try:
  with build_opener(NoRedirect()).open(Request('https://api.tushare.pro',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=12) as r:raw=r.read(8000001)
  if len(raw)>8000000:raise ValueError('response_size_limit')
  data=json.loads(raw)
 except Exception:raise ValueError('official_daily_transport_unavailable') from None
 if data.get('code')!=0:raise ValueError('official_daily_permission_or_rate_limit')
 table=data.get('data') or {};names=table.get('fields') or []
 return [dict(zip(names,row)) for row in table.get('items') or []]

def fetch_pages(api,name,params,fields,page_size=6000):
 rows=[]
 for offset in range(0,60001,page_size):
  batch=api(name,dict(params,limit=page_size,offset=offset),fields)
  if not isinstance(batch,list):raise ValueError('official_daily_invalid_rows')
  rows.extend(batch)
  if len(batch)<page_size:return rows
 raise ValueError('official_daily_pagination_limit')

def eligible_metadata(rows):
 result={}
 for row in rows:
  symbol=str(row.get('ts_code') or row.get('symbol') or '');name=str(row.get('name') or '').strip()
  if not re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ',symbol):continue
  if not name or 'ST' in name.upper() or '退' in name:continue
  result[symbol]=dict(symbol=symbol,name=name,industry=str(row.get('industry') or ''),list_date=row.get('list_date'),source='tushare_official_daily_adjusted')
 return [result[s] for s in sorted(result)]

def day_text(value):
 s=str(value);return datetime.strptime(s,'%Y%m%d').date().isoformat() if len(s)==8 else datetime.fromisoformat(s).date().isoformat()

def adjusted_history(rows,as_of):
 rows=sorted([dict(r) for r in rows if day_text(r['trade_date'])<=as_of],key=lambda r:day_text(r['trade_date']))
 if not rows or day_text(rows[-1]['trade_date'])!=as_of:raise ValueError('latest_complete_daily_missing')
 if len({day_text(r['trade_date']) for r in rows})!=len(rows):raise ValueError('duplicate_daily_bar')
 try:
  anchor=float(rows[-1]['adj_factor']);result=[]
  if not math.isfinite(anchor) or anchor<=0:raise ValueError()
  for row in rows:
   factor=float(row['adj_factor']);ratio=factor/anchor
   if not math.isfinite(ratio) or ratio<=0:raise ValueError()
   prices={k:float(row[k])*ratio for k in ['open','high','low','close']};volume=float(row['vol'])*100
   if any(not math.isfinite(v) or v<=0 for v in [*prices.values(),volume]):raise ValueError()
   if prices['high']<max(prices.values()) or prices['low']>min(prices.values()):raise ValueError()
   result.append(dict(trade_date=day_text(row['trade_date']),**prices,volume=volume,complete=True))
  return result
 except (ValueError,TypeError,KeyError):raise ValueError('adjustment_or_ohlcv_unverified') from None

def calendar(now):
 from aquant.cn_lab.shared import CachedTHS
 days=sorted(set(d.isoformat() for d in CachedTHS(timeout=8).trading_days()))
 cap=now.date().isoformat();closed=(now.hour,now.minute)>=(15,20)
 days=[d for d in days if d<cap or (d==cap and closed)]
 if len(days)<70:raise ValueError('complete_trade_calendar_missing')
 return days[-90:]
