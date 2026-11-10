"""Shared A-share research attachments. No execution, model or network imports."""
from datetime import datetime,timedelta,timezone,time,date
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
import json,hashlib,sqlite3,math
CN=timezone(timedelta(hours=8));VERSION='shared-research-v1'
def dt(v):
 if isinstance(v,datetime):return v.replace(tzinfo=CN) if v.tzinfo is None else v.astimezone(CN)
 return dt(datetime.fromisoformat(str(v).replace('Z','+00:00')))
def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False,default=str)
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def url(v):
 try:
  p=urlsplit(str(v));q=[(k,x) for k,x in parse_qsl(p.query) if not k.lower().startswith('utm_')]
  return urlunsplit((p.scheme,p.netloc,p.path,urlencode(q),'')) if p.scheme=='https' and p.hostname and not p.username and not p.password else ''
 except ValueError:return ''
def published(v):
 if not v:return None
 # Date-only announcements are not assumed available at the start of that day.
 return dt(str(v)+'T23:59:59+08:00') if len(str(v))==10 else dt(v)
def normalize(e,seen):
 source=url(e.get('url') or e.get('source'));detail=str(e.get('detail') or (e.get('span') or {}).get('quote') or e.get('title') or '')
 if not detail or not source:return None
 explicit=e.get('first_seen_at') or e.get('available_at');first=dt(explicit or seen)
 pub=published(e.get('published_at') or e.get('published_date'));available=dt(e.get('available_at') or first)
 verified=e.get('document_status')=='verified' and e.get('kind')=='operating'
 verified_at=dt(e.get('verified_at') or available) if verified else None
 stance='support' if verified and e.get('positive') is True else 'refute' if verified and e.get('positive') is False else 'unknown'
 identity=dict(symbol=e.get('symbol'),source_id=e.get('document_id') or e.get('source_id') or source,fact_type=e.get('fact_type') or e.get('kind','citation'),period=e.get('reported_period_end'),detail=detail,values=e.get('values'),positive=e.get('positive'))
 return dict(id=digest(identity),source_id=str(identity['source_id']),source_url=source,source_type='official_report' if verified else e.get('source_type','citation'),symbol=e.get('symbol'),fact_type=identity['fact_type'],period=identity['period'],detail=detail[:2400],detail_sha256=digest(detail),values=e.get('values') or {},span=e.get('span') or {},published_at=pub.isoformat() if pub else None,first_seen_at=first.isoformat(),available_at=max(first,available,pub or first,verified_at or first).isoformat(),verified_at=verified_at.isoformat() if verified_at else None,verification_status='official_verified' if verified else e.get('verification_status','unverified'),stance=stance,missing_known_time=not bool(explicit),interpreted_claims=e.get('interpreted_claims') or [],relation_evidence_key=e.get('relation_evidence_key'))
