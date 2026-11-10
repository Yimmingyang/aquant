"""Pure candidate exit policy. Raised lines first apply to a strictly later quote.
No execution price is promised; caller retains native exits and execution guards.
"""
from copy import deepcopy
from datetime import date, datetime
from math import isfinite
VERSION = 'atr14-2atr0-3atr-v1'
def positive(x):
 try: return not isinstance(x,bool) and isfinite(float(x)) and float(x)>0
 except (ValueError,TypeError): return False
def result(status, state=None, reasons=(), trigger=False, risk=None):
 return dict(status=status,trigger=trigger,reasons=list(reasons),state=deepcopy(state),risk=risk)
def wilder_atr(bars, as_of, period=14):
 """as_of is decision date; only strictly earlier complete sessions are legal.
 Missing calendar dates are allowed (holidays); caller must provide full session history.
 factor must stay constant: adjustment coordinate changes require verified rebasing outside.
 """
 try:
  cutoff=date.fromisoformat(str(as_of)[:10]); prev=None; trs=[]; factor=None; last=None
  if period!=14: raise ValueError('period')
  for b in bars:
   d=date.fromisoformat(str(b['date'])[:10])
   if d>=cutoff: continue
   if last is not None and d<=last: raise ValueError('unordered_dates')
   last=d
   if d>=cutoff: continue
   if b.get('complete',True) is not True: raise ValueError('incomplete_bar')
   o,h,l,c=[b[k] for k in ('open','high','low','close')]
   if not all(positive(v) for v in (o,h,l,c)): raise ValueError('invalid_ohlc')
   o,h,l,c=map(float,(o,h,l,c))
   if not l<=min(o,c)<=max(o,c)<=h: raise ValueError('invalid_ohlc')
   f=b.get('factor',1)
   if not positive(f) or (factor is not None and float(f)!=factor): raise ValueError('coordinate_mismatch')
   factor=float(f)
   if prev is not None: trs.append(max(h-l,abs(h-prev),abs(l-prev)))
   prev=c; last_complete=d.isoformat()
  if len(trs)<period: return dict(status='unavailable',value=None,reason='warmup',as_of=str(as_of))
  value=sum(trs[:period])/period
  for tr in trs[period:]: value=(value*(period-1)+tr)/period
  if not positive(value): raise ValueError('invalid_atr')
  return dict(status='ok',value=value,as_of=str(as_of),factor=factor,denominator=factor,coordinate='raw',last_bar_date=last_complete)
 except (KeyError,TypeError,ValueError) as e: return dict(status='integrity_hold',value=None,reason=str(e))
def aware_time(value):
 t=datetime.fromisoformat(value)
 if t.tzinfo is None or t.utcoffset() is None: raise ValueError('timezone_required')
 return t

def validate_atr(atr, when, coordinate, factor=None):
 if not isinstance(atr,dict) or atr.get('status')!='ok' or not positive(atr.get('value')): return False
 if atr.get('coordinate')!=coordinate: raise ValueError('atr_coordinate_mismatch')
 if not positive(atr.get('factor')): raise ValueError('atr_factor_missing')
 if factor is not None and float(atr['factor'])!=factor: raise ValueError('atr_factor_changed')
 if date.fromisoformat(atr['last_bar_date'])>=when.date(): raise ValueError('future_atr_bar')
 if date.fromisoformat(str(atr['as_of'])[:10])>when.date(): raise ValueError('future_atr_as_of')
 return True

def opted(contract): return isinstance(contract,dict) and isinstance(contract.get('exit_policy'),dict) and contract['exit_policy'].get('version')==VERSION
def propose_contract(contract, *, reference_price, quantity, buy_fee, sell_fee_rate, atr, coordinate='raw', min_sell_fee=5, sell_slippage_bps=5, stamp_duty_rate=.0005, decision_time=None):
 if not opted(contract): return dict(status='native',contract=deepcopy(contract),trigger=False,reasons=[],state=None,risk=None)
 r=init_state(contract,fill_price=reference_price,quantity=quantity,buy_fee=buy_fee,sell_fee_rate=sell_fee_rate,atr=atr,fill_time=decision_time,coordinate=coordinate,min_sell_fee=min_sell_fee,sell_slippage_bps=sell_slippage_bps,stamp_duty_rate=stamp_duty_rate)
 r['contract']=deepcopy(contract)
 return r
