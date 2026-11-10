"""Persistent account-wide paper entry guard. Never schedules or blocks sells."""
import json,math,os
from datetime import datetime,timezone,timedelta
CN=timezone(timedelta(hours=8));VERSION='cn_guard_v1'
def enabled():return os.getenv('AQUANT_CN_GOVERNANCE','false').lower()=='true'
def ensure_schema(db):
 db.execute('CREATE TABLE IF NOT EXISTS paper_portfolio_guard(account_id INTEGER PRIMARY KEY,version TEXT,activated_at TEXT,high_water REAL,equity REAL,drawdown REAL,threshold REAL,latched INTEGER,reason TEXT,checked_at TEXT,baseline TEXT,quotes TEXT)')
 db.execute('CREATE TABLE IF NOT EXISTS paper_guard_audit(id INTEGER PRIMARY KEY AUTOINCREMENT,account_id INTEGER,checked_at TEXT,reason TEXT,payload TEXT)')
def read_guard(db,account_id):
 if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_portfolio_guard'").fetchone():return None
 row=db.execute('SELECT * FROM paper_portfolio_guard WHERE account_id=?',(account_id,)).fetchone()
 if not row:return None
 r=dict(row);r.pop('baseline',None);r.pop('quotes',None);r['latched']=bool(r['latched']);return r

def fresh(q,now):
 try:
  t=datetime.fromisoformat(q['source_time']);p=float(q['last']);age=(now-t).total_seconds()
  return t.astimezone(CN).date()==now.astimezone(CN).date() and -5<=age<=90 and math.isfinite(p) and p>0
 except (TypeError,ValueError,KeyError):return False

def _ledger(db,account_id):
 cash=float(db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account_id,)).fetchone()['cash'])
 positions={r['symbol']:int(r['quantity']) for r in db.execute('SELECT symbol,quantity FROM paper_positions WHERE account_id=?',(account_id,))}
 return cash,positions