def fingerprint(c):return digest({k:v for k,v in c.items() if k not in ('fingerprint','coverage','context_id','expectation_review','peer_comparison','review_scope','review_limitations','original_decision_id')})
def build_context(symbol,analysis,evidence,relations,cutoff,prior_units=None):
 cutoff=dt(cutoff);units={};duplicates=future=0;limitations=[];prior_units=prior_units or {}
 for raw in evidence:
  e=dict(raw);e.setdefault('symbol',symbol)
  if e['symbol']!=symbol:continue
  u=normalize(e,cutoff)
  if u is None:continue
  old=prior_units.get(u['id']) or []
  versions=([old] if isinstance(old,dict) else list(old))+[u]
  first=min(dt(v['first_seen_at']) for v in versions)
  visible=[]
  for version in versions:
   v=dict(version,first_seen_at=first.isoformat())
   if dt(v['available_at'])<=cutoff and dt(v['first_seen_at'])<=cutoff:visible.append(v)
  if dt(u['available_at'])>cutoff or dt(u['first_seen_at'])>cutoff:future+=1
  if not visible:continue
  u=max(visible,key=lambda v:dt(v['available_at']))
  if u['id'] in units:duplicates+=1;continue
  units[u['id']]=u
  if u['missing_known_time']:limitations.append('first_seen_newly_recorded')
 ordered=sorted(units.values(),key=lambda u:u['id']);support=[u['id'] for u in ordered if u['stance']=='support'];refute=[u['id'] for u in ordered if u['stance']=='refute'];unknown=[u['id'] for u in ordered if u['stance']=='unknown']
 groups={}
 for u in ordered:
  if u['stance']!='unknown':groups.setdefault((u['symbol'],u['fact_type'],u['period']),[]).append(u)
 conflicts=[]
 for key,g in sorted(groups.items(),key=repr):
  if {u['stance'] for u in g}=={'support','refute'}:conflicts.append(dict(metric=key[1],period=key[2],evidence_ids=[u['id'] for u in g],status='conflicting_observations_require_review'))
 mixed=bool(support and refute and not conflicts)
 safe_relations=[]
 for raw in relations:
  r=dict(raw)
  try:
   if dt(r['first_seen_at'])>cutoff or dt(r['available_at'])>cutoff:future+=1;continue
  except (KeyError,TypeError,ValueError):limitations.append('relation_known_time_unproven');continue
  keys={u.get('relation_evidence_key'):u['id'] for u in ordered if u.get('relation_evidence_key')}
  r['raw_evidence']=[keys[k] for k in r.get('raw_evidence',[]) if k in keys]
  if not r['raw_evidence']:r['verification_status']='pending_evidence'
  safe_relations.append(r)
 if not safe_relations:limitations.append('no_verified_theme_mapping')
 if not ordered:limitations.append('no_visible_source_evidence')
 close=(analysis.get('quote') or {}).get('latestClose') or (analysis.get('features') or {}).get('last_close')
 if not close:
  bars=analysis.get('bars') or [];close=bars[-1].get('close') if bars else None
 contract=analysis.get('contract') or {};stop=contract.get('invalidation_price') or contract.get('stop')
 try:close=float(close);close=close if math.isfinite(close) and close>0 else None
 except (TypeError,ValueError):close=None
 anchor=str(analysis.get('as_of') or analysis.get('data_as_of') or cutoff.date())[:10]
 expectation=dict(kind='research_expectation_not_trade_return',statement='后续5个完整交易日收盘不低于研究基准价，且未触及既有结构失效线',recorded_at=cutoff.isoformat(),anchor_day=anchor,start_after_day=max(anchor,cutoff.date().isoformat()),reference_close=close,invalidation_price=stop,horizon_sessions=5,expected_sessions=analysis.get('expected_sessions',[])[:5],calendar_source=analysis.get('calendar_source','not_recorded'),status='pending' if close else 'unavailable',not_a_buy_instruction=True)
 out=dict(schema_version=1,version=VERSION,mode='research_only',trade_authority=False,knowledge_cutoff=cutoff.isoformat(),bar_cutoff=anchor,entity=dict(symbol=symbol,name=analysis.get('name') or symbol,industry=analysis.get('industry') or 'unknown'),evidence_units=ordered,relations=sorted(safe_relations,key=lambda r:(r.get('target_id',''),r.get('id',''))),counterevidence=dict(supporting_ids=support,refuting_ids=refute,unknown_ids=unknown,conflicts=conflicts,mixed_metrics=mixed,conclusion='evidence_conflict' if conflicts else 'mixed_operating_evidence' if mixed else 'supporting_facts' if support else 'refuting_facts' if refute else 'evidence_insufficient',follow_up=['核对同指标、同报告期的原文与更正披露'] if conflicts else ['后续报告期核对收入、利润与经营兑现；未核验材料不作正面事实']),expectation=expectation,limitations=sorted(set(limitations)),coverage=dict(input_evidence=len(evidence),visible_units=len(ordered),unique_sources=len({u['source_id'] for u in ordered}),duplicates_removed=duplicates,excluded_future=future))
 out['fingerprint']=fingerprint(out);return out

