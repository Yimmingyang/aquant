"""Small, explicit paper-entry policy. No predictive return or hedge guarantee."""
import math
import os
from datetime import date
VERSION='tech_core_v1'
LIMITS={'technology':.30,'defense':.10}
TECH=('半导体','元器件','电子','软件','通信','计算机','互联网','IT设备','光学','光电','电气设备','专用机械','专用设备','自动化','机器人')
DEFENSE=('水力发电','火力发电','电力','供气','水务','煤炭','石油','黄金')

def enabled():return os.getenv('AQUANT_CN_POLICY','')==VERSION

def sleeve(industry):
 label=str(industry or '').strip()
 if any(k in label for k in TECH):return 'technology'
 if any(k in label for k in DEFENSE):return 'defense'
 return None

def entry_rejection(record,price,previous_date=None):
 try:
  p=float(price);requested=float(record['requested_price'] or 0);stop=float(record['stop_loss_price'] or 0);take=float(record['take_profit_price'] or 0)
 except (KeyError,TypeError,ValueError):return 'entry_missing_frozen_risk'
 if not all(math.isfinite(v) and v>0 for v in [p,requested,stop,take]) or not stop<requested<take:return 'entry_missing_frozen_risk'
 if p<=stop:return 'entry_below_frozen_stop'
 if p>=take:return 'entry_above_frozen_take'
 if p>requested*1.03:return 'entry_chase_limit'
 if previous_date is not None:
  try:signal=date.fromisoformat(str(record['signal_date']))
  except (ValueError,KeyError,TypeError):return 'entry_signal_date_unknown'
  if signal!=previous_date:return 'entry_signal_expired'
 return None

def diversified_rows(rows,limit,as_of):
 """Snapshot strength is a shortlist only; completed daily rules decide entries."""
 result=[]
 for bucket,slots in [('technology',limit-limit//5),('defense',limit//5)]:
  pool=[r for r in rows if sleeve(r.get('industry'))==bucket]
  def change(r):
   previous=float(r.get('previous_close') or 0);last=float(r.get('last_price') or 0)
   return last/previous-1 if previous>0 and last>0 else -999
  pool.sort(key=lambda r:(-change(r),str(r['symbol'])))
  groups={}
  for r in pool:groups.setdefault(r['industry'],[]).append(r)
  chosen=[]
  # Round robin sectors prevents a single hot sector consuming the history budget.
  while groups and len(chosen)<slots:
   for key in list(groups):
    chosen.append(groups[key].pop(0))
    if not groups[key]:del groups[key]
    if len(chosen)>=slots:break
  result.extend(chosen)
 return result

def sleeve_usage(store,account_id,frames):
 with store._connect() as db:
  industries={r['symbol']:r['industry'] for r in db.execute('SELECT symbol,industry FROM paper_universe_rows WHERE account_id=? ORDER BY trade_date',(account_id,))}
 industries.update({s:f.attrs.get('industry') for s,f in frames.items() if f.attrs.get('industry')})
 totals={'technology':0.,'defense':0.,'unknown':0.}
 for s,p in store.positions(account_id).items():totals[sleeve(industries.get(s)) or 'unknown']+=p.market_value
 for r in store.planned_orders(account_id):
  if r['side']=='buy':totals[sleeve(industries.get(r['symbol'])) or 'unknown']+=r['quantity']*float(r['requested_price'] or 0)
 return totals
