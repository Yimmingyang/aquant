"""Tushare latest-minute observations. Never masquerade as tick quotes or a full session."""
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
import json,os,re,math
CN=ZoneInfo('Asia/Shanghai')
FREQUENCIES={str(n)+'m':str(n)+'MIN' for n in [1,5,15,30,60]}
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None

def validate(symbols,frequency):
 if not 1<=len(symbols)<=60 or frequency not in FREQUENCIES.values():raise ValueError('Invalid minute batch or interval')
 if any(not re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ',str(s)) for s in symbols):raise ValueError('Expected mainland equity symbols')

def parse_minutes(payload,symbols,now,frequency):
 validate(symbols,frequency);now=now.astimezone(CN)
 result={'source':'tushare_pro_rt_min','checked_at':now.isoformat(),'received_at':now.isoformat(),'status':'unavailable','frequency':frequency,'coverage':'latest_minute_snapshot_only','volume_unit':'shares','amount_unit':'CNY','latency_guarantee':None,'items':[],'requested_symbols':symbols,'execution_quote':False}
 if payload.get('code')!=0:
  result.update(status='permission_denied' if payload.get('code') in [40203,2002] else 'upstream_error',error_code=payload.get('code'));return result
 data=payload.get('data') or {};fields=data.get('fields') or [];items={}
 for values in (data.get('items') or []):
  row=dict(zip(fields,values));symbol=str(row.get('ts_code') or '')
  if symbol not in symbols:continue
  try:
   stamp=datetime.fromisoformat(str(row['time']));stamp=stamp.replace(tzinfo=CN) if stamp.tzinfo is None else stamp.astimezone(CN)
   prices={k:float(row[k]) for k in ['open','close','high','low']};volume=float(row['vol']);amount=float(row['amount'])
   if not all(math.isfinite(v) and v>0 for v in prices.values()) or not all(math.isfinite(v) and v>=0 for v in [volume,amount]):continue
   if prices['high']<max(prices['open'],prices['close'],prices['low']) or prices['low']>min(prices['open'],prices['close'],prices['high']):continue
   age=(now-stamp).total_seconds()
   if age<0:continue
  except (KeyError,ValueError,TypeError):continue
  bar=dict(symbol=symbol,date=stamp.isoformat(),source_time=stamp.isoformat(),volume=volume,volume_shares=volume,amount=amount,amount_cny=amount,interval=frequency,is_closed=stamp<=now,period_start=(stamp-timedelta(minutes=int(frequency[:-3]))).isoformat(),period_end=stamp.isoformat(),bar_label_semantics='period_end',received_at=now.isoformat(),source='tushare_pro_rt_min',source_age_seconds=round(age,3),fresh=stamp.date()==now.date() and age<=180,**prices)
  items[(symbol,stamp.isoformat())]=bar
 result['row_limit_reached']=len(data.get('items') or [])>=1000
 result['items']=sorted(items.values(),key=lambda b:(b['symbol'],b['source_time']))
 if result['items']:
  stamps=[b['source_time'] for b in result['items']];result['source_time']=min(stamps)
  in_session=(9,30)<=(now.hour,now.minute)<=(11,30) or (13,0)<=(now.hour,now.minute)<=(15,0)
  result['status']='ok' if all(b['fresh'] for b in result['items']) else 'closed_snapshot' if not in_session and all(datetime.fromisoformat(b['source_time']).date()==now.date() for b in result['items']) else 'stale'
  if len({b['symbol'] for b in result['items']})<len(set(symbols)):result['missing_symbols']=sorted(set(symbols)-{b['symbol'] for b in result['items']})
 return result

def fetch_rt_minutes(symbols,now=None,frequency='1MIN'):
 symbols=list(dict.fromkeys(symbols));validate(symbols,frequency);now=now or datetime.now(CN)
 if not os.getenv('TUSHARE_TOKEN','').strip():return dict(parse_minutes({'code':-1},symbols,now,frequency),status='not_configured')
 try:
  body={'api_name':'rt_min','token':os.environ['TUSHARE_TOKEN'],'params':{'ts_code':','.join(symbols),'freq':frequency},'fields':'ts_code,time,open,close,high,low,vol,amount'}
  request=Request('https://api.tushare.pro',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
  with build_opener(NoRedirect()).open(request,timeout=8) as response:raw=response.read(1000001)
  if len(raw)>1000000:raise ValueError('Response too large')
  return parse_minutes(json.loads(raw),symbols,datetime.now(CN),frequency)
 except Exception as exc:
  return dict(parse_minutes({'code':-1},symbols,now,frequency),status='unavailable',error_type=type(exc).__name__)

def save_status(result,path=Path('data/cn-tushare-status.json')):
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.'+str(os.getpid())+'.next');tmp.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8');tmp.replace(path)

if __name__=='__main__':
 from aquant.paper_trading import PaperTradingStore
 from aquant.cn_intraday import account_names
 store=PaperTradingStore();symbols=set()
 for name in account_names():
  account=store.account(name)
  if account:symbols.update(store.positions(account.id));symbols.update(r['symbol'] for r in store.planned_orders(account.id))
 result=fetch_rt_minutes(sorted(symbols)[:55] or ['600693.SH']);save_status(result)
 print(json.dumps({k:v for k,v in result.items() if k not in ['items','requested_symbols']},ensure_ascii=False))


def parse_history_minutes(payload,symbol,received_at):
 """stk_mins doc370: shares/CNY; end labels include 09:30 auction.

The published 09:31..11:30 and13:01..15:00 sequence defines continuous
period ends. Auction labels09:30/13:00 are excluded, never shifted into bars.
 """
 validate([symbol],'1MIN');received_at=received_at.astimezone(CN)
 mapped=[];excluded=0
 data=payload.get('data') or {};fields=data.get('fields') or []
 for values in data.get('items') or []:
  row=dict(zip(fields,values))
  try:
   stamp=datetime.fromisoformat(str(row['trade_time']));stamp=stamp.replace(tzinfo=CN) if stamp.tzinfo is None else stamp.astimezone(CN)
   if (stamp.hour,stamp.minute) in [(9,30),(13,0)]:excluded+=1;continue
   m=stamp.hour*60+stamp.minute
   if not(571<=m<=690 or 781<=m<=900) or stamp.second or stamp.microsecond:continue
   mapped.append([row.get('ts_code'),stamp.isoformat()]+[row[k] for k in ['open','close','high','low','vol','amount']])
  except (KeyError,ValueError,TypeError):continue
 converted=dict(code=payload.get('code'),data=dict(fields=['ts_code','time','open','close','high','low','vol','amount'],items=mapped))
 result=parse_minutes(converted,[symbol],received_at,'1MIN')
 result.update(source='tushare_pro_stk_mins',coverage='requested_historical_sessions',excluded_auction_rows=excluded,row_limit_reached=len(data.get('items') or [])>=8000)
 if payload.get('code')==0:result['status']='ok' if result['items'] else 'empty'
 for bar in result['items']:
  bar.update(source='tushare_pro_stk_mins',known_at=received_at.isoformat(),received_at=received_at.isoformat(),period_semantics_verified=True,period_semantics_evidence='tushare_doc370_published_session_end_labels')
 return result

def fetch_history_minutes(symbol,start,end,now=None):
 """One bounded request, no implicit credential/permission retries."""
 validate([symbol],'1MIN');now=now or datetime.now(CN)
 empty=dict(parse_history_minutes({'code':-1},symbol,now),status='unavailable')
 if not os.getenv('TUSHARE_TOKEN','').strip():return dict(empty,status='not_configured')
 if start.tzinfo is None or end.tzinfo is None or end<start or (end-start).days>120:raise ValueError('Invalid bounded history range')
 try:
  body=dict(api_name='stk_mins',token=os.environ['TUSHARE_TOKEN'],params=dict(ts_code=symbol,freq='1min',start_date=start.astimezone(CN).strftime('%Y-%m-%d %H:%M:%S'),end_date=end.astimezone(CN).strftime('%Y-%m-%d %H:%M:%S')),fields='ts_code,trade_time,open,high,low,close,vol,amount')
  request=Request('https://api.tushare.pro',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
  with build_opener(NoRedirect()).open(request,timeout=8) as response:raw=response.read(4000001)
  if len(raw)>4000000:raise ValueError('Historical response too large')
  return parse_history_minutes(json.loads(raw),symbol,datetime.now(CN))
 except Exception as exc:return dict(empty,error_type=type(exc).__name__,received_at=datetime.now(CN).isoformat())