def expectation_result(expectation,bars,as_of,calendar_evidence=None):
 cutoff=dt(as_of);kind='research_expectation_not_trade_return';horizon=expectation.get('horizon_sessions',5);ref=expectation.get('reference_close');start=date.fromisoformat(expectation['start_after_day']);selected={}
 expected=expectation.get('expected_sessions') or []
 def out(**values):return dict(kind=kind,calendar_sessions=expected,**values)
 if len(expected)<horizon and calendar_evidence:
  p=calendar_evidence
  try:
   valid=p.get('complete') is True and dt(p['checked_at'])<=cutoff and date.fromisoformat(p['coverage_from'])<=start
   if not valid:return out(status='insufficient_data',reason='calendar_evidence_not_visible_or_incomplete')
   expected=sorted(set(d for d in p['days'] if start<date.fromisoformat(d)<=cutoff.date()))[:horizon]
   if len(expected)<horizon:return out(status='not_due' if date.fromisoformat(p['coverage_through'])>=cutoff.date() else 'insufficient_data',reason='fewer_than_five_observed_sessions',observed_sessions=sum(str(r.get('date') or r.get('trade_date'))[:10] in expected for r in bars),required_sessions=horizon)
  except (KeyError,ValueError,TypeError):return out(status='insufficient_data',reason='calendar_evidence_invalid')
 if len(expected)!=horizon or expected!=sorted(set(expected)) or any(date.fromisoformat(d)<=start for d in expected):
  return out(status='not_due' if cutoff.date()<=start else 'insufficient_data',reason='expected_trading_calendar_not_recorded',observed_sessions=0)
 for raw in bars:
  day=str(raw.get('date') or raw.get('trade_date'))[:10]
  if day not in expected:continue
  try:
   d=date.fromisoformat(day);available=dt(raw.get('available_at') or (day+'T15:00:00+08:00'))
   if datetime.combine(d,time(15),CN)>cutoff or available>cutoff or raw.get('complete',True) is not True:continue
   c=float(raw['close']);low=float(raw.get('low',c))
   if min(c,low)<=0 or not all(map(math.isfinite,[c,low])):continue
   selected[day]=dict(day=day,close=c,low=low,low_known='low' in raw)
  except (ValueError,KeyError,TypeError):continue
 rows=[selected[k] for k in expected if k in selected];stop=expectation.get('invalidation_price')
 if ref is None:return out(status='insufficient_data',reason='reference_close_missing')
 if stop and any(r['low']<=float(stop) for r in rows):return out(status='invalidated',observed_sessions=len(rows),reason='frozen_invalidation_touched',intraday_execution_order_known=False)
 due=datetime.combine(date.fromisoformat(expected[-1]),time(15),CN)
 if len(rows)<horizon:return out(status='not_due' if cutoff<due else 'insufficient_data',observed_sessions=len(rows),required_sessions=horizon,missing_sessions=[d for d in expected if d not in selected])
 if stop and any(not r['low_known'] for r in rows):return out(status='insufficient_data',reason='daily_low_missing_cannot_exclude_invalidation')
 return out(status='supported' if rows[-1]['close']>=ref else 'refuted',observed_sessions=len(rows),reference_close=ref,final_close=rows[-1]['close'],research_price_change=rows[-1]['close']/ref-1,not_trade_pnl=True)

def calendar_proof(days,checked_at):
 days=sorted(set(str(d)[:10] for d in days));now=dt(checked_at)
 return dict(days=days,coverage_from=days[0] if days else now.date().isoformat(),coverage_through=now.date().isoformat(),checked_at=now.isoformat(),complete=bool(days),source='existing_shared_CachedTHS_trading_days')

def compare_contexts(contexts):
 themes=[];industries=[]
 for i,a in enumerate(contexts):
  for b in contexts[i+1:]:
   pair=[a['entity']['symbol'],b['entity']['symbol']]
   if pair[0]==pair[1]:continue
   if a['entity'].get('industry')==b['entity'].get('industry') and a['entity'].get('industry') not in (None,'unknown','未知'):industries.append(dict(symbols=pair,industry=a['entity']['industry'],same_theme_inferred=False))
   for r in a.get('relations',[]):
    for s in b.get('relations',[]):
     if r.get('verification_status')=='provider_claim' and s.get('verification_status')=='provider_claim' and r.get('target_id') and r.get('target_id')==s.get('target_id') and r.get('snapshot_id') and r.get('snapshot_id')==s.get('snapshot_id'):
      themes.append(dict(symbols=pair,entities=[a['entity'],b['entity']],sector_id=r['target_id'],snapshot_id=r['snapshot_id'],verification_status='provider_claim',officially_verified=False))
 return dict(same_theme=themes,same_industry=industries)

