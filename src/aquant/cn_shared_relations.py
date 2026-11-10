"""Anonymous, bounded public relationship research. Never imported by execution.
Contract reference: MobiusQuant/Gendangzou-skill (Apache-2.0); no upstream code copied.
"""
from datetime import datetime
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlencode,parse_qs,urlsplit
import json,re,time
from aquant.cn_shared_research import dt,url,digest,canonical
BASE='https://api.mobiusquant.ai';PREFIX='/api/gendangzou';MAX_BYTES=262144
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None

def normalize_relations(symbol,company,materials,first_seen,cutoff):
 out=dict(relations=[],evidence_units=[],limitations=[]);snapshot=company.get('snapshot') or {};sid=snapshot.get('snapshot_id');cutoff=dt(cutoff);seen=dt(first_seen)
 try:known=max(seen,dt(snapshot['published_at']))
 except (KeyError,ValueError,TypeError):out['limitations'].append('provider_snapshot_time_missing');return out
 if not sid:out['limitations'].append('provider_snapshot_missing');return out
 if known>cutoff:out['limitations'].append('provider_snapshot_not_known_at_cutoff');return out
 common_mismatch=bool(materials.get('snapshot') and materials['snapshot'].get('snapshot_id')!=sid)
 if common_mismatch:out['limitations'].append('provider_snapshot_mismatch')
 units={};processed=0
 for rel in (company.get('items') or [])[:3]:
  rid=str(rel.get('relation_id') or '')
  if not rid or rel.get('stock_code') not in (None,symbol[:6]) or not rel.get('sector_id'):continue
  payload=materials.get(rid,materials if 'items' in materials else {})
  material_snapshot=payload.get('snapshot') or {};rows=payload.get('items') or []
  if rows and material_snapshot.get('snapshot_id')!=sid:out['limitations'].append('provider_snapshot_mismatch');rows=[]
  edge_ids=[]
  for material in rows[:2]:
   source=url(material.get('url'));document=str(material.get('document_id') or material.get('material_key') or source)
   if not source:continue
   announcement=parse_qs(urlsplit(source).query).get('announcementId')
   source_id='cninfo:'+announcement[0] if announcement and urlsplit(source).hostname in ('www.cninfo.com.cn','static.cninfo.com.cn') else document
   for f in (material.get('facts') or [])[:12]:
    quote=str(f.get('quote') or '')
    if not quote:continue
    processed+=1
    raw=dict(symbol=symbol,kind='citation',positive=None,verification_status='provider_claim',source_type='provider_relation_material',source_id=source_id,document_id=source_id,provider_document_id=document,url=source,published_at=material.get('publish_date') or material.get('evidence_date'),first_seen_at=seen.isoformat(),available_at=known.isoformat(),reported_period_end=material.get('report_period'),fact_type='provider_'+str(f.get('fact_type') or 'business'),detail=quote[:2400],provider_fact_id=f.get('evidence_id'),interpreted_claims=[str(f.get(k) or '')[:600] for k in ('fact_summary','relationship_logic','mapping_conclusion','boundary_note')])
    key=digest([source_id,raw['fact_type'],raw['reported_period_end'],quote]);raw['relation_evidence_key']=key;units.setdefault(key,raw);edge_ids.append(key)
  out['relations'].append(dict(id=rid,target_id=str(rel['sector_id']),target_name=str(rel.get('sector_name') or ''),relation_type=rel.get('relation_type','unknown'),status=rel.get('status'),snapshot_id=sid,snapshot_published_at=snapshot.get('published_at'),source='MobiusQuant Gendangzou public API',source_url=BASE+PREFIX+'/companies/'+symbol[:6]+'/sectors',raw_evidence=sorted(set(edge_ids)),published_at=snapshot.get('published_at'),first_seen_at=seen.isoformat(),available_at=known.isoformat(),provider_first_seen=rel.get('first_seen'),confidence=rel.get('confidence'),confidence_origin='provider_not_official_verification',verification_status='provider_claim' if edge_ids else 'pending_evidence',extracted_facts=str((rel.get('mapping_explanation') or {}).get('fact') or '')[:600],interpreted_claims={k:v for k,v in (rel.get('mapping_explanation') or {}).items() if k!='fact'},officially_verified=False))
 out['evidence_units']=list(units.values());out['material_fact_count']=sum(len((m.get('facts') or [])) for p in materials.values() if isinstance(p,dict) for m in (p.get('items') or []));out['unique_material_facts']=len(units)
 out['processed_material_facts']=processed;out['material_duplicates_removed']=processed-len(units);out['material_facts_omitted']=max(0,out['material_fact_count']-processed)
 if not out['relations']:out['limitations'].append('provider_no_mapping')
 if any(r['verification_status']=='pending_evidence' for r in out['relations']):out['limitations'].append('provider_relation_materials_incomplete')
 return out

