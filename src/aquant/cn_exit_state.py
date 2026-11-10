"""Durable per-lot exit observations; never modifies economic records."""
import json,hashlib,os,sqlite3
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from aquant.cn_exit_policy import VERSION,opted,init_state,advance_state,wilder_atr

def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def mode():return os.getenv('AQUANT_CN_EXIT_POLICY_MODE','native') if os.getenv('AQUANT_CN_EXIT_POLICY_MODE','native') in ('trial','shadow') else 'native'
def schema(db):
 if not db.in_transaction:raise ValueError('exit state requires caller transaction')
 db.execute('CREATE TABLE IF NOT EXISTS fm_exit_state(fill_id INTEGER PRIMARY KEY,account_id INTEGER NOT NULL,contract_hash TEXT NOT NULL,state TEXT NOT NULL,state_hash TEXT NOT NULL,mode TEXT NOT NULL,updated_at TEXT NOT NULL,data_status TEXT NOT NULL,current_atr REAL)')
 db.execute('CREATE TABLE IF NOT EXISTS fm_exit_events(id TEXT PRIMARY KEY,fill_id INTEGER NOT NULL,at TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL)')
 db.execute('CREATE TABLE IF NOT EXISTS fm_exit_health(fill_id INTEGER PRIMARY KEY,status TEXT NOT NULL,reasons TEXT NOT NULL,quote_time TEXT NOT NULL)')
 db.execute('CREATE TABLE IF NOT EXISTS fm_exit_shadow(fill_id INTEGER PRIMARY KEY,at TEXT NOT NULL,payload TEXT NOT NULL)')
 for op in ('UPDATE','DELETE'):db.execute("CREATE TRIGGER IF NOT EXISTS fm_exit_events_no_"+op.lower()+" BEFORE "+op+" ON fm_exit_events BEGIN SELECT RAISE(ABORT,'immutable exit event');END")
 for op in ('UPDATE','DELETE'):db.execute("CREATE TRIGGER IF NOT EXISTS fm_exit_shadow_no_"+op.lower()+" BEFORE "+op+" ON fm_exit_shadow BEGIN SELECT RAISE(ABORT,'immutable shadow exit');END")