class ResearchNotes:
 """Append only attachments in the existing research_notes table."""
 def __init__(self,path):
  self.path=str(path)
  with closing(sqlite3.connect(self.path)) as db:
   db.execute('CREATE TABLE IF NOT EXISTS research_notes(id TEXT PRIMARY KEY,manager_id TEXT NOT NULL,symbol TEXT NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL)');db.execute('CREATE INDEX IF NOT EXISTS shared_research_note_lookup ON research_notes(manager_id,symbol,created_at)');db.commit()
 def _connect(self):return sqlite3.connect(self.path,timeout=5)
 def save(self,context,parent):
  key='shared-context:'+digest([parent,context['fingerprint']]);body=dict(kind='shared_research_context',parent_id=parent,context=context)
  with closing(self._connect()) as db:
   db.execute('INSERT OR IGNORE INTO research_notes VALUES(?,?,?,?,?)',(key,'shared_research',context['entity']['symbol'],context['knowledge_cutoff'],canonical(body)));db.commit()
  return key
 def load(self,key):
  with closing(self._connect()) as db:r=db.execute('SELECT payload FROM research_notes WHERE id=? AND manager_id=?',(key,'shared_research')).fetchone()
  return json.loads(r[0])['context'] if r else None
 def original(self,symbol,parent):
  with closing(self._connect()) as db:rows=db.execute("SELECT payload FROM research_notes WHERE manager_id='shared_research' AND symbol=? AND json_extract(payload,'$.parent_id')=? ORDER BY created_at LIMIT 1",(symbol,parent)).fetchall()
  for row in rows:return json.loads(row[0]).get('context')
  return None
 def followup(self,context,bars,proof,checked_at):
  outcome=expectation_result(context['expectation'],bars,checked_at,calendar_evidence=proof)
  window=set(outcome.get('calendar_sessions') or [])
  observations=[{k:r[k] for k in ('date','trade_date','open','high','low','close','available_at','complete') if k in r} for r in bars if str(r.get('date') or r.get('trade_date'))[:10] in window]
  body=dict(kind='shared_research_followup',context_id=context['context_id'],expectation_fingerprint=digest(context['expectation']),calendar_evidence=proof,observations=observations,outcome=outcome,reviewed_at=dt(checked_at).isoformat())
  key='shared-followup:'+digest([context['context_id'],str(checked_at)[:10],observations,(proof or {}).get('days'),outcome])
  with closing(self._connect()) as db:
   db.execute('INSERT OR IGNORE INTO research_notes VALUES(?,?,?,?,?)',(key,'shared_followup',context['entity']['symbol'],dt(checked_at).isoformat(),canonical(body)));db.commit()
  return dict(outcome,follow_up_id=key,reviewed_at=dt(checked_at).isoformat())
 def prior_units(self,symbol):
  with closing(self._connect()) as db:rows=db.execute("SELECT payload FROM research_notes WHERE manager_id='shared_research' AND symbol=? ORDER BY created_at DESC LIMIT 200",(symbol,)).fetchall()
  found={}
  for row in rows:
   for unit in (json.loads(row[0]).get('context') or {}).get('evidence_units',[]):
    group=found.setdefault(unit['id'],[])
    if not any(canonical(v)==canonical(unit) for v in group):group.append(unit)
  return found
 def recent(self,cutoff):
  with closing(self._connect()) as db:rows=db.execute("SELECT payload FROM research_notes WHERE manager_id='shared_research' AND created_at<=? ORDER BY created_at DESC LIMIT 200",(dt(cutoff).isoformat(),)).fetchall()
  seen=set();out=[]
  for row in rows:
   c=json.loads(row[0]).get('context') or {};symbol=c.get('entity',{}).get('symbol')
   if symbol and symbol not in seen and dt(c['knowledge_cutoff'])<=dt(cutoff):seen.add(symbol);out.append(c)
   if len(out)>=20:break
  return out
 def latest(self,symbol,parent=None):
  with closing(self._connect()) as db:rows=db.execute("SELECT id,payload FROM research_notes WHERE manager_id='shared_research' AND symbol=? ORDER BY created_at DESC LIMIT 100",(symbol,)).fetchall()
  for key,payload in rows:
   p=json.loads(payload)
   if parent is None or p.get('parent_id')==parent:return dict(p['context'],context_id=key)
  return None

