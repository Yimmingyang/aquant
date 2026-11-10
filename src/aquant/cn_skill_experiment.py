"""Read-only native-first arbitration and bounded skill ablations, never orders."""
from datetime import datetime,timezone
import json,math,hashlib
VERSION='native_first_shadow_v1'
ROLES={
 '双均线趋势策略':'trend_confirmation_observer','RSI 反转策略':'timing_observer_no_exit_authority',
 '进攻型多因子':'overlap_research_only','中期动量轮动':'momentum_tiebreak_experiment',
 '成长质量':'requires_verified_financial_inputs','盈利改善':'requires_verified_financial_inputs',
 '低估值质量':'requires_verified_financial_inputs','小盘动量增强':'requires_verified_market_cap',
 '红利低波':'risk_sizing_research_not_growth_veto','行业轮动':'requires_industry_relative_strength',
 'ETF趋势轮动':'independent_sleeve_research','市场状态配置':'requires_broad_market_state',
 'GitHub 动量因子':'momentum_tiebreak_experiment','GitHub 低波动因子':'risk_sizing_research_not_growth_veto',
 'GitHub 量价技术评分':'overlap_research_only','GitHub Skills 技术融合':'shadow_only',
}
def arbitrate_advisories(native,advisories):
 by_symbol={}
 for item in sorted(native,key=lambda r:-float(r['score'])):by_symbol.setdefault(item['symbol'],item)
 result=[]
 for symbol,item in by_symbol.items():
  related=[r for r in advisories if r.get('symbol')==symbol]
  result.append({'symbol':symbol,'owner':item.get('strategy'),'primary_intent':'native_entry_candidate','decision_authority':'native_plus_independent_execution_guard','observer_conflicts':sum(r.get('direction') in ('sell','avoid','down') for r in related),'advisories':related,'orders_created':0})
 return result

def build_experiment(native,skills,as_of,max_position=.1):
 ordered=sorted([dict(r) for r in native],key=lambda r:(-float(r['score']),r['symbol']));base=[r['symbol'] for r in ordered]
 ranked=[];groups=[];i=0;band=2.0
 while i<len(ordered):
  group=[ordered[i]];top=float(ordered[i]['score']);i+=1
  while i<len(ordered) and top-float(ordered[i]['score'])<=band:group.append(ordered[i]);i+=1
  complete=all(isinstance(skills.get(r['symbol'],{}).get('momentum'),(int,float)) and math.isfinite(skills[r['symbol']]['momentum']) for r in group)
  alternative=sorted(group,key=lambda r:(-skills[r['symbol']]['momentum'],-float(r['score']),r['symbol'])) if complete else group
  ranked.extend(r['symbol'] for r in alternative);groups.append({'symbols':[r['symbol'] for r in group],'factor_complete':complete})
 caps={};missing=[]
 for r in ordered:
  atr=skills.get(r['symbol'],{}).get('atr_pct')
  if isinstance(atr,(int,float)) and math.isfinite(atr) and atr>0:caps[r['symbol']]=round(max_position*min(1.,.025/atr),6)
  else:caps[r['symbol']]=None;missing.append(r['symbol'])
 variants={'native':{'ranking':base,'weight_cap':max_position},'momentum_tiebreak':{'ranking':ranked,'score_band':band,'groups':groups},'volatility_sizing':{'ranking':base,'weight_caps':caps,'atr_reference_pct':.025},'combined':{'ranking':ranked,'weight_caps':caps}}
 return {'version':VERSION,'as_of':str(as_of),'mode':'shadow','orders_created':0,'native_eligibility_unchanged':True,'validation_status':'collecting_shadow_samples','variants':variants,'missing_atr_symbols':missing,'roles':ROLES,'arbitration':arbitrate_advisories(ordered,[]),'performance_claim':None,'experiment_parameters_not_live_policy':{'score_band':band,'atr_reference_pct':.025},'sources':[{'url':'https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/portfolio-construction/key-concepts','use':'explicit_source_and_ownership_arbitration'},{'url':'https://github.com/hudson-and-thames/meta-labeling','use':'primary_direction_secondary_quality_and_size_separation'},{'url':'https://github.com/microsoft/qlib/blob/main/qlib/contrib/strategy/signal_strategy.py','use':'ranking_and_turnover_control_reference_not_installed'}]}

def record_experiment(store,account_id,as_of,native_signals,assessment):
 rows=[];skills={};advisories=[]
 for symbol,frame,choice in native_signals:rows.append({'symbol':symbol,'score':float(choice['score']),'strategy':choice['strategy']})
 for row in (assessment or {}).get('candidates',[]):
  if not row.get('eligible'):continue
  f=row.get('features',{});ma=f.get('atr')
  if isinstance(f.get('rsi'),(float,int)):
   advisories.append({'symbol':row['symbol'],'strategy':'RSI 反转策略','direction':'sell' if f['rsi']>=70 else 'buy' if f['rsi']<=30 else 'abstain','value':f['rsi'],'authority':'observer_only','reason':'RSI极值只作时机研究，不接管原生趋势仓位'})
  if isinstance(row.get('components',{}).get('low_vol'),(float,int)):
   advisories.append({'symbol':row['symbol'],'strategy':'GitHub 低波动因子','direction':'avoid' if row['components']['low_vol']<40 else 'abstain','value':row['components']['low_vol'],'authority':'observer_only','reason':'低波动偏好不构成成长股买入否决'})
  # ATR denominator must be actual observed close, not a smoothed average.
  frame=next((fr for symbol,fr,c in native_signals if symbol==row['symbol']),None)
  close=float(frame.iloc[-1]['close']) if frame is not None else 0
  skills[row['symbol']]={'momentum':row.get('components',{}).get('momentum'),'atr_pct':float(ma)/close if isinstance(ma,(float,int)) and close>0 else None}
 result=build_experiment(rows,skills,as_of)
 result["arbitration"]=arbitrate_advisories(rows,advisories)
 result.update(input_hash=(assessment or {}).get('input_hash'),captured_at=datetime.now(timezone.utc).isoformat(),scope='eligible_native_candidates_only_not_portfolio_backtest')
 payload=json.dumps(result,ensure_ascii=False,allow_nan=False)
 with store._connect() as db:
  db.execute('CREATE TABLE IF NOT EXISTS paper_skill_experiments(account_id INTEGER,as_of TEXT,version TEXT,captured_at TEXT,payload TEXT,PRIMARY KEY(account_id,as_of,version))')
  # One fixed experiment per completed day; preserve prior version rather than overwrite it.
  db.execute('INSERT OR IGNORE INTO paper_skill_experiments VALUES(?,?,?,?,?)',(account_id,str(as_of),VERSION,result['captured_at'],payload))
 return result
