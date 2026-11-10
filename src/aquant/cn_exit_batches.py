"""Explicit own-lot sell allocation. Requires authoritative caller transaction."""
import json,hashlib
from datetime import date
from aquant.cn_manager_ownership import OwnershipError
MARKER='batch_exit_v1'
def schema(db):
 if not db.in_transaction:raise OwnershipError('batch exit requires transaction')
 db.execute('CREATE TABLE IF NOT EXISTS fm_exit_selection(order_id INTEGER PRIMARY KEY,fill_id INTEGER NOT NULL,quantity INTEGER NOT NULL,contract_hash TEXT NOT NULL)')
 for operation in ('UPDATE','DELETE'):
  db.execute("CREATE TRIGGER IF NOT EXISTS fm_exit_selection_no_"+operation.lower()+" BEFORE "+operation+" ON fm_exit_selection BEGIN SELECT RAISE(ABORT,'immutable exit selection');END")
def selection(db,oid):
 exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fm_exit_selection'").fetchone()
 row=db.execute('SELECT fill_id,quantity,contract_hash FROM fm_exit_selection WHERE order_id=?',(oid,)).fetchone() if exists else None
 order=db.execute('SELECT reason FROM paper_orders WHERE id=?',(oid,)).fetchone()
 if order and MARKER in str(order[0]) and not row:raise OwnershipError('required batch selection missing')
 return tuple(row) if row else None

def bind(db,oid,lots,day):
 schema(db)
 if not isinstance(lots,(list,tuple)) or len(lots)!=1 or len(lots[0])!=2:raise OwnershipError('one explicit batch required')
 lot,qty=lots[0]
 if type(lot) is not int or type(qty) is not int or min(lot,qty)<=0:raise OwnershipError('invalid selected lot')
 order=db.execute('SELECT account_id,manager,side,symbol,quantity,contract,status FROM fm_orders WHERE order_id=?',(oid,)).fetchone()
 if not order or order[2]!='SELL' or order[1]=='legacy' or order[4]!=qty:raise OwnershipError('selected exit identity invalid')
 digest=hashlib.sha256(order[5].encode()).hexdigest();existing=selection(db,oid)
 if existing:
  if existing!=(lot,qty,digest):raise OwnershipError('conflicting selected lot replay')
  return
 validate_source(db,order,lot,qty,day)
 if db.execute("SELECT 1 FROM fm_orders WHERE account_id=? AND manager=? AND symbol=? AND side='SELL' AND status='reserved' AND order_id!=?",(order[0],order[1],order[3],oid)).fetchone():raise OwnershipError('another own batch exit pending')
 db.execute('INSERT INTO fm_exit_selection VALUES(?,?,?,?)',(oid,lot,qty,digest))

def validate_source(db,order,lot,qty,day):
 date.fromisoformat(day)
 row=db.execute('SELECT account_id,manager,symbol,bought,remaining,contract FROM fm_lots WHERE fill_id=?',(lot,)).fetchone()
 if not row or (row[0],row[1],row[2])!=(order[0],order[1],order[3]) or row[3]>=day or row[4]<qty or row[5]!=order[5]:raise OwnershipError('selected lot ownership/T+1/quantity/contract mismatch')

def validate(db,oid,day):
 chosen=selection(db,oid)
 if not chosen:return None
 order=db.execute('SELECT account_id,manager,side,symbol,quantity,contract,status FROM fm_orders WHERE order_id=?',(oid,)).fetchone()
 if not order or order[2]!='SELL' or order[6]!='reserved' or chosen[1]!=order[4] or chosen[2]!=hashlib.sha256(order[5].encode()).hexdigest():raise OwnershipError('selected exit contract corrupted')
 validate_source(db,order,chosen[0],chosen[1],day)
 return [[chosen[0],chosen[1]]]

def reconcile_selection(db,p):
 chosen=selection(db,p['order_id'])
 if not chosen:return []
 if json.loads(p['allocations'])!=[[chosen[0],chosen[1]]]:return ['selected exit allocations mutated']
 lot=db.execute('SELECT contract FROM fm_lots WHERE fill_id=?',(chosen[0],)).fetchone()
 if not lot or hashlib.sha256(lot[0].encode()).hexdigest()!=chosen[2]:return ['selected exit frozen contract mismatch']
 return []
