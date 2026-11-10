"""Read-only concise operational projection for the existing manager workbench."""
import json
from pathlib import Path
from aquant.cn_system_health import read
from aquant.cn_candidate_priority import overlap,VERSION

def project(db,account,data):
 result=dict(priority_version=VERSION,priority_description='原生信号分优先；同分以已完成日线相对强度、趋势斜率排序。不加重复投票，不扩大额度。',funnel=None,health=read(data/'cn-system-health.json'))
 if db.execute("SELECT 1 FROM sqlite_master WHERE name='cn_decision_audit'").fetchone():
  row=db.execute('SELECT payload FROM cn_decision_audit WHERE account_id=? ORDER BY checked_at DESC LIMIT 1',(account,)).fetchone()
  if row:result['funnel']=json.loads(row[0])
 positions=[]
 if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_lots'").fetchone():
  positions=[dict(symbol=r['symbol'],manager=r['manager'],market_value=r['quantity']*r['last_price']) for r in db.execute('SELECT l.symbol,l.manager,sum(l.remaining) AS quantity,p.last_price FROM fm_lots l JOIN paper_positions p ON p.account_id=l.account_id AND p.symbol=l.symbol WHERE l.account_id=? AND l.remaining>0 GROUP BY l.symbol,l.manager,p.last_price',(account,))]
  owned={r[0]:r[1] for r in db.execute('SELECT symbol,sum(remaining) FROM fm_lots WHERE account_id=? GROUP BY symbol',(account,))}
  for row in db.execute('SELECT symbol,quantity,last_price FROM paper_positions WHERE account_id=?',(account,)):
   remaining=row['quantity']-owned.get(row['symbol'],0)
   if remaining>0:positions.append(dict(symbol=row['symbol'],manager='legacy',market_value=remaining*row['last_price']))
 result['overlap']=overlap(positions)
 review=read(data/'cn-event-review-status.json');facts=[f for r in review.get('items',[]) for f in r.get('operating_facts',[])]
 result['evidence']=dict(checked_at=review.get('checked_at'),status=review.get('status','not_started'),verified_documents=review.get('verified_documents',0),facts=len(facts),positive=sum(f.get('positive') is True for f in facts),negative=sum(f.get('positive') is False for f in facts),coverage=review.get('coverage'),note='核验事实含历史记录；入场按同类财务指标最近报告期判断，合同终止等不利事件不会被新财报覆盖。正文核验不等于经营利好，证据不足保持观察')
 minute=read(data/'cn-intraday-research-status.json');items=minute.get('items',[])
 result['minute']=dict(checked_at=minute.get('checked_at'),status=minute.get('status','not_started'),research_only=True,candidates=sum(r.get('status')=='candidate' for r in items),data_gaps=sum(r.get('status')=='data_gap' for r in items),items=[{k:r.get(k) for k in ['symbol','status','reasons','signal_time','expires_at']} for r in items])
 return result
