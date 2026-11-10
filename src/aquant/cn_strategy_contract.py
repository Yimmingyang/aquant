"""Explicit automatic vs research contracts. No learned weight or dynamic priority."""
from copy import deepcopy
VERSION='cn_rules_v1'
RULES={
 'A股趋势动量策略':{'parameters':{'breakout_window':20,'ma_fast':20,'ma_slow':60,'volume_window':20,'volume_ratio_min':1.2},'stop_loss_pct':.08,'take_profit_pct':.18,'conditions':'完整日线收盘 > 前20日高点；收盘 > MA20 > MA60；量比 ≥ 1.2'},
 '突破策略':{'parameters':{'breakout_window':20,'ma_fast':20,'ma_slow':60,'volume_window':20,'volume_ratio_min':1.,'ma_tolerance':.98},'stop_loss_pct':.07,'take_profit_pct':.15,'conditions':'完整日线收盘 > 前20日高点；量比 ≥ 1.0；MA20 ≥ MA60×0.98'},
 '放量趋势策略':{'parameters':{'ma_fast':20,'volume_window':20,'volume_ratio_min':1.5},'stop_loss_pct':.08,'take_profit_pct':.16,'conditions':'完整日线收盘 > MA20；量比 ≥ 1.5；不强制创新高'},
}
def risk_policy():return {n:{k:v[k] for k in ('stop_loss_pct','take_profit_pct')} for n,v in RULES.items()}
def automatic_contract():
 result={'version':VERSION,'scope':'automatic','strategies':[dict(deepcopy(r),name=n) for n,r in RULES.items()],'timezone':'Asia/Shanghai','signal_period':'completed_daily','signal_aggregation':'mean_of_triggered_native_strategies','risk_attribution':'highest_native_score','github_mode':'shadow','execution':'previous_trading_day_signal_current_quote_confirmation','quote_max_age_seconds':90,'chase_limit_pct':.03,'daily_after':'15:10','intraday_windows':['09:31–11:29','13:01–14:59'],'drawdown_threshold':.20,'industry_max_symbols':2,'news_trade_authority':False}
 from aquant.cn_manager_runtime import dbpath,account_name
 import sqlite3
 from contextlib import closing
 from aquant.cn_manager_capacity import policy
 from pathlib import Path
 path=Path(dbpath())
 if not path.exists():return result
 with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True)) as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_accounts'").fetchone():return result
  account=db.execute('SELECT id FROM paper_accounts WHERE name=?',(account_name(),)).fetchone()
  if account:
   capacity=policy(db,account[0])
   if capacity:result['capital_policy']=capacity
 return result

def annotate_catalog(rows):
 out=[]
 for original in rows:
  r=dict(original);n=r['name']
  if n in RULES:
   r['execution_role']='native_entry';r['automatic_rule']=dict(deepcopy(RULES[n]),version=VERSION)
   research={'突破策略':{'breakout_window':20},'放量趋势策略':{'price_window':5,'volume_window':10,'volume_ratio_min':1.6},'A股趋势动量策略':{'breakout_window':20,'ma_fast':20,'ma_slow':60,'volume_ratio_min':1.2,'volume_baseline':'rolling20_including_current'}}[n]
   r['research_parameters']=research
   r['description']='自动：'+RULES[n]['conditions']+'。手动研究不下单；研究参数与自动规则分别展示。'
   r['signals']=[RULES[n]['conditions'],'止损 '+str(int(RULES[n]['stop_loss_pct']*100))+'% / 止盈 '+str(int(RULES[n]['take_profit_pct']*100))+'%','手动研究参数：'+str(research)]
  elif n.startswith('GitHub '):r['execution_role']='shadow'
  elif r.get('market') not in ('us','US','美股'):r['execution_role']='research_only'
  out.append(r)
 return out