def _evaluate_guard(db,account_id,quotes,now,threshold=.20):
 ensure_schema(db)
 cash,positions=_ledger(db,account_id);state=db.execute('SELECT * FROM paper_portfolio_guard WHERE account_id=?',(account_id,)).fetchone()
 bad=[s for s in positions if not fresh(quotes.get(s,{}),now)]
 if bad or not math.isfinite(cash) or cash<0:
  return {'allowed':False,'reason':'valuation_unverified','missing_symbols':bad,'latched':bool(state['latched']) if state else False}
 equity=cash+sum(qty*float(quotes[s]['last']) for s,qty in positions.items())
 if not math.isfinite(equity) or equity<=0:return {'allowed':False,'reason':'valuation_unverified','latched':bool(state['latched']) if state else False}
 fill_id=int(db.execute('SELECT COALESCE(MAX(rowid),0) FROM paper_fills').fetchone()[0])
 baseline=json.loads(state['baseline']) if state else {'cash':cash,'positions':positions,'fill_id':fill_id}
 expected_cash=baseline['cash'];expected_positions=dict(baseline['positions'])
 for r in db.execute('SELECT f.*,o.symbol,o.side FROM paper_fills f JOIN paper_orders o ON o.id=f.order_id WHERE o.account_id=? AND f.rowid>? ORDER BY f.rowid',(account_id,baseline['fill_id'])):
  direction=1 if r['side']=='buy' else -1;expected_cash-=direction*float(r['notional'])+float(r['commission'])+float(r['stamp_duty']);expected_positions[r['symbol']]=expected_positions.get(r['symbol'],0)+direction*int(r['quantity'])
 expected_positions={s:q for s,q in expected_positions.items() if q}
 adjusted=abs(expected_cash-cash)>.02 or expected_positions!=positions
 high=max(float(state['high_water']) if state else equity,equity) if not adjusted else float(state['high_water'])
 dd=max(0.,1-equity/high);limit=float(state['threshold']) if state else float(threshold)
 latched=bool(state['latched']) if state else False;latched=latched or (not adjusted and dd+1e-12>=limit)
 reason='ledger_adjustment_review' if adjusted else 'drawdown_latched' if latched else 'ok'
 nowtext=now.isoformat();previous=state['reason'] if state else None
 db.execute('INSERT OR REPLACE INTO paper_portfolio_guard VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(account_id,VERSION,state['activated_at'] if state else nowtext,high,equity,dd,limit,int(latched),reason,nowtext,json.dumps(baseline),json.dumps(quotes)))
 if reason!=previous:
  db.execute('INSERT INTO paper_guard_audit(account_id,checked_at,reason,payload) VALUES(?,?,?,?)',(account_id,nowtext,reason,json.dumps({'high_water':high,'equity':equity,'drawdown':dd,'threshold':limit})))
 return dict(read_guard(db,account_id),allowed=reason=='ok')

def industry_guard(db,account_id,symbol,order_id,max_industry=2):
 labels={r['symbol']:str(r['industry'] or '').strip() for r in db.execute('SELECT symbol,industry FROM paper_universe_rows WHERE account_id=? ORDER BY trade_date,rowid',(account_id,))}
 # Independent discovery has no row in the original shared research pool.
 # Its verified classification is frozen in its own order contract.
 if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_orders'").fetchone():
  for row in db.execute("SELECT symbol,contract FROM fm_orders WHERE account_id=? AND side='BUY' AND status IN ('reserved','filled') ORDER BY order_id DESC",(account_id,)):
   if labels.get(row['symbol']):continue
   try:
    value=json.loads(row['contract']).get('industry')
    if isinstance(value,str) and value.strip():labels[row['symbol']]=value.strip()
   except (ValueError,TypeError):pass
 industry=labels.get(symbol)
 if not industry:return {'allowed':False,'reason':'industry_unknown','symbol':symbol}
 held={r['symbol'] for r in db.execute('SELECT symbol FROM paper_positions WHERE account_id=?',(account_id,))}
 unknown=sorted(s for s in held if not labels.get(s))
 if unknown:return {'allowed':False,'reason':'held_industry_unknown','unknown_symbols':unknown}
 # Earlier reservations win; later queued orders cannot deadlock valid earlier orders.
 reserved={r['symbol'] for r in db.execute("SELECT symbol FROM paper_orders WHERE account_id=? AND side='buy' AND status='planned' AND id<=?",(account_id,order_id))}
 same={s for s in held|reserved|{symbol} if labels.get(s)==industry}
 return {'allowed':len(same)<=max_industry,'reason':'ok' if len(same)<=max_industry else 'industry_capacity','industry':industry,'symbols':sorted(same),'limit':max_industry}

def final_buy_guard(db,account_id,order,now,threshold=.20,*,fill=None,context=None):
 from aquant.cn_manager_capacity import entry_pause_reason
 if entry_pause_reason(account_id):return {'allowed':False,'reason':entry_pause_reason(account_id)}
 ensure_schema(db);state=db.execute('SELECT * FROM paper_portfolio_guard WHERE account_id=?',(account_id,)).fetchone()
 if state is None:return {'allowed':False,'reason':'guard_waiting_for_verified_valuation'}
 age=(now-datetime.fromisoformat(state['checked_at'])).total_seconds()
 quotes=json.loads(state['quotes'])
 if not -5<=age<=90 or not fresh(quotes.get(order['symbol'],{}),now):return {'allowed':False,'reason':'valuation_unverified'}
 valuation=evaluate_guard(db,account_id,quotes,now,threshold)
 if not valuation['allowed']:return valuation
 from aquant.cn_manager_capacity import shared_enabled,check_shared_concentration
 if shared_enabled(account_id):
  # Manager preflight already checks the same whole reservation set with current
  # execution prices and fees. This final guard shares its concentration rule.
  if not db.execute("SELECT 1 FROM fm_orders WHERE account_id=? AND order_id=? AND side='BUY' AND status='reserved'",(account_id,order['id'])).fetchone():return {'allowed':False,'reason':'shared_reservation_required'}
  if fill is not None and context is not None:
   # The current order is about to consume its real economics, whereas all
   # other pending orders retain their conservative frozen reservations.
   from aquant.cn_manager_execution import risk
   try:
    risk(db,account_id,context,replace=(order['id'],fill.symbol,fill.price*fill.quantity,fill.price*fill.quantity+fill.commission+fill.stamp_duty,fill.quantity*float(context[0][fill.symbol]['last'])))
   except (ValueError,KeyError,TypeError) as exc:return {'allowed':False,'reason':str(exc)}
   return valuation
  values={r['symbol']:r['quantity']*float(quotes[r['symbol']]['last']) for r in db.execute('SELECT symbol,quantity FROM paper_positions WHERE account_id=?',(account_id,))}
  labels={r['symbol']:r['industry'] for r in db.execute('SELECT symbol,industry FROM paper_universe_rows WHERE account_id=? ORDER BY trade_date,rowid',(account_id,))}
  equity=valuation['equity']
  for row in db.execute("SELECT symbol,quantity,risk,reserved,contract FROM fm_orders WHERE account_id=? AND side='BUY' AND status='reserved'",(account_id,)):
   symbol=row['symbol'];quote=quotes.get(symbol,{})
   if not fresh(quote,now):return {'allowed':False,'reason':'valuation_unverified'}
   labels[symbol]=json.loads(row['contract']).get('industry') or labels.get(symbol)
   values[symbol]=values.get(symbol,0)+max(row['risk']/100,row['quantity']*float(quote['last']))
   equity-=max(0,row['reserved']/100-row['quantity']*float(quote['last']))
  # Completed owned contracts also carry independent discovery classifications.
  for row in db.execute("SELECT symbol,contract FROM fm_orders WHERE account_id=? AND side='BUY' AND status='filled' ORDER BY order_id",(account_id,)):
   if not labels.get(row['symbol']):labels[row['symbol']]=json.loads(row['contract']).get('industry')
  try:check_shared_concentration(account_id,values,labels,equity)
  except ValueError as exc:return {'allowed':False,'reason':str(exc)}
  return valuation
 return industry_guard(db,account_id,order['symbol'],order['id'],max(1,int(os.getenv('AQUANT_PAPER_MAX_INDUSTRY_POSITIONS','2'))))



def evaluate_guard(db,account_id,quotes,now,threshold=.20):
 result=_evaluate_guard(db,account_id,quotes,now,threshold)
 db.execute('CREATE TABLE IF NOT EXISTS paper_guard_observations(account_id INTEGER PRIMARY KEY,checked_at TEXT,payload TEXT)')
 db.execute('INSERT OR REPLACE INTO paper_guard_observations VALUES(?,?,?)',(account_id,now.isoformat(),json.dumps(result)))
 return result


def resume(db,account_id,reason,now):
 if len(reason.strip())<8:raise ValueError('A specific audit reason is required')
 ensure_schema(db);state=db.execute('SELECT * FROM paper_portfolio_guard WHERE account_id=?',(account_id,)).fetchone()
 if not state:raise ValueError('No activated guard')
 current=evaluate_guard(db,account_id,json.loads(state['quotes']),now)
 if current['reason'] in ('valuation_unverified','ledger_adjustment_review') or current.get('drawdown',1)>=state['threshold']:raise ValueError('Fresh reconciled equity must have recovered below the threshold')
 db.execute("UPDATE paper_portfolio_guard SET latched=0,reason='manual_resume' WHERE account_id=?",(account_id,))
 db.execute('INSERT INTO paper_guard_audit(account_id,checked_at,reason,payload) VALUES(?,?,?,?)',(account_id,now.isoformat(),'manual_resume',json.dumps({'reason':reason,'retained_high_water':state['high_water']})))
 return read_guard(db,account_id)

if __name__=='__main__':
 import argparse,sqlite3
 from pathlib import Path
 parser=argparse.ArgumentParser();parser.add_argument('operation',choices=['status','resume']);parser.add_argument('--account',required=True,choices=['system-paper-router-v2','system-paper-target-scenario-2026q3']);parser.add_argument('--reason',default='');args=parser.parse_args()
 with sqlite3.connect('data/aquant.db',timeout=30) as db:
  db.row_factory=sqlite3.Row;db.execute('BEGIN IMMEDIATE')
  account=db.execute('SELECT id FROM paper_accounts WHERE name=?',(args.account,)).fetchone()
  if not account:raise ValueError('Account unavailable')
  result=read_guard(db,account['id']) if args.operation=='status' else resume(db,account['id'],args.reason,datetime.now(CN))
  print(json.dumps(result,ensure_ascii=False))