class PublicRelations:
 def __init__(self,cache=None,timeout=2.5,budget=7):
  self.cache=cache;self.timeout=timeout;self.budget=budget;self.calls=0;self.bytes=0;self.started=0
 def _fetch(self,path):
  remaining=self.budget-(time.monotonic()-self.started)
  if remaining<=0 or self.calls>=3:raise TimeoutError('relationship_budget_exhausted')
  self.calls+=1
  try:
   request=Request(BASE+path,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
   with build_opener(NoRedirect()).open(request,timeout=min(self.timeout,remaining)) as response:
    raw=response.read(MAX_BYTES+1);self.bytes+=len(raw)
   if len(raw)>MAX_BYTES:return dict(status='response_too_large',payload={})
   return dict(status='ok',payload=json.loads(raw),first_seen_at=datetime.now().astimezone().isoformat())
  except HTTPError as e:
   body=e.read(1000).decode('utf8','replace');status='auth_required' if 'AUTH_REQUIRED' in body else 'rate_limited' if e.code==429 or 'RATE_LIMITED' in body else 'http_'+str(e.code)
   return dict(status=status,payload={})
 def _read(self,path,network):
  key='shared-relation-v1:'+digest(path);old=self.cache.peek(key)
  if old and not old['meta']['stale']:return old['data'],old['meta']
  if not network:return (old['data'] if old else dict(status='not_cached',payload={})),dict(stale=True)
  try:
   value=self.cache.cached(key,lambda:self._fetch(path),3600);return value['data'],value['meta']
  except Exception:return (old['data'] if old else dict(status='source_unavailable',payload={})),dict(stale=True,error='source_unavailable')
 def company(self,symbol,cutoff,allow_network=False):
  if not re.fullmatch(r'\d{6}\.(SH|SZ)',symbol):raise ValueError('invalid_public_stock_code')
  self.started=time.monotonic();self.calls=0;self.bytes=0
  if self.cache is None:
   from aquant.cn_lab.store import CNLabStore
   self.cache=CNLabStore()
  # Historical replay never goes to a current external provider.
  historical=dt(cutoff).date()<datetime.now(dt(cutoff).tzinfo).date();network=allow_network and not historical
  query=urlencode(dict(detail='compact',as_of=dt(cutoff).date().isoformat(),page_size=3));path=PREFIX+'/companies/'+symbol[:6]+'/sectors?'+query
  item,meta=self._read(path,network);company=item.get('payload') or {};materials={};gaps=[];sid=(company.get('snapshot') or {}).get('snapshot_id')
  if item.get('status')!='ok':gaps.append('provider_'+str(item.get('status')))
  if meta.get('stale'):gaps.append('provider_cache_stale')
  seen=item.get('first_seen_at') or dt(cutoff).isoformat()
  if historical and not company:gaps.append('historical_relation_snapshot_not_recorded')
  if sid:
   for relation in (company.get('items') or [])[:2]:
    rid=str(relation.get('relation_id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,128}',rid):continue
    mpath=PREFIX+'/company-sector-relations/'+rid+'/evidence-materials?'+urlencode(dict(snapshot_id=sid,detail='compact',page_size=1))
    material,mmeta=self._read(mpath,network);materials[rid]=material.get('payload') or {}
    if material.get('first_seen_at'):seen=max(dt(seen),dt(material['first_seen_at'])).isoformat()
    if material.get('status')!='ok':gaps.append('provider_material_'+str(material.get('status')))
    if mmeta.get('stale'):gaps.append('provider_material_cache_stale')
  effective_cutoff=max(dt(cutoff),datetime.now().astimezone()) if network else dt(cutoff)
  result=normalize_relations(symbol,company,materials,seen,effective_cutoff);result['knowledge_cutoff']=effective_cutoff.isoformat()
  result['limitations']=sorted(set(result['limitations']+gaps));result['provider_status']=item.get('status');result['cache_stale']=meta.get('stale',False);result['network_calls']=self.calls;result['download_bytes']=self.bytes;result['elapsed_ms']=round((time.monotonic()-self.started)*1000,2)
  return result
