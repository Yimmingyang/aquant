"""Native-triggered candidate priority and overlap diagnostics, no new signals."""
import math
VERSION='native-strength-priority-v1'
def _finite(value,default=0.0):
 try:
  value=float(value);return value if math.isfinite(value) else default
 except (TypeError,ValueError):return default

def metrics(frame,benchmark,native_score=None):
 closes=[_finite(x) for x in frame['close'].tolist()]
 if len(closes)<21 or any(x<=0 for x in closes[-21:]):return dict(version=VERSION,native_score=_finite(native_score),relative_strength_20=None,ma20_slope=None)
 momentum=closes[-1]/closes[-21]-1;relative=None
 try:
  # Align exact dates; do not compare mismatched trading sessions.
  dates=[str(x)[:10] for x in frame['trade_date'].tolist()]
  b={str(d)[:10]:_finite(c) for d,c in zip(benchmark['trade_date'].tolist(),benchmark['close'].tolist())}
  if b.get(dates[-1],0)>0 and b.get(dates[-21],0)>0:relative=momentum-(b[dates[-1]]/b[dates[-21]]-1)
 except (KeyError,TypeError,AttributeError):pass
 slope=None
 if len(closes)>=30 and min(closes[-30:])>0:slope=sum(closes[-20:])/sum(closes[-30:-10])-1
 return dict(version=VERSION,native_score=_finite(native_score),relative_strength_20=relative,ma20_slope=slope,momentum_20=momentum)

def priority_key(candidate):
 p=candidate.get('contract',{}).get('selection_priority') or {}
 # Score remains the native strategy score. Auxiliary price factors only break
 # native-score ties; missing observations receive no fabricated positive score.
 return (-_finite(p.get('native_score')),-_finite(p.get('relative_strength_20'),-999),-_finite(p.get('ma20_slope'),-999),candidate['day'],candidate['symbol'])

def overlap(positions):
 grouped={}
 for row in positions:
  s=row['symbol'];g=grouped.setdefault(s,dict(symbol=s,managers=set(),market_value=0.0))
  g['managers'].add(row['manager']);g['market_value']+=_finite(row.get('market_value'))
 return [dict(symbol=g['symbol'],managers=sorted(g['managers']),market_value=round(g['market_value'],2)) for g in grouped.values() if len(g['managers'])>1]
