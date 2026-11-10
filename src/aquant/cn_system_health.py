"""Read-only health inspection; alerts are local state, never external messages."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from contextlib import closing
import json,sqlite3,os
CN=timezone(timedelta(hours=8))
def read(path):
 try:
  obj=json.loads(path.read_text(encoding='utf-8')) if path.stat().st_size<8_000_000 else {}
  return obj if isinstance(obj,dict) else {}
 except (OSError,ValueError):return {}
def age(now,stamp):
 try:return (now-datetime.fromisoformat(stamp)).total_seconds()
 except (ValueError,TypeError):return None
def assess(now,*,trading,tick,news,review,minute,reconciled,enabled):
 alerts=[]
 def add(code,level,message):alerts.append(dict(code=code,level=level,message=message))
 if not enabled:add('execution_disabled','error','四经理独立执行开关关闭，当前不会按经理生成新订单')
 if not reconciled:add('ledger_inconsistent','error','资金、批次与成交账本未通过一致性核对，需要检查')
 in_session=(9,33)<=(now.hour,now.minute)<(11,30) or (13,3)<=(now.hour,now.minute)<(15,0)
 if trading is True and in_session:
  elapsed=age(now,tick.get('checked_at'))
  if elapsed is None or elapsed<0 or elapsed>180:add('scheduler_stale','error','交易时段超过3分钟没有有效调度状态，需要检查服务器任务')
  elif tick.get('status') not in ('completed',):add('scheduler_not_completed','error','最近盘中调度未正常完成，请查看任务状态')
  for key,obj,limit,label in [('news_stale',news,600,'新闻采集'),('review_stale',review,1800,'公告正文审核')]:
   elapsed=age(now,obj.get('checked_at'))
   if elapsed is None or elapsed<0 or elapsed>limit:add(key,'warning',label+'状态长时间未更新，覆盖可能不足')
  for account in tick.get('accounts',[]):
   if account.get('mode')=='independent_managers' and account.get('fresh_symbols')==0:add('quotes_unavailable','error','本轮没有可用于执行的新鲜股票报价，系统不会虚构成交')
   if account.get('mode')=='independent_managers' and account.get('decision_audit',{}).get('status')=='unavailable':add('audit_unavailable','warning','交易任务已运行，但最近决策漏斗记录保存失败')
 if minute.get('status')=='permission_denied':add('minute_permission','warning','Tushare分钟参考接口无权限；执行报价与独立分钟研究源分别核验，不把接口名称当成数据成功')
 return alerts

def run(data=Path('data'),now=None):
 now=now or datetime.now(CN);market=((9,31)<=(now.hour,now.minute)<(11,30) or (13,1)<=(now.hour,now.minute)<(15,0));trading=False
 if market and now.weekday()<5:
  try:
   from aquant.cn_lab.shared import CachedTHS
   trading=now.date() in set(CachedTHS(timeout=6).trading_days())
  except Exception:trading=None
 error=None;reconciled=False
 try:
  from aquant.cn_manager_ownership import Ledger
  with closing(sqlite3.connect('file:'+str((data/'aquant.db').resolve())+'?mode=ro',uri=True,timeout=2)) as db:
   db.row_factory=sqlite3.Row;account=db.execute("SELECT id FROM paper_accounts WHERE name='system-paper-target-scenario-2026q3'").fetchone();reconciled=bool(account and Ledger(db).reconcile(account[0])['consistent'])
 except Exception as exc:error=type(exc).__name__
 alerts=assess(now,trading=trading,tick=read(data/'cn-intraday-status.json'),news=read(data/'cn-news-status.json'),review=read(data/'cn-event-review-status.json'),minute=read(data/'cn-tushare-status.json'),reconciled=reconciled,enabled=os.getenv('AQUANT_FOUR_MANAGERS_ENABLED','').lower() in ('true','1','yes'))
 if trading is None:alerts.append(dict(code='calendar_unverified',level='warning',message='交易日历暂无法核实，不凭工作日假定今天开市'))
 previous=read(data/'cn-system-health.json');old={x['code']:x for x in previous.get('alerts',[])};current={x['code']:x for x in alerts};history=previous.get('history',[])
 for code in sorted(set(old)^set(current)):history.append(dict(code=code,state='active' if code in current else 'resolved',at=now.isoformat(),message=(current.get(code) or old[code])['message']))
 result=dict(checked_at=now.isoformat(),status='error' if any(x['level']=='error' for x in alerts) else 'warning' if alerts else 'ok',trading_day=trading,ledger_reconciled=reconciled,alerts=alerts,history=history[-100:],error_type=error,notification='仅站内状态与变化记录，不发送外部消息')
 from aquant.cn_intraday_research import atomic
 atomic(data/'cn-system-health.json',result);return result
if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False))
