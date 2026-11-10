"""Per-batch exit arbitration for the existing independent PAPER executor."""
import json,sqlite3
import pandas as pd
from datetime import datetime
from aquant.cn_manager_adapter import check_quote
from aquant.cn_exit_policy import opted
from aquant.cn_exit_state import evaluate_lot,official_atr

def native_reasons(lot,contract,f,price,now,include_target):
 reasons=[]
 from aquant.cn_profit_execution import v2_enabled
 unified=v2_enabled(lot.get('account_id'))
 if price<=float(contract.get('stop') or 0):reasons.append('initial_stop')
 if include_target and contract.get('take') and price>=float(contract['take']):reasons.append('fixed_take')
 for key in ('exit_ma_period','exit_ma_slow'):
  n=contract.get(key)
  if n and len(f)>=n and float(f.iloc[-1]['close'])<float(f['close'].tail(n).mean()):
   if not unified:reasons.append('daily_ma_'+str(n))
   else:
    structural=(contract.get('entry_risk_v2') or {}).get('structural_level') or contract.get('invalidation_price') or contract.get('stop')
    if structural and float(f.iloc[-1]['close'])<float(structural) and 'daily_structure_break' not in reasons:
     reasons.append('daily_structure_break')
 if lot['manager']=='trend_repair':
  from aquant.cn_repair_strategy import exit_repair
  from aquant.cn_manager_runtime import evidence
  adverse=any(e.get('kind')=='operating' and e.get('positive') is False for e in evidence(lot['symbol'],now.isoformat()))
  extra=exit_repair(f,contract,now.isoformat(),adverse_operating_evidence=adverse) if len(f) else dict(action='exit' if adverse else 'hold',reason='adverse_operating_evidence')
  if not include_target and extra.get('reason')=='prior_peak_reached':
   extra=exit_repair(f,dict(contract,target_price=float('inf')),now.isoformat(),adverse_operating_evidence=adverse)
  if extra.get('action')=='exit' and (include_target or extra.get('reason')!='prior_peak_reached'):reasons.append('repair_'+str(extra['reason']))
 return reasons

