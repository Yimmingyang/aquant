"""Immutable explanatory evidence for original paper exit orders."""
import json,hashlib
from aquant.cn_exit_batches import MARKER
LABELS={'initial_stop':'跌至原始止损线','initial_protection':'跌至原始止损线','trailing_protection':'跌至已生效的利润保护线','fixed_take':'达到原合同固定止盈位','daily_ma_20':'上一完整日线收盘跌破20日均线','daily_ma_60':'上一完整日线收盘跌破60日均线','repair_adverse_operating_evidence':'修复策略出现已核验负面经营事实','repair_close_below_invalidation':'修复结构按完整日线确认失效','repair_prior_peak_reached':'达到修复策略原前高目标','repair_time_expiry':'修复策略原合同持有期限已到'}
LABELS.update(profit_protect_line='跌至已生效的部分利润保护线，按保护份额卖出',trend_core_line='跌至已生效的趋势底仓保护线',original_hard_stop='跌至原始硬止损线',significant_profit_activated='已达到显著盈利门槛',migration_observed='开始记录可信报价，迁移前高点不回填',price_coordinate_factor_changed='复权因子变化，保护暂停等待核验')
LABELS.update(soft_signal_hold='软弱化信号继续观察，未确认结构失效',confirmed_structure_exit='原策略结构已确认失效',volume_price_weak='闭合量价出现弱化，收紧部分保护',entry_atr_unavailable='入场波动依据不足，保留已生效保护线',no_exit_trigger='未触发退出',missing_official_atr='缺少完整日线波动依据，保留已生效保护线')

def explain(reasons):
 return '；'.join(dict.fromkeys(LABELS.get(str(x),str(x) if any('\u4e00'<=c<='\u9fff' for c in str(x)) else '退出依据待核验') for x in reasons))
def record_exit(db,order_id,c,now):
 db.execute('CREATE TABLE IF NOT EXISTS fm_exit_decisions(order_id INTEGER PRIMARY KEY,at TEXT NOT NULL,payload TEXT NOT NULL,hash TEXT NOT NULL)')
 for op in ('UPDATE','DELETE'):db.execute("CREATE TRIGGER IF NOT EXISTS fm_exit_decisions_no_"+op.lower()+" BEFORE "+op+" ON fm_exit_decisions BEGIN SELECT RAISE(ABORT,'immutable exit decision');END")
 obj=dict(order_id=order_id,manager=c['manager'],symbol=c['symbol'],selected_lots=c['selected_lots'],reasons=c['exit_reasons'],explanation=explain(c['exit_reasons']),quote_price=c['reference'],quote_time=c['source_time'],decision_time=now.isoformat(),initial_stop=c['contract'].get('stop'),effective_stop=c.get('effective_stop'),exit_policy_version=(c['contract'].get('exit_policy') or {}).get('version'))
 raw=json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False);h=hashlib.sha256(raw.encode()).hexdigest();old=db.execute('SELECT hash,payload FROM fm_exit_decisions WHERE order_id=?',(order_id,)).fetchone()
 if old:
  if hashlib.sha256(old[1].encode()).hexdigest()!=old[0]:raise ValueError('exit_decision_integrity')
  prior=json.loads(old[1]);prior.pop('decision_time',None);current=dict(obj);current.pop('decision_time',None)
  if prior!=current:raise ValueError('exit_decision_replay_conflict')
  return
 db.execute('INSERT OR IGNORE INTO fm_exit_decisions VALUES(?,?,?,?)',(order_id,now.isoformat(),raw,h))
 db.execute('UPDATE paper_orders SET reason=? WHERE id=?',(obj['explanation']+'；触发报价 '+str(c['reference'])+'；行情时间 '+c['source_time']+' · '+MARKER,order_id))