def attach(path,symbol,analysis,evidence,cutoff,parent,external=False,completed_at=None):
 """Create a research attachment; never receives account/order/funding services."""
 store=ResearchNotes(path);provider={};relations=[];incoming=list(evidence);limitations=[]
 if True:
  try:
   from aquant.cn_shared_relations import PublicRelations
   provider=PublicRelations().company(symbol,cutoff,allow_network=external)
   relations=provider.get('relations',[]);incoming+=provider.get('evidence_units',[]);limitations+=provider.get('limitations',[])
   cutoff=completed_at or provider.get('knowledge_cutoff') or cutoff
  except Exception:limitations.append('provider_unavailable' if external else 'provider_not_cached')
 current=build_context(symbol,analysis,incoming,relations,cutoff,prior_units=store.prior_units(symbol))
 original=store.original(symbol,parent)
 if original:current['expectation']=original['expectation']
 current['limitations']=sorted(set(current['limitations']+limitations))
 current['technical_anchor']=dict(decision_id=analysis.get('id'),strategy=analysis.get('manager_id') or analysis.get('strategy_id'),strategy_version=analysis.get('strategy_version'),native_action=analysis.get('action'),native_score=analysis.get('score') if analysis.get('score') is not None else (analysis.get('features') or {}).get('score'),bar_count=len(analysis.get('bars') or []),bar_fingerprint=digest(analysis.get('bars') or []))
 current['source_runtime']={k:provider.get(k) for k in ('provider_status','network_calls','download_bytes','elapsed_ms','cache_stale','material_fact_count','processed_material_facts','unique_material_facts','material_duplicates_removed','material_facts_omitted') if k in provider}
 current['fingerprint']=fingerprint(current);key=store.save(current,parent);current=store.load(key);current['context_id']=key
 current['expectation_review']=store.followup(current,analysis.get('bars') or [],analysis.get('calendar_evidence'),cutoff)
 current['peer_comparison']=compare_contexts([current]+[c for c in store.recent(cutoff) if c['entity']['symbol']!=symbol]);current['peer_comparison']['scope']='仅截至本附件时点已缓存的最近20只研究，不代表全市场'
 return current

def attachment_ref(path,item,evidence,cutoff):
 try:
  c=attach(path,item['symbol'],item,evidence,cutoff,item['id']);return dict(context_id=c['context_id'],knowledge_cutoff=c['knowledge_cutoff'],coverage=c['coverage'],conclusion=c['counterevidence']['conclusion'],status='available',trade_authority=False)
 except Exception as exc:return dict(status='unavailable',error_type=type(exc).__name__,trade_authority=False)

