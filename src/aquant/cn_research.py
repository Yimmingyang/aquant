"""One audited, completed-day policy refresh; never executes orders or rewrites PnL."""
import json
from aquant.cn_policy import VERSION

def needs_refresh(store,account_id,as_of):
 with store._connect() as db:
  db.execute('CREATE TABLE IF NOT EXISTS paper_policy_revisions(account_id INTEGER, trade_date TEXT, policy TEXT, status TEXT, previous_candidates TEXT, previous_universe TEXT, message TEXT, PRIMARY KEY(account_id,trade_date,policy))')
  row=db.execute('SELECT status FROM paper_policy_revisions WHERE account_id=? AND trade_date=? AND policy=?',(account_id,str(as_of),VERSION)).fetchone()
 return row is None or row['status']!='completed'

def refresh_completed_research(service,account,now,as_of,universe,fetch):
 if now.date()!=as_of or (now.hour,now.minute)<(15,10):return {'status':'waiting_for_completed_daily'}
 store=service.store
 if not needs_refresh(store,account.id,as_of):return {'status':'policy_research_already_refreshed'}
 rows=[r for r in universe.rows if r.get('selected')]
 frames,failures=service._load_frames([r['symbol'] for r in rows],as_of,fetch)
 import pandas as pd
 active={s:f for s,f in frames.items() if not f.empty and pd.Timestamp(f.iloc[-1]['trade_date']).date()==as_of}
 complete=len(active)==len(rows) and bool(rows)
 with store._connect() as db:
  old=[dict(r) for r in db.execute('SELECT * FROM paper_candidates WHERE account_id=? AND trade_date=?',(account.id,str(as_of)))]
  old_universe=[dict(r) for r in db.execute('SELECT * FROM paper_universe_rows WHERE account_id=? AND trade_date=?',(account.id,str(as_of)))]
  db.execute('INSERT OR IGNORE INTO paper_policy_revisions VALUES(?,?,?,?,?,?,?)',(account.id,str(as_of),VERSION,'started',json.dumps(old,ensure_ascii=False),json.dumps(old_universe,ensure_ascii=False),'Archive before policy transition; fills and equity unchanged'))
 store.save_universe(account.id,universe.payload())
 # The candidate table represents this revision, archived rows remain auditable.
 with store._connect() as db:db.execute('DELETE FROM paper_candidates WHERE account_id=? AND trade_date=?',(account.id,str(as_of)))
 planned=service._plan_signals(account,as_of,active,allow_entries=complete and universe.metadata_source!='static_fallback',entry_symbols={r['symbol'] for r in rows if r.get('eligible')},entry_min_bars=120)
 with store._connect() as db:db.execute('UPDATE paper_policy_revisions SET status=?,message=? WHERE account_id=? AND trade_date=? AND policy=?',('completed' if complete else 'partial',json.dumps({'planned':planned,'loaded':len(active),'requested':len(rows),'failed_symbols':sorted(failures)}),account.id,str(as_of),VERSION))
 return {'status':'policy_research_refreshed' if complete else 'policy_research_partial','trade_date':str(as_of),'planned':planned,'loaded':len(active),'requested':len(rows),'fills':0}
