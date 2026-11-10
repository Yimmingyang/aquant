"""Explicit, audited PAPER-account capacity amendments; integer fen internally."""
import json,math,os
from aquant.cn_manager_ownership import Ledger,MANAGERS,OwnershipError,minor

def shared_enabled(account):
 return os.getenv('AQUANT_CN_SHARED_CASH_ENABLED','false').lower() in {'true','1','yes'} and str(account) in {s.strip() for s in os.getenv('AQUANT_CN_SHARED_CASH_ACCOUNTS','').split(',') if s.strip()}

def shared_settings(account):
 return dict(version='cn-shared-cash-v2',symbol_fraction=.10,industry_fraction=.25,entry_risk_fraction=.003) if shared_enabled(account) else None

def entry_pause_reason(account):
 return '公共现金账户已暂停新增买入' if shared_enabled(account) and os.getenv('AQUANT_CN_SHARED_ENTRIES_PAUSED','false').lower() in {'true','1','yes'} else None

def check_shared_concentration(account,values,labels,equity):
 settings=shared_settings(account)
 if not settings:return
 industries={}
 for symbol,value in values.items():
  industry=str(labels.get(symbol) or '').strip()
  if not industry:raise OwnershipError('industry_unknown')
  if value>equity*settings['symbol_fraction']+1e-6:raise OwnershipError('symbol_cap')
  industries[industry]=industries.get(industry,0)+value
 if any(value>equity*settings['industry_fraction']+1e-6 for value in industries.values()):raise OwnershipError('industry_cap')

def policy(db,account):
 if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_capacity_policy'").fetchone():return None
 row=db.execute('SELECT gross_cap,technology_bps,defense_bps FROM fm_capacity_policy WHERE account_id=?',(account,)).fetchone()
 if row is None:return None
 allocated=db.execute('SELECT gross_cap FROM fm_allocation WHERE account_id=?',(account,)).fetchone()
 if not allocated or allocated[0]!=row[0] or row[0]<=0 or row[1]+row[2]!=10000 or min(row[1:])<0:raise OwnershipError('capacity_policy_mismatch')
 return dict(version='absolute_capacity_v1',gross_cap=row[0]/100,technology_cap=row[0]*row[1]/1000000,defense_cap=row[0]*row[2]/1000000,old_direction_mode='reduce_only_above_cap')

def amend_capacity(db,account,gross_cap,topup_per_manager,approval):
 ledger=Ledger(db);ledger._tx()
 if not approval or any(type(x) is not int or x<0 for x in (gross_cap,topup_per_manager)) or gross_cap==0:raise OwnershipError('invalid_capacity_amendment')
 db.execute('CREATE TABLE IF NOT EXISTS fm_capacity_policy(account_id INTEGER PRIMARY KEY,gross_cap INTEGER NOT NULL,technology_bps INTEGER NOT NULL,defense_bps INTEGER NOT NULL,approval TEXT NOT NULL)')
 db.execute('CREATE TABLE IF NOT EXISTS fm_capacity_changes(approval TEXT PRIMARY KEY,account_id INTEGER NOT NULL,gross_cap INTEGER NOT NULL,topup INTEGER NOT NULL,before_state TEXT NOT NULL,after_state TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
 old=db.execute('SELECT account_id,gross_cap,topup FROM fm_capacity_changes WHERE approval=?',(approval,)).fetchone()
 if old:
  if tuple(old)!=(account,gross_cap,topup_per_manager):raise OwnershipError('conflicting_capacity_replay')
  return policy(db,account)
 if not ledger.reconcile(account)['consistent']:raise OwnershipError('capacity_ledger_inconsistent')
 a=db.execute('SELECT authorized,reserve,gross_cap,share FROM fm_allocation WHERE account_id=?',(account,)).fetchone()
 if not a:raise OwnershipError('capacity_allocation_missing')
 if gross_cap<a[2]:raise OwnershipError('capacity_reduction_requires_separate_review')
 total=topup_per_manager*len(MANAGERS)
 available=minor(db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0])-db.execute('SELECT coalesce(sum(cash),0) FROM fm_cash WHERE account_id=?',(account,)).fetchone()[0]
 if available-total<a[1]:raise OwnershipError('capacity_public_reserve_unavailable')
 before=json.dumps(list(a))
 db.execute('UPDATE fm_allocation SET authorized=authorized+?,gross_cap=?,share=share+? WHERE account_id=?',(total,gross_cap,topup_per_manager,account))
 db.execute('UPDATE fm_cash SET cash=cash+? WHERE account_id=?',(topup_per_manager,account))
 db.execute('INSERT OR REPLACE INTO fm_capacity_policy VALUES(?,?,7500,2500,?)',(account,gross_cap,approval))
 after=json.dumps(list(db.execute('SELECT authorized,reserve,gross_cap,share FROM fm_allocation WHERE account_id=?',(account,)).fetchone()))
 db.execute('INSERT INTO fm_capacity_changes(approval,account_id,gross_cap,topup,before_state,after_state) VALUES(?,?,?,?,?,?)',(approval,account,gross_cap,topup_per_manager,before,after))
 if not ledger.reconcile(account)['consistent']:raise OwnershipError('capacity_amendment_reconcile_failed')
 return policy(db,account)
