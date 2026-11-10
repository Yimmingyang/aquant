"""Offline frozen-research replay and deterministic de-identification; no model calls."""
import copy,json,re,argparse,sqlite3
from contextlib import closing
from aquant.cn_shared_research import fingerprint,digest,canonical,expectation_result,dt

def replay(context):
 if context.get('fingerprint')!=fingerprint(context):raise ValueError('research_snapshot_fingerprint_mismatch')
 cutoff=dt(context['knowledge_cutoff'])
 for u in context['evidence_units']:
  if dt(u['available_at'])>cutoff or dt(u['first_seen_at'])>cutoff:raise ValueError('future_evidence_in_frozen_context')
 return dict(version=context['version'],fingerprint=context['fingerprint'],knowledge_cutoff=context['knowledge_cutoff'],evidence_ids=sorted(u['id'] for u in context['evidence_units']),counterevidence=context['counterevidence'],expectation=context['expectation'],trade_authority=False,network_calls=0)

def replay_followup(context,followup):
 replay(context)
 if followup.get('expectation_fingerprint')!=digest(context['expectation']):raise ValueError('followup_expectation_mismatch')
 result=expectation_result(context['expectation'],followup.get('observations',[]),followup['reviewed_at'],calendar_evidence=followup.get('calendar_evidence'))
 if canonical(result)!=canonical(followup['outcome']):raise ValueError('followup_replay_mismatch')
 return result

def blind_export(context):
 replay(context);aliases={};entity=context['entity'];names=[str(entity.get('symbol','')),str(entity.get('symbol','')).split('.')[0],str(entity.get('name',''))]
 for i,n in enumerate(dict.fromkeys(names)):
  if n:aliases[n]='ENTITY_'+str(i+1)
 dates={};tokens=[]
 def gather(v):
  if isinstance(v,dict):
   for k,x in v.items():
    if k in ('source_id','source_url','source','url','snapshot_id','target_id','id','provider_document_id','provider_fact_id','context_id') and isinstance(x,str) and x:aliases[x]='REF_'+digest([context['fingerprint'],x])[:12]
    gather(k);gather(x)
  elif isinstance(v,list):
   for x in v:gather(x)
  elif isinstance(v,str):tokens.extend(re.findall(r'20\d{2}[-/]\d{2}[-/]\d{2}|20\d{2}年\d{1,2}月\d{1,2}日|20\d{6}|20\d{2}年?',v))
 gather(context)
 for i,t in enumerate(sorted(set(tokens))):dates[t]='DAY_'+str(i+1)
 def transform(v):
  if isinstance(v,dict):return {str(transform(k)):transform(x) for k,x in v.items()}
  if isinstance(v,list):return [transform(x) for x in v]
  if isinstance(v,str):
   for old,new in sorted({**dates,**aliases}.items(),key=lambda x:-len(x[0])):v=v.replace(old,new)
   return v
  return v
 masked=transform(context);masked.pop('fingerprint',None);masked['blind_fingerprint']=digest(masked);masked['mask_scope']='known_subject_and_structured_source_identifiers; other entities in quoted text require manual review';masked['warning']='日期与已知实体遮罩用于离线研究审计；不证明模型不存在历史记忆，不是收益回测';return masked

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--db',required=True);parser.add_argument('--context-id',required=True);parser.add_argument('--output',required=True);parser.add_argument('--masked',action='store_true');parser.add_argument('--follow-up-id');args=parser.parse_args()
 with closing(sqlite3.connect('file:'+args.db+'?mode=ro',uri=True)) as db:
  row=db.execute("SELECT payload FROM research_notes WHERE id=? AND manager_id='shared_research'",(args.context_id,)).fetchone()
 if not row:raise ValueError('unknown_research_context')
 ctx=json.loads(row[0])['context'];result=blind_export(ctx) if args.masked else replay(ctx)
 if args.follow_up_id:
  with closing(sqlite3.connect('file:'+args.db+'?mode=ro',uri=True)) as db:r=db.execute("SELECT payload FROM research_notes WHERE id=? AND manager_id='shared_followup'",(args.follow_up_id,)).fetchone()
  if not r:raise ValueError('unknown_followup')
  followup=json.loads(r[0])
  if followup['context_id']!=args.context_id:raise ValueError('followup_context_mismatch')
  observed=replay_followup(ctx,followup)
  if args.masked:
   combined=dict(ctx,followup=followup);combined['fingerprint']=fingerprint(combined);result=blind_export(combined)
  else:result['followup_replay']=observed
 from pathlib import Path
 Path(args.output).write_text(canonical(result),encoding='utf-8');print(canonical(dict(output=args.output,network_calls=0,trade_authority=False)))
if __name__=='__main__':main()