def init_state(contract, *, fill_price, quantity, buy_fee, sell_fee_rate, atr, fill_time, coordinate='raw', min_sell_fee=5, sell_slippage_bps=5, stamp_duty_rate=.0005, decision_time=None):
 if not opted(contract): return result('native')
 try:
  s0=contract.get('stop',contract.get('stop_price',contract.get('stop_loss')))
  if not all(positive(v) for v in (fill_price,quantity,s0)): raise ValueError('invalid_fill_or_stop')
  p,q,s0=map(float,(fill_price,quantity,s0)); fee=float(buy_fee); rate=float(sell_fee_rate)
  if not isfinite(fee) or fee<0 or not isfinite(rate) or not 0<=rate<1: raise ValueError('invalid_fees')
  if p<=s0: raise ValueError('fill_below_protection')
  when=aware_time(fill_time)
  if not q.is_integer(): raise ValueError('noninteger_quantity')
  slip=float(sell_slippage_bps)/10000; minimum=float(min_sell_fee)
  if not isfinite(slip) or not 0<=slip<1 or not isfinite(minimum) or minimum<0: raise ValueError('invalid_sell_costs')
  stamp=float(stamp_duty_rate)
  if not isfinite(stamp) or not 0<=stamp<1 or rate<stamp: raise ValueError('invalid_stamp_rate')
  floor=max((p*q+fee)/(q*(1-rate)),(p*q+fee+minimum)/(q*(1-stamp)))/(1-slip)
  stop_execution=s0*(1-slip)
  exit_cost=max(minimum,stop_execution*q*(rate-stamp))+stop_execution*q*stamp
  risk=dict(stop_distance=p-s0,price_risk=(p-s0)*q,planned_loss=(p-stop_execution)*q+fee+exit_cost,fee_floor=floor)
  if not validate_atr(atr,when,coordinate): return result('unavailable',reasons=['atr_unavailable'],risk=risk)
  state=dict(contract=deepcopy(contract),version=VERSION,p=p,s0=s0,stop=s0,high=p,atr0=float(atr['value']),active=False,last_time=fill_time,last_price=p,coordinate=coordinate,factor=float(atr['factor']),risk=risk)
  return result('ok',state,risk=risk)
 except (ValueError,TypeError) as e: return result('integrity_hold',reasons=[str(e)])
def advance_state(state, *, price, quote_time, atr, coordinate='raw', native_reasons=()):
 s=deepcopy(state)
 if s is None: return result('unavailable',reasons=['missing_state'])
 try:
  if coordinate!=s['coordinate']: raise ValueError('coordinate_mismatch')
  if not positive(price): raise ValueError('invalid_quote')
  t=aware_time(quote_time); old=aware_time(s['last_time']); p=float(price)
  # Proven coordinate changes invalidate comparison; missing indicator fields do not.
  if isinstance(atr,dict):
   if atr.get('coordinate') is not None and atr['coordinate']!=coordinate: raise ValueError('atr_coordinate_mismatch')
   if positive(atr.get('factor')) and float(atr['factor'])!=s['factor']: raise ValueError('atr_factor_changed')
  try:
   valid_atr=validate_atr(atr,t,coordinate,s['factor'])
  except (KeyError,ValueError,TypeError,AttributeError):
   valid_atr=False
  if t<old: raise ValueError('backwards_timestamp')
  if t==old:
   if p!=s['last_price']: raise ValueError('timestamp_price_conflict')
   pending=s.get('exit_reasons',[])
   return result('duplicate',s,pending,bool(pending),s['risk'])
  reasons=list(dict.fromkeys(s.get('exit_reasons',[])+list(native_reasons)))
  if p<=s['stop']: reasons.append('trailing_protection' if s['active'] else 'initial_protection')
  s.update(last_time=quote_time,last_price=p)
  if reasons:
   s['exit_reasons']=list(dict.fromkeys(reasons))
   return result('triggered',s,s['exit_reasons'],True,s['risk'])
  s['high']=max(s['high'],p)
  s['active']=s['active'] or s['high']-s['p']>=2*s['atr0']-1e-12
  if not valid_atr: return result('unavailable',s,['atr_unavailable_protection_retained'],risk=s['risk'])
  if s['active']: s['stop']=max(s['stop'],s['s0'],s['risk']['fee_floor'],s['high']-3*float(atr['value']))
  return result('ok',s,risk=s['risk'])
 except (KeyError,ValueError,TypeError,AttributeError) as e: return result('integrity_hold',state,[str(e)],risk=state.get('risk') if isinstance(state,dict) else None)



