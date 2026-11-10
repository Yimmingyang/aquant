"""Classify verified non-applicability without fabricating bars or qualification."""
import json
from datetime import datetime

def annotate(rows,db,day):
 tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")};suspended=set()
 if 'repair_suspensions' in tables:
  cached=db.execute('SELECT payload FROM repair_suspensions WHERE day=?',(day,)).fetchone()
  if cached:suspended={r['ts_code'] for r in json.loads(cached[0]) if r.get('suspend_type')=='S' and not r.get('suspend_timing')}
 out=[]
 for source in rows:
  row=dict(source)
  if row.get('status')!='missing_data':out.append(row);continue
  symbol=row['symbol'];bars=db.execute('SELECT d.day,f.factor FROM daily d LEFT JOIN factors f ON f.symbol=d.symbol AND f.day=d.day WHERE d.symbol=? AND d.day<=? ORDER BY d.day',(symbol,day)).fetchall();last=bars[-1][0] if bars else None
  if symbol in suspended and last!=day:
   row.update(status='not_applicable',availability_kind='suspended',action='unavailable',qualified=False,technical_match=False,reason='当日全天停牌（Tushare已确认），没有当日成交日线，暂不参加本日形态筛选；复牌并形成有效日线后自动复查。最近有行情日期：'+str(last or '暂无'),missing_data=[])
  else:
   try:
    listed=datetime.strptime(str(row.get('list_date')),'%Y%m%d').date().isoformat();expected=[r[0] for r in db.execute("SELECT day FROM raw_days WHERE kind='daily' AND day>=? AND day<=? ORDER BY day",(listed,day))]
    actual=[r[0] for r in bars if r[0]>=listed]
    if last==day and 0<len(actual)<70 and actual==expected and all(r[1] is not None and float(r[1])>0 for r in bars):
     reason=f'新上市历史不足：{listed}上市，已有{len(actual)}/70根完整日线，还需至少{70-len(actual)}个有成交的交易日；后台每天自动复查，不补造上市前行情。'
     row.update(status='not_applicable',availability_kind='insufficient_history',action='unavailable',qualified=False,technical_match=False,available_bars=len(actual),required_bars=70,remaining_bars=70-len(actual),reason=reason,missing_data=[])
   except (ValueError,TypeError):pass
  if row.get('status')=='missing_data':
   row['reason']=str(row.get('reason','')).replace('latest_complete_daily_missing','该交易日的成交日线尚未取得，将自动向官方源重取，不使用旧行情冒充').replace('adjustment_or_ohlcv_unverified','复权因子或价格成交量未通过校验，将自动复查')
  out.append(row)
 return out