def review_request(query):
 """Existing authenticated research router calls this; all writes are research notes."""
 from aquant import cn_manager_runtime as rt
 from aquant.cn_lab.shared import CachedTHS
 import re
 arg=lambda k:(query.get(k) or [''])[0] if isinstance(query.get(k,[]),list) else str(query.get(k) or '')
 symbol=arg('symbol').strip().upper();key=arg('context_id');decision_id=arg('decision_id');cut=arg('cutoff')
 if not re.fullmatch(r'\d{6}\.(SZ|SH)',symbol):raise ValueError('股票代码格式不正确')
 store=ResearchNotes(rt.dbpath());now=rt.now();cutoff=dt(cut) if cut else now
 if cutoff>now:raise ValueError('研究截止时间不能在未来')
 external=arg('external')=='1' and not cut
 if cut and not key:return dict(status='unavailable',mode='research_only',trade_authority=False,entity={'symbol':symbol},knowledge_cutoff=cutoff.isoformat(),limitations=['historical_research_snapshot_not_recorded'],evidence_units=[],relations=[])
 original=None
 if key:
  frozen=store.load(key)
  if not frozen or frozen['entity']['symbol']!=symbol:raise ValueError('研究附件不存在或股票不匹配')
  if not external:
   if dt(frozen['knowledge_cutoff'])>cutoff:raise ValueError('研究附件晚于所选截止时点')
   result=dict(frozen,context_id=key)
   if cut:
    result['expectation_review']=expectation_result(frozen['expectation'],[],cutoff);return result
   try:
    bars=rt.frame_loader(rt.latest_completed())(symbol).to_dict('records');days=CachedTHS(timeout=8).trading_days();checked=rt.now();result['expectation_review']=store.followup(result,bars,calendar_proof(days,checked),checked)
   except Exception:result['expectation_review']=dict(status='insufficient_data',kind='research_expectation_not_trade_return',reason='follow_up_bars_unavailable')
   result['peer_comparison']=compare_contexts([result]+[c for c in store.recent(cutoff) if c['entity']['symbol']!=symbol]);result['peer_comparison']['scope']='仅截至本附件时点已缓存的最近20只研究，不代表全市场'
   result['review_scope']='读取冻结研究附件；后续核对单独追加，不改写原决策'
   return result
 if decision_id:
  with rt.connect() as db:row=db.execute('SELECT payload FROM research_decisions WHERE id=? AND symbol=?',(decision_id,symbol)).fetchone()
  if row:original=json.loads(row[0])
 day=rt.latest_completed();rows,_=rt.universe(day);metadata=next((r for r in rows if r['symbol']==symbol),{})
 if not metadata:
  with rt.connect() as db:row=db.execute('SELECT * FROM paper_universe_rows WHERE symbol=? AND trade_date<=? ORDER BY trade_date DESC LIMIT 1',(symbol,day)).fetchone()
  if row:metadata=dict(row)
 analysis=dict(metadata,as_of=day,name=metadata.get('name') or (original or {}).get('name') or symbol,strategy_id=arg('strategy') or (original or {}).get('manager_id'))
 if original:analysis.update(id=original['id'],strategy_version=original.get('strategy_version'),contract=original.get('contract'),action=original.get('action'),features=original.get('features'))
 gaps=[]
 try:
  frame=rt.frame_loader(day)(symbol);analysis['bars']=frame.tail(70).to_dict('records');analysis['quote']=dict(latestClose=float(frame.iloc[-1]['close']))
 except Exception:gaps.append('shared_daily_bars_unavailable');analysis['bars']=[]
 if not original and analysis.get('bars') and analysis.get('strategy_id'):
  try:
   from aquant.cn_strategy_lab import evaluate_one
   fetch=rt.frame_loader(day);raw=evaluate_one(analysis['strategy_id'],frame,rt.benchmark_or_empty(fetch),metadata,day,rt.evidence(symbol,day+'T15:10:00+08:00'))
   analysis.update(contract=raw.get('contract'),strategy_version=raw.get('strategy_version'),features=raw.get('features'),action=raw.get('action'))
  except Exception:gaps.append('research_strategy_contract_unavailable')
 try:
  days=sorted({str(d)[:10] for d in CachedTHS(timeout=8).trading_days()});start=max(str(day),cutoff.date().isoformat());analysis['expected_sessions']=[d for d in days if d>start][:5];analysis['calendar_source']='existing_shared_CachedTHS_trading_days';analysis['calendar_evidence']=calendar_proof(days,rt.now())
 except Exception:gaps.append('shared_trading_calendar_unavailable')
 parent='current-review:'+symbol+':'+str(day)+':'+str(analysis.get('strategy_id') or 'shared')+(':'+decision_id if decision_id else '')
 previous=store.latest(symbol,parent)
 if not external and not cut and previous and (now-dt(previous['knowledge_cutoff'])).total_seconds()<300:
  return review_request(dict(query,context_id=[previous['context_id']]))
 if not cut:cutoff=rt.now()
 evidence=rt.evidence(symbol,cutoff.isoformat())
 result=attach(rt.dbpath(),symbol,analysis,evidence,cutoff,parent,external=external)
 # Source failures are explicit in the response, never a production veto.
 result['review_limitations']=gaps;result['review_scope']='补充研究；不改写原决策，不参与生产评分、下单或卖出';result['original_decision_id']=decision_id or None
 return result