def evaluate_exits(service,account,now,frames,quotes,audit=None):
 from aquant.cn_manager_execution import completed,identity
 exits=[];atrs={}
 with service.store._connect() as db:
  db.execute('BEGIN IMMEDIATE')
  blocked={(r['manager'],r['symbol']) for r in db.execute("SELECT manager,symbol FROM fm_orders WHERE account_id=? AND side='SELL' AND status='reserved'",(account,))}
  # A native exit must not censor the counterfactual trend-holding observation.
  # These already-closed lots can ONLY update research state, never create orders.
  if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_exit_shadow'").fetchone():
   closed=[dict(r) for r in db.execute("SELECT l.* FROM fm_lots l JOIN fm_exit_state s ON s.fill_id=l.fill_id LEFT JOIN fm_exit_shadow x ON x.fill_id=l.fill_id WHERE l.account_id=? AND l.remaining=0 AND s.mode='shadow' AND x.fill_id IS NULL",(account,))]
   for lot in closed:
    symbol=lot['symbol']
    if symbol not in frames or symbol not in quotes:continue
    try:
     q=quotes[symbol];price=float(q['last']);check_quote(now,datetime.fromisoformat(q['source_time']),price,price)
     try:f=completed(frames[symbol],now)
     except (ValueError,KeyError,TypeError):f=pd.DataFrame()
     if symbol not in atrs:atrs[symbol]=official_atr(service.store.path,symbol,now,f.attrs.get('previous_trade_date')) if len(f) else dict(status='unavailable',reason='completed_daily_missing')
     evaluate_lot(db,lot,q,atrs[symbol],native_reasons(lot,json.loads(lot['contract']),f,price,now,False))
    except (ValueError,KeyError,TypeError,sqlite3.Error):
     if audit:audit.record(lot['manager'],symbol,'data','shadow_continuation_unavailable',side='SELL')
  lots=[dict(r) for r in db.execute('SELECT * FROM fm_lots WHERE account_id=? AND remaining>0 ORDER BY bought,fill_id',(account,))]
  for lot in lots:
   key=(lot['manager'],lot['symbol']);symbol=lot['symbol']
   if symbol not in quotes:continue
   contract=json.loads(lot['contract']);q=quotes[symbol]
   try:
    price=float(q['last']);check_quote(now,datetime.fromisoformat(q['source_time']),price,price)
    try:f=completed(frames[symbol],now)
    except (ValueError,KeyError,TypeError):f=pd.DataFrame()
    from aquant.cn_profit_execution import enabled,evaluate_profit_lot
    if enabled(account):
     if symbol not in atrs:atrs[symbol]=official_atr(service.store.path,symbol,now,f.attrs.get('previous_trade_date')) if len(f) else dict(status='unavailable',reason='completed_daily_missing')
     profit=evaluate_profit_lot(db,service,lot,q,atrs[symbol],now,native_reasons(lot,contract,f,price,now,False),blocked=key in blocked)
     if profit.get('owned'):
      quantity=profit.get('quantity',0)
      if quantity:
       version=contract['strategy_version'];decision=identity(lot['manager'],version,symbol,now.date().isoformat(),'SELL',{'fill_id':lot['fill_id'],'contract':contract,'quote_time':q['source_time'],'profit_overlay':profit['profit_overlay_key']})
       exits.append(dict(manager=lot['manager'],version=version,decision=decision,symbol=symbol,side='SELL',quantity=quantity,day=now.date().isoformat(),reference=price,contract=contract,effective_stop=profit['effective_stop'],selected_lots=[(lot['fill_id'],quantity)],exit_reasons=profit['reasons'],source_time=q['source_time'],profit_overlay_key=profit['profit_overlay_key'],profit_action=profit['profit_action']))
       blocked.add(key)
      continue
    if key in blocked:continue
    trial=opted(contract) and contract['exit_policy'].get('mode')=='trial'
    reasons=native_reasons(lot,contract,f,price,now,not trial)
    outcome={}
    if opted(contract):
     try:
      if symbol not in atrs:atrs[symbol]=official_atr(service.store.path,symbol,now,f.attrs.get('previous_trade_date')) if len(f) else dict(status='unavailable',reason='completed_daily_missing')
      candidate_reasons=native_reasons(lot,contract,f,price,now,False) if not trial else reasons
      outcome=evaluate_lot(db,lot,q,atrs[symbol],candidate_reasons)
     except (ValueError,TypeError,KeyError,sqlite3.Error):
      if audit:audit.record(lot['manager'],symbol,'data','exit_observation_state_unavailable',side='SELL')
      if trial:continue
     if trial:
      reasons=list(dict.fromkeys(outcome['reasons'])) if outcome.get('trigger') else []
      if outcome['status']=='integrity_hold' and audit:audit.record(lot['manager'],symbol,'data','exit_policy_integrity_hold',side='SELL')
    if reasons:
     from aquant.cn_profit_execution import record_native_stop_guard
     record_native_stop_guard(db,lot,now=now,quote=q,reasons=reasons)
    if not reasons or lot['bought']>=now.date().isoformat():continue
    # A final rejected/cancelled intent must not silence protection for the day.
    # A strictly newer trusted quote creates a fresh attempt; reserved orders
    # above block overlap, while replay of the same quote retains its identity.
    version=contract['strategy_version'];decision=identity(lot['manager'],version,symbol,now.date().isoformat(),'SELL',{'fill_id':lot['fill_id'],'contract':contract,'quote_time':q['source_time']})
    exits.append(dict(manager=lot['manager'],version=version,decision=decision,symbol=symbol,side='SELL',quantity=lot['remaining'],day=now.date().isoformat(),reference=price,contract=contract,effective_stop=(outcome.get('state') or {}).get('stop') if opted(contract) else contract.get('stop'),selected_lots=[(lot['fill_id'],lot['remaining'])],exit_reasons=reasons,source_time=q['source_time']))
    blocked.add(key)
   except (ValueError,TypeError,KeyError) as exc:
    if audit:audit.record(lot['manager'],symbol,'data','exit_unavailable:'+type(exc).__name__,side='SELL')
 return exits
