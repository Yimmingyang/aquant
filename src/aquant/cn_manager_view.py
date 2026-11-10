"""Read-only manager allocations and operation presentation; no financial writes."""
import json,os

def augment(payload,filters,connect,now,operations,names):
 with connect() as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone():return payload
  from aquant.cn_manager_runtime import account_name
  account=db.execute('SELECT id FROM paper_accounts WHERE name=?',(account_name(),)).fetchone()
  if not account:return payload
  allocation=db.execute('SELECT * FROM fm_allocation WHERE account_id=?',(account[0],)).fetchone()
  if not allocation:return payload
  from aquant.cn_manager_ownership import Ledger
  from aquant.cn_manager_capacity import shared_enabled,shared_settings
  shared=shared_enabled(account[0]);ledger=Ledger(db)
  common_free=ledger.shared_available_cash(account[0])/100 if shared else None
  report=Ledger(db).reconcile(account[0]);enabled=os.getenv('AQUANT_FOUR_MANAGERS_ENABLED','false').lower() in ('true','1','yes')
  execution_day=filters.get('date') or str(now().date())
  ops,acct=operations(execution_day)
  for card in payload['managers']:
   base_summary=card.get('summary','');mid=card['id'];cash=db.execute('SELECT cash FROM fm_cash WHERE account_id=? AND manager=?',(account[0],mid)).fetchone()[0]/100
   reserved=db.execute("SELECT coalesce(sum(reserved),0) FROM fm_orders WHERE account_id=? AND manager=? AND status='reserved'",(account[0],mid)).fetchone()[0]/100
   owned=db.execute('SELECT l.symbol,sum(l.remaining) AS quantity,p.last_price FROM fm_lots l JOIN paper_positions p ON p.account_id=l.account_id AND p.symbol=l.symbol WHERE l.account_id=? AND l.manager=? AND l.remaining>0 GROUP BY l.symbol,p.last_price',(account[0],mid)).fetchall()
   occupied=sum(r['quantity']*r['last_price'] for r in owned);own_ops=[r for r in ops if r['manager_id']==mid]
   card.update(capital=round(cash+occupied,2),allocation=allocation['share']/100,occupied=round(occupied,2),reserved=round(reserved,2),available_cash=round(cash-reserved,2),status='独立纸面执行已启用' if enabled and report['consistent'] else '独立执行已暂停' if report['consistent'] else '账本核对异常，执行受阻',empty_reason='本次操作只归所属经理；遗留仓独立保留，资金不互借')
   card['counts'].update(holdings=len(owned),planned=sum(r['status']=='待执行' for r in own_ops),filled=sum(r['status']=='已成交' for r in own_ops),rejected=sum(r['status']=='已拒绝' for r in own_ops))
   card['summary']+=f"；独立分配额度{allocation['share']/100:,.2f}，可用现金{cash-reserved:,.2f}，占用预留{reserved:,.2f}，持仓市值{occupied:,.2f}；成交统计日{execution_day}"
   card['count_scope']='候选基于完整日线；资金为当前独立归属，操作统计使用所选执行日；遗留交易不计入经理'
   if shared:
    card.update(capital=round(occupied,2),allocation=None,available_cash=None,cash_scope='shared',empty_reason='四策略申请同一公共现金；持仓和成交保留经理归属，公共现金不可相加。')
    card['summary']=f'{base_summary}；公共现金统一审批；本经理持仓市值{occupied:,.2f}，本经理买单预留{reserved:,.2f}；成交统计日{execution_day}'
    card['count_scope']='资金使用总账户公共池；持仓及成交按经理归属，遗留仓独立保留'
  payload.update(independent_execution_enabled=enabled and report['consistent'],execution_date=execution_day,execution_status=('四经理独立纸面执行已启用' if enabled and report['consistent'] else '四经理执行暂停/核对异常')+f' · 执行日{execution_day}；完整日线{payload["as_of"]}',operations=[r for r in ops if (filters.get('manager') in (None,'','all','全部') or r['manager_id']==filters['manager']) and (not filters.get('symbol') or filters['symbol'].lower() in (str(r['symbol'])+str(r.get('name',''))).lower()) and (not filters.get('status') or r['status']==filters['status'])],account=dict(acct,independent_allocation=True,public_legacy_cash=report['public_legacy_cash']/100,reconciled=report['consistent']))
  from aquant.cn_manager_capacity import policy
  capacity=dict(shared_settings(account[0]),gross_cap=acct.get('equity'),common_free=round(common_free,2)) if shared else policy(db,account[0])
  if capacity:
   payload['account']['capital_policy']=capacity
   if shared:
    payload['account']['independent_allocation']=False
    payload['execution_status']+=f'；公共可用现金{common_free:,.2f}元（已扣全账户待成交买单及预计费用预留），四策略共享；按账户权益审批整票、行业与单笔风险'
   else:payload['execution_status']+=f"；总持仓上限{capacity['gross_cap']:,.0f}元（含旧仓和买单预留）；科技额度{capacity['technology_cap']:,.0f}元，防御额度{capacity['defense_cap']:,.0f}元；旧方向超额只减不增"
  try:
   from aquant.cn_operations_view import project
   from aquant.cn_manager_runtime import dbpath
   from pathlib import Path
   payload['operational_review']=project(db,account[0],Path(dbpath()).parent)
  except Exception as exc:payload['operational_review']={'status':'unavailable','error_type':type(exc).__name__}
 return payload