def exists(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_exit_state'").fetchone())
def read_state(db,fill_id):
 if not exists(db):return None
 row=db.execute('SELECT state,state_hash,contract_hash FROM fm_exit_state WHERE fill_id=?',(fill_id,)).fetchone()
 if not row:return None
 state=json.loads(row[0]);lot=db.execute('SELECT contract FROM fm_lots WHERE fill_id=?',(fill_id,)).fetchone()
 if not lot or digest(state)!=row[1] or digest(json.loads(lot[0]))!=row[2]:raise ValueError('exit_state_contract_integrity')
 return state

def persist(db,lot,state,status,atr,kind,reasons=()):
 state=dict(state);state.pop('contract',None);stamp=state['last_time'];policy=json.loads(lot['contract'])['exit_policy'];h=digest(state)
 old=db.execute('SELECT state_hash,data_status FROM fm_exit_state WHERE fill_id=?',(lot['fill_id'],)).fetchone()
 db.execute('INSERT INTO fm_exit_state VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(fill_id) DO UPDATE SET state=excluded.state,state_hash=excluded.state_hash,updated_at=excluded.updated_at,data_status=excluded.data_status,current_atr=excluded.current_atr',(lot['fill_id'],lot['account_id'],digest(json.loads(lot['contract'])),canonical(state),h,policy.get('mode','shadow'),stamp,status,atr.get('value')))
 if not old or old[0]!=h or old[1]!=status:
  evidence=dict(fill_id=lot['fill_id'],at=stamp,state_hash=h,stop=state['stop'],high=state['high'],active=state['active'],price=state['last_price'],status=status,reasons=list(reasons),kind=kind)
  db.execute('INSERT OR IGNORE INTO fm_exit_events VALUES(?,?,?,?,?)',(digest(evidence),lot['fill_id'],stamp,kind,canonical(evidence)))

def initialize_fill(db,fill_id):
 lot=db.execute('SELECT * FROM fm_lots WHERE fill_id=?',(fill_id,)).fetchone()
 if lot is None:return None
 lot=dict(lot);contract=json.loads(lot['contract'])
 if not opted(contract):return None
 schema(db);old=read_state(db,fill_id)
 if old:return old
 fill=db.execute('SELECT price,commission,quantity FROM paper_fills WHERE id=?',(fill_id,)).fetchone();time=db.execute('SELECT o.filled_at FROM paper_orders o JOIN fm_fills f ON f.order_id=o.id WHERE f.fill_id=?',(fill_id,)).fetchone()
 if not fill or not time or not time[0]:raise ValueError('exit_fill_evidence_missing')
 stamp=datetime.fromisoformat(time[0]);stamp=(stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp).astimezone(ZoneInfo('Asia/Shanghai'))
 meta=contract['exit_policy'];costs=meta.get('costs',{});atr=meta['atr']
 result=init_state(contract,fill_price=fill[0],quantity=fill[2],buy_fee=fill[1],fill_time=stamp.isoformat(),atr=atr,**costs)
 if result['status']!='ok':raise ValueError('exit_initialization_failed:'+str(result['reasons']))
 persist(db,lot,result['state'],'ok',atr,'fill_initialized');return read_state(db,fill_id)

def evaluate_lot(db,lot,quote,atr,native_reasons):
 contract=json.loads(lot['contract'])
 if not opted(contract):return dict(status='native',trigger=bool(native_reasons),reasons=list(native_reasons),state=None)
 schema(db)
 try:state=read_state(db,lot['fill_id'])
 except (ValueError,KeyError,TypeError):
  health(db,lot['fill_id'],'integrity_hold',['exit_state_contract_integrity'],quote['source_time']);raise
 # Missing state after a committed opted-in fill is corruption, not an excuse to
 # invent historical highs or re-bootstrap it from a later market observation.
 if state is None:
  health(db,lot['fill_id'],'integrity_hold',['opted_lot_state_missing'],quote['source_time']);raise ValueError('opted_lot_state_missing')
 if contract['exit_policy'].get('mode')=='shadow' and db.execute('SELECT 1 FROM fm_exit_shadow WHERE fill_id=?',(lot['fill_id'],)).fetchone():return dict(status='shadow_completed',trigger=False,reasons=[],state=state)
 result=advance_state(state,price=quote['last'],quote_time=quote['source_time'],atr=atr,native_reasons=native_reasons)
 health(db,lot['fill_id'],result['status'],result['reasons'],quote['source_time'])
 if result.get('state') and result['status'] not in ('integrity_hold','duplicate'):persist(db,lot,result['state'],result['status'],atr,'exit_triggered' if result['trigger'] else 'observed',result['reasons'])
 if result['trigger'] and contract['exit_policy'].get('mode')=='shadow':
  db.execute('INSERT OR IGNORE INTO fm_exit_shadow VALUES(?,?,?)',(lot['fill_id'],quote['source_time'],canonical(dict(price=quote['last'],quantity=lot['quantity'],reasons=result['reasons'],quote_time=quote['source_time'],kind='candidate_trigger_only_not_fill'))))
 return result

def health(db,fill_id,status,reasons,quote_time):
 db.execute('INSERT INTO fm_exit_health VALUES(?,?,?,?) ON CONFLICT(fill_id) DO UPDATE SET status=excluded.status,reasons=excluded.reasons,quote_time=excluded.quote_time',(fill_id,status,canonical(list(reasons)),quote_time))

def shadow_symbols(store,existing):
 """Bound research-only continuation; never displaces existing execution inputs."""
 with store._connect() as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_exit_shadow'").fetchone():return set()
  rows=db.execute("SELECT l.symbol,max(s.updated_at) at FROM fm_lots l JOIN fm_exit_state s ON s.fill_id=l.fill_id LEFT JOIN fm_exit_shadow x ON x.fill_id=l.fill_id WHERE l.remaining=0 AND s.mode='shadow' AND x.fill_id IS NULL GROUP BY l.symbol ORDER BY at DESC,l.symbol").fetchall()
  return set([r[0] for r in rows if r[0] not in existing][:max(0,100-len(existing))])

def official_atr(main_path,symbol,now,previous_day):
 path=Path(main_path).parent/'cn-repair-discovery.sqlite3'
 if not path.exists():return dict(status='unavailable',reason='official_daily_missing')
 try:
  from aquant.cn_repair_review_data import ExistingData
  cal=ExistingData(main=main_path,allow_network=False).calendar(now.isoformat())
  if not cal.get('complete'):raise ValueError('calendar_unverified')
  with sqlite3.connect('file:'+str(path.resolve())+'?mode=ro',uri=True,timeout=3) as db:
   db.row_factory=sqlite3.Row;rows=[dict(r) for r in db.execute('SELECT d.day date,d.open,d.high,d.low,d.close,f.factor FROM daily d LEFT JOIN factors f ON f.symbol=d.symbol AND f.day=d.day WHERE d.symbol=? AND d.day<=? ORDER BY d.day DESC LIMIT 100',(symbol,str(previous_day)))][::-1]
  expected=[d for d in cal['days'] if d<=str(previous_day)][-len(rows):]
  if not rows or rows[-1]['date']!=str(previous_day) or [r['date'] for r in rows]!=expected:raise ValueError('daily_sessions_incomplete')
  # Verified factors map historic prices into the CURRENT raw-price denominator.
  anchor=float(rows[-1]['factor'])
  for r in rows:
   ratio=float(r['factor'])/anchor
   if ratio<=0:raise ValueError('factor_invalid')
   for k in ('open','high','low','close'):r[k]*=ratio
   r['factor']=anchor
  result=wilder_atr(rows,now.date().isoformat());result['input_hash']=digest(rows);return result
 except (sqlite3.Error,ValueError,TypeError,KeyError,ZeroDivisionError) as exc:return dict(status='unavailable',reason=str(exc))

def attach_policy(contract,atr,config,policy_mode=None):
 c=dict(contract);c['exit_policy']=dict(version=VERSION,mode=policy_mode or mode(),atr=dict(atr),costs=dict(sell_fee_rate=config.commission_rate+config.stamp_duty_rate,min_sell_fee=config.min_commission,sell_slippage_bps=config.slippage_bps,stamp_duty_rate=config.stamp_duty_rate));return c
