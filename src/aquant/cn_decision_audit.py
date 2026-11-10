"""Best-effort decision audit, separate from authoritative cash and fill ledger."""
import json,sqlite3,uuid
from collections import Counter
from contextlib import closing
from datetime import timedelta
MANAGERS=('trend_momentum','breakout','volume_trend','trend_repair')
MESSAGES={
 'history_unavailable':'日线历史尚未取得或无法解析，本轮不能核实策略条件',
 'native_signal_not_matched':'未达到这位经理的完整日线入场条件',
 'industry_outside_policy':'不属于当前科技或防御方向的可执行范围',
 'industry_unknown':'行业资料不足，无法复核行业与方向额度',
 'completed_daily_missing':'上一交易日完整日线缺失，不能用半天行情代替',
 'stale/future/invalid quote':'行情已过期、时间异常或价格无效',
 'chase exceeds 3 percent':'当前价格超过原信号参考价的追价上限（3%）',
 'manager has insufficient own cash':'所属经理剩余资金不足，不能借用其他经理资金',
 'account_cash_or_gross_cap':'现金安全余量或账户总仓位限制未通过',
 'holdings_cap':'股票种类数量已达到上限',
 'industry_cap':'同一行业持股种类已达到上限',
 'symbol_cap':'合并所有经理后，这只股票的总仓位超过上限',
 'sleeve_cap':'科技或防御方向的仓位额度已达到上限',
 'drawdown_latched':'组合回撤保护已锁定新增买入',
 'post_reservation_drawdown_stop':'计入交易费用和预留后触发回撤限制',
 'valuation_unverified':'部分持仓估值未核实，不能准确计算总风险',
 'ledger_adjustment_review':'账本存在需要核对的变动',
 'pending_market_unverified':'其他待执行买单的当前行情尚未完成核验',
 'price_limit':'达到涨跌停限制，不能假定可以买卖成交',
 'price_limit_unknown':'涨跌停价格资料不足',
 'suspended_or_unknown':'停牌、成交量或当前交易状态未确认',
 'manager_completed_signal_expired':'买入信号已过期，旧订单已取消',
 'existing_decision':'同一经理的这条信号已有订单，不重复生成',
 'fill_exceeds_frozen_reservation':'实际成交成本超过这笔订单预留的资金',
 'fill exceeds fee-inclusive reservation':'实际成交与费用超过原预留额度',
 'sell exceeds own T+1 lots':'所属经理符合 T+1 的可卖批次数量不足',
 't_plus_one_blocked':'符合 T+1 的可卖数量不足',
 'limit_up_buy_blocked':'达到涨停价，未假定能够排队买入',
 'limit_down_sell_blocked':'达到跌停价，未假定能够排队卖出',
 'execution_constraints_unavailable':'停牌或涨跌停限制资料缺失',
 'execution_price_unavailable':'当前可用成交价格缺失',
 'data_key_missing':'执行所需的数据字段缺失，需要核查',
 'execution_value_invalid':'执行数据格式或数值无效，需要核查',
 'early_right_repair_unconfirmed':'回撤后的早期右侧修复尚未确认',
 'relative_strength_insufficient':'相对基准指数的强度尚未达到修复条件',
 'prior_trend_or_material_adjustment_failed':'此前涨幅或回撤幅度不符合修复策略',
 'adverse_operating_evidence':'发现已核验的不利经营事实，不满足修复买入条件',
 'data_gap:available_operating_evidence_required':'缺少已核验且当前可用的经营事实，继续观察',
 'data_gap:aligned_benchmark_required':'缺少日期对齐的基准行情，无法核对相对强度',
 'data_gap:70_complete_sessions_required':'完整历史不足 70 个交易日，继续观察',
}
def human(code):return MESSAGES.get(code,'该项检查未通过，具体原始原因可展开核查')
def error_code(exc):
 from aquant.cn_manager_ownership import OwnershipError
 return str(exc)[:160] if isinstance(exc,OwnershipError) else 'data_key_missing' if isinstance(exc,KeyError) else 'execution_value_invalid'
class Audit:
 def __init__(self,account,now):self.account=account;self.now=now;self.run=uuid.uuid4().hex;self.rows={}
 def record(self,manager,symbol,stage,code='passed',note='',side='BUY',identity=None):
  self.rows[(manager,symbol,stage,side,identity)]=dict(order_id=identity,manager=manager,symbol=symbol,stage=stage,code=str(code)[:160],message=human(code) if code!='passed' else '通过',note=str(note)[:220],side=side)
 def summary(self):
  result={}
  for m in MANAGERS+('legacy',):
   rows=[r for r in self.rows.values() if r['manager']==m]
   counts={s:(sum(r['stage']==s and r['code']=='passed' for r in rows) if s in ('order','fill') else len({r['symbol'] for r in rows if r['side']=='BUY' and r['stage']==s and (s=='evaluated' or r['code']=='passed')})) for s in ['evaluated','data','signal','market','funding','order','fill']}
   reasons=Counter(r['code'] for r in rows if r['code']!='passed' and r['code']!='existing_decision')
   result[m]=dict(counts=counts,reasons=[dict(code=c,message=human(c),count=n) for c,n in reasons.most_common(10)])
  return dict(run_id=self.run,account_id=self.account,checked_at=self.now.isoformat(),scope='最近一轮：已取得输入的股票；本轮成交可包含之前的待执行单，不把各阶段计数当成同一批成交率',managers=result,sample=list(self.rows.values())[:500])
 def persist(self,path):
  result=self.summary()
  try:
   with closing(sqlite3.connect(str(path),timeout=2)) as db, db:
    db.execute('CREATE TABLE IF NOT EXISTS cn_decision_audit(run_id TEXT PRIMARY KEY,account_id INTEGER NOT NULL,checked_at TEXT NOT NULL,payload TEXT NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS cn_decision_audit_account_time ON cn_decision_audit(account_id,checked_at)')
    db.execute('INSERT INTO cn_decision_audit VALUES(?,?,?,?)',(self.run,self.account,self.now.isoformat(),json.dumps(result,ensure_ascii=False)))
    db.execute('DELETE FROM cn_decision_audit WHERE checked_at<?',((self.now-timedelta(days=10)).isoformat(),))
   return dict(status='ok',run_id=self.run)
  except Exception as exc:return dict(status='unavailable',error_type=type(exc).__name__)
