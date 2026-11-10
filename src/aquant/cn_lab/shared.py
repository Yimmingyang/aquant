"""Single persistent THS request cache used by API, observer and daily worker."""
import hashlib,json
from datetime import datetime
from zoneinfo import ZoneInfo

def calendar_day():return datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()

from aquant.data.providers import ThsFinancialApiProvider
from .store import CNLabStore

class CachedTHS(ThsFinancialApiProvider):
 def _get(self,path,params):
  self.timeout=min(float(self.timeout),8)
  identity=[path,params]
  if '/calendar/' in path:identity.append(calendar_day())
  key='ths:'+hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
  ttl=86400 if '/meta/' in path or '/calendar/' in path else 300 if '/historical' in path else 90
  result=CNLabStore().cached(key,lambda:super(CachedTHS,self)._get(path,params),ttl)
  return result['data']

def record_paper_shadow(account,day,frames,native_signals,store_path):
 from .strategies import assess_frames
 result=assess_frames(frames,day)
 result.update(mode='shadow',orders_created_by_new_strategies=False,execution='confirmed_close_next_available_open',native_candidates=[{'symbol':s,'strategy':c.get('strategy'),'score':c.get('score'),'reason':c.get('reason')} for s,f,c in native_signals])
 lab=CNLabStore();lab.shadow(account,str(day),result)
 return result
