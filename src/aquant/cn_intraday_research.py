"""Independent completed-minute research; never imports or writes trading orders."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json,math,sqlite3,os,re
CN=timezone(timedelta(hours=8));VERSION='minute-breakout-research-v1'
def session(now):return now.weekday()<5 and ((9,31)<=(now.hour,now.minute)<(11,30) or (13,1)<=(now.hour,now.minute)<(15,0))
def evaluate_closed_minutes(symbol,bars,benchmark,now):
 now=now.astimezone(CN);out=dict(symbol=symbol,strategy_id=VERSION,status='data_gap',research_only=True,orders_created=0,available_at=now.isoformat(),reasons=[])
 def stop(status,reason):out.update(status=status,reasons=[reason]);return out
 if not session(now):return stop('outside_session','非连续交易观察时段')
 cutoff=now.replace(second=0,microsecond=0);rows=[]
 try:
  for r in bars:
   t=datetime.fromisoformat(r['source_time']).astimezone(CN)
   if r.get('is_closed') is not True or t>=cutoff or t.date()!=now.date():continue
   if r.get('interval') not in ('1m','1MIN'):return stop('data_gap','分钟周期标签不匹配，不能混用其他周期')
   p={k:float(r[k]) for k in ['open','close','high','low','volume_shares','amount_cny']}
   if not all(math.isfinite(v) and v>0 for v in p.values()) or not p['low']<=min(p['open'],p['close'])<=max(p['open'],p['close'])<=p['high']:return stop('data_gap','分钟价格或量额资料无效')
   if not p['low']*.99<=p['amount_cny']/p['volume_shares']<=p['high']*1.01:return stop('data_gap','成交量与金额单位未通过交叉核验')
   rows.append(dict(p,time=t))
  rows.sort(key=lambda r:r['time'])
  if len({r['time'] for r in rows})!=len(rows) or len(rows)<21:return stop('data_gap','需要至少21根完整且不重复的当日分钟柱')
  tail=rows[-21:]
  if any((b['time']-a['time']).total_seconds()!=60 for a,b in zip(tail,tail[1:])):return stop('data_gap','最近21根分钟柱不连续，午休或缺失段不得拼接')
  last=tail[-1];age=(now-(last['time']+timedelta(minutes=1))).total_seconds()
  if not 0<=age<=90:return stop('data_gap','最新完整分钟柱已过期')
  bmap={datetime.fromisoformat(b['source_time']).astimezone(CN):float(b['close']) for b in benchmark if b.get('is_closed') is True}
  if any(bmap.get(r['time'],0)<=0 or not math.isfinite(bmap[r['time']]) for r in tail):return stop('data_gap','缺少同一时刻对齐的基准分钟行情')
  mean=sum(r['volume_shares'] for r in tail[:-1])/20;ratio=last['volume_shares']/mean
  vwap=sum(r['amount_cny'] for r in rows)/sum(r['volume_shares'] for r in rows)
  relative=last['close']/tail[0]['close']-bmap[last['time']]/bmap[tail[0]['time']]
  conditions=dict(breakout=last['close']>max(r['high'] for r in tail[:-1]),minute_volume=ratio>=1.5,above_vwap=last['close']>vwap,relative_strength=relative>=.003)
  out.update(signal_time=last['time'].isoformat(),expires_at=(last['time']+timedelta(minutes=6)).isoformat(),metrics=dict(volume_ratio_20_minutes=round(ratio,4),vwap=round(vwap,4),relative_return_20_minutes=round(relative,6)),conditions=conditions)
  return stop('candidate' if all(conditions.values()) else 'watch','完整分钟突破、同周期放量、VWAP与相对强度齐全；只观察，不下单' if all(conditions.values()) else '分钟入场条件尚未全部满足')
 except (KeyError,ValueError,TypeError,OverflowError,ZeroDivisionError):return stop('data_gap','分钟数据字段或时间无法核验')
def atomic(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.'+str(os.getpid())+'.next');tmp.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8');tmp.replace(path)
def run(data=Path('data'),now=None):
 now=now or datetime.now(CN);result=dict(checked_at=now.isoformat(),strategy_id=VERSION,research_only=True,orders_created=0,status='outside_session',items=[],source='eastmoney_public_completed_minutes',scope='独立分钟观察，最多8只轮转股票及沪深300；不改日线经理信号')
 if session(now):
  from aquant.cn_lab.shared import CachedTHS
  try:trading=now.date() in set(CachedTHS(timeout=6).trading_days())
  except Exception:trading=None
  if trading is not True:result['status']='non_trading_day' if trading is False else 'calendar_unverified'
  else:
   with closing(sqlite3.connect('file:'+str((data/'aquant.db').resolve())+'?mode=ro',uri=True,timeout=2)) as db:
    account=db.execute("SELECT id FROM paper_accounts WHERE name='system-paper-target-scenario-2026q3'").fetchone()
    pool=[]
    if account:
     pool=[r[0] for r in db.execute('SELECT symbol FROM research_watchlist ORDER BY created_at DESC LIMIT 40')]
     pool.extend(r[0] for r in db.execute('SELECT symbol FROM paper_universe_rows WHERE account_id=? AND trade_date=(SELECT max(trade_date) FROM paper_universe_rows WHERE account_id=?) AND eligible=1 ORDER BY selected DESC,rank LIMIT 50',(account[0],account[0])))
   pool=list(dict.fromkeys(s for s in pool if re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ',s)))[:60]
   offset=((now.hour*60+now.minute)//2*8)%max(len(pool),1);chosen=(pool+pool)[offset:offset+min(8,len(pool))]
   from aquant.cn_lab.sources import fetch_minutes
   def fetch(s):
    try:return s,fetch_minutes(s)
    except Exception as exc:return s,dict(bars=[],status='unavailable',error_type=type(exc).__name__)
   with ThreadPoolExecutor(max_workers=3) as workers:responses=dict(workers.map(fetch,chosen+['000300.SH']))
   benchmark=responses['000300.SH'].get('bars',[])
   result.update(status='completed' if chosen else 'no_symbols',items=[evaluate_closed_minutes(s,responses[s].get('bars',[]),benchmark,now) for s in chosen],source_health={s:r.get('status') for s,r in responses.items()},pool_size=len(pool))
   if chosen and all(x['status']=='data_gap' for x in result['items']):result['status']='data_unavailable'
   with closing(sqlite3.connect(str(data/'cn-intraday-research.sqlite3'),timeout=2)) as db:
    with db:
     db.execute('CREATE TABLE IF NOT EXISTS signals(strategy TEXT,symbol TEXT,bar_time TEXT,available_at TEXT,payload TEXT,PRIMARY KEY(strategy,symbol,bar_time))')
     for item in result['items']:
      if item['status']=='candidate':db.execute('INSERT OR IGNORE INTO signals VALUES(?,?,?,?,?)',(VERSION,item['symbol'],item['signal_time'],now.isoformat(),json.dumps(item,ensure_ascii=False)))
     db.execute('DELETE FROM signals WHERE available_at<?',((now-timedelta(days=20)).isoformat(),))
 atomic(data/'cn-intraday-research-status.json',result);return result
if __name__=='__main__':
 r=run();print(json.dumps({k:v for k,v in r.items() if k!='items'},ensure_ascii=False))
