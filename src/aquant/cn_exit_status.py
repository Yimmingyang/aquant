"""Read-only projection. GET never creates state, fetches quotes or submits orders."""
import json,sqlite3
from contextlib import closing
from pathlib import Path
from aquant.cn_exit_policy import VERSION,opted
from aquant.cn_exit_state import mode,read_state
from aquant.cn_exit_audit import explain

def payload(path,account_name,checked_at):
 out=dict(mode=mode(),version=VERSION,checked_at=checked_at,parameters=dict(atr_period=14,activation_atr=2,trailing_atr=3),rows=[])
 with closing(sqlite3.connect('file:'+str(Path(path).resolve())+'?mode=ro',uri=True,timeout=5)) as db:
  db.row_factory=sqlite3.Row
  account=db.execute('SELECT id FROM paper_accounts WHERE name=?',(account_name,)).fetchone()
  tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if not account:return out
  if {'fm_exit_state','fm_exit_shadow'}<=tables:
   out['shadow']=dict(tracking_after_native_exit=db.execute("SELECT count(*) FROM fm_lots l JOIN fm_exit_state s ON s.fill_id=l.fill_id LEFT JOIN fm_exit_shadow x ON x.fill_id=l.fill_id WHERE l.account_id=? AND l.remaining=0 AND s.mode='shadow' AND x.fill_id IS NULL",(account[0],)).fetchone()[0],triggers=db.execute('SELECT count(*) FROM fm_exit_shadow x JOIN fm_lots l ON l.fill_id=x.fill_id WHERE l.account_id=?',(account[0],)).fetchone()[0])
  names={r['symbol']:r['name'] for r in db.execute('SELECT symbol,name FROM paper_universe_rows WHERE account_id=? ORDER BY trade_date',(account[0],)) if r['name']} if 'paper_universe_rows' in tables else {}
  lots=[dict(r) for r in db.execute('SELECT l.*,f.price FROM fm_lots l JOIN paper_fills f ON f.id=l.fill_id WHERE l.account_id=? AND l.remaining>0 ORDER BY l.manager,l.symbol,l.fill_id',(account[0],))] if {'fm_lots','paper_fills'} <= tables else []
  for lot in lots:
   c=json.loads(lot['contract']);s=None;status='原合同';reason=None;atr=None;health_note=''
   if opted(c):
    try:
     s=read_state(db,lot['fill_id'])
     row=db.execute('SELECT data_status,current_atr FROM fm_exit_state WHERE fill_id=?',(lot['fill_id'],)).fetchone() if 'fm_exit_state' in tables else None
     status={'ok':'数据可用','triggered':'已触发退出，成交以流水为准','unavailable':'日线波动资料不足，保留上次保护线'}.get(row[0],'资料不足') if row else '缺少批次保护记录，需核查'
     atr=row[1] if row else None
     if 'fm_exit_events' in tables:
      event=db.execute('SELECT payload FROM fm_exit_events WHERE fill_id=? ORDER BY at DESC,rowid DESC LIMIT 1',(lot['fill_id'],)).fetchone()
      if event:reason=explain(json.loads(event[0]).get('reasons',[])) or None
    except (ValueError,KeyError,TypeError):status='记录校验未通过，需核查'
    if 'fm_exit_health' in tables:
     h=db.execute('SELECT status,reasons,quote_time FROM fm_exit_health WHERE fill_id=?',(lot['fill_id'],)).fetchone()
     if h and h[0]=='integrity_hold':
      status='保护比较暂停，待数据核验'
      labels={'atr_factor_changed':'复权因子变化，当前报价暂不能与原保护线比较','atr_coordinate_mismatch':'行情与波动指标的价格坐标不一致','coordinate_mismatch':'行情价格坐标不一致','backwards_timestamp':'行情时间倒退','timestamp_price_conflict':'同一行情时间出现不同价格','opted_lot_state_missing':'缺少保护状态记录','exit_state_contract_integrity':'保护记录与冻结合同校验不一致'}
      health_note='最近核验时间 '+h[2]+'：'+'；'.join(labels.get(x,'保护数据未通过校验') for x in json.loads(h[1]))+'。表中保护线为上次可信记录，不能视作当前已正常执行。'
   row=dict(fill_id=lot['fill_id'],manager=lot['manager'],name=names.get(lot['symbol'],'名称待同步'),symbol=lot['symbol'],quantity=lot['remaining'],bought=lot['bought'],entry_price=lot['price'],initial_stop=c.get('stop'),current_stop=s['stop'] if s else c.get('stop'),high=s['high'] if s else None,active=bool(s and s['active']),atr0=s['atr0'] if s else None,current_atr=atr,unrealized_pct=(s['last_price']/s['p']-1)*100 if s else None,fee_floor=s['risk']['fee_floor'] if s else None,planned_loss=s['risk']['planned_loss'] if s else None,original_target=c.get('take'),exit_policy_version=(c.get('exit_policy') or {}).get('version'),policy_mode=(c.get('exit_policy') or {}).get('mode','native'),quote_time=s['last_time'] if s else None,quote_price=s['last_price'] if s else None,data_status=status,explanation='原批次继续冻结的止损、固定止盈及原策略退出条件；未迁移到新机制。' if not opted(c) else '买入后按实际成交价冻结初始波动。观察到上涨达到2倍初始ATR后激活保护，按已观察高点减3倍上一完整日线ATR抬高保护线；仍保留原策略结构与均线退出。影子模式只记录，不改变实际退出。',last_reason=reason)
   row['explanation']+=health_note;out['rows'].append(row)
  _profit_projection(db,account[0],out,tables,names)
 return out


def _empty_profit_row(binding, names, quantity):
 return dict(fill_id=binding.get('fill_id') if binding.get('fill_id') is not None else f"legacy:{binding['account']}:{binding['symbol']}",manager=binding['manager'],name=names.get(binding['symbol'],'名称待同步'),symbol=binding['symbol'],quantity=quantity,bought=binding.get('migrated_at'),entry_price=binding.get('entry_price'),initial_stop=binding.get('stop_price'),current_stop=binding.get('stop_price'),high=None,active=False,atr0=None,current_atr=None,unrealized_pct=None,fee_floor=None,planned_loss=None,original_target=None,exit_policy_version=None,policy_mode='native',quote_time=None,quote_price=None,data_status='原合同',explanation='沿用原冻结合同，尚无可核验的新盈利保护记录。',last_reason=None)


_PROFIT_STATUS = {'pending_t1':'已触发，T+1暂不可卖','awaiting_quote':'等待新鲜报价，暂不执行','triggered':'已触发，等待可执行成交','queued':'已排队，成交以流水为准','pending_order':'已有卖单待执行，成交以流水为准','partially_filled':'保护份额部分成交，继续等待剩余成交','filled':'保护份额已成交，趋势底仓继续跟踪','protected_filled':'保护份额已成交，趋势底仓继续跟踪','monitoring':'跟踪中','unknown':'执行状态待同步','integrity_hold':'保护比较暂停，待价格坐标与记录核验'}


_PROFIT_REASON_LABELS = {'price_coordinate_factor_changed':'复权因子变化，当前报价不可与旧保护线比较，盈利保护暂停','profit_protect_line':'跌至已生效的部分利润保护线','trend_core_line':'跌至已生效的趋势底仓保护线','original_hard_stop':'跌至原始硬止损线','significant_profit_activated':'已达到显著盈利门槛','no_exit_trigger':'未触发退出','migration_observed':'已记录迁移时点可信报价','duplicate_or_out_of_order_quote':'报价重复或时间倒退，等待新报价','future_or_stale_quote':'报价过期或时间超前，等待核验','missing_official_atr: existing_lines_retained':'缺少官方完整日线ATR，保留既有保护线'}


def _profit_projection(db,account,out,tables,names):
 """Overlay only this account's verified records; no bootstrap or state writes."""
 from aquant.cn_profit_store import get_overlay
 from aquant.cn_profit_policy import POLICY_VERSION,POLICY_VERSION_V2
 from aquant.cn_profit_execution import enabled,v2_enabled
 rows={str(r['fill_id']):r for r in out['rows']}
 positions={r['symbol']:dict(r) for r in db.execute('SELECT * FROM paper_positions WHERE account_id=?',(account,))} if 'paper_positions' in tables else {}
 # Keep uncovered frozen legacy inventory visible too, rather than implying it
 # inherited the manager policy. Quantities come from its own confirmed fills.
 if 'fm_baseline' in tables:
  baseline=db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(account,)).fetchone()
  if baseline:
   try:legacy=json.loads(baseline[0]).get('positions',[])
   except (ValueError,TypeError):legacy=[]
   for p in legacy:
    symbol=p.get('symbol')
    sold=db.execute("SELECT coalesce(sum(quantity),0) FROM fm_fills WHERE account_id=? AND manager='legacy' AND symbol=? AND upper(side)='SELL'",(account,symbol)).fetchone()[0] if 'fm_fills' in tables else 0
    remaining=max(0,int(p.get('quantity',0))-int(sold))
    if not symbol or not remaining:continue
    b=dict(account=account,symbol=symbol,manager='legacy',fill_id=None,entry_price=p.get('cost_basis'),stop_price=p.get('stop_loss_price',p.get('stop_loss',p.get('stop'))),migrated_at=p.get('opened_trade_date'))
    row=_empty_profit_row(b,names,remaining);row['original_target']=p.get('take_profit_price',p.get('take_profit',p.get('take')))
    rows[str(row['fill_id'])]=row
 covered=live=integrity=0
 if 'cn_profit_overlays' in tables:
  for record in db.execute('SELECT lot_key,binding FROM cn_profit_overlays ORDER BY lot_key'):
   try:b=json.loads(record['binding'])
   except (ValueError,TypeError):continue
   if str(b.get('account'))!=str(account):continue
   key=str(b.get('fill_id')) if b.get('fill_id') is not None else record['lot_key']
   source=db.execute('SELECT remaining,bought FROM fm_lots WHERE fill_id=? AND account_id=?',(b['fill_id'],account)).fetchone() if b.get('fill_id') is not None and 'fm_lots' in tables else None
   if source and int(source['remaining'])<=0:continue
   # Frozen legacy baseline less confirmed legacy sales is authoritative;
   # a stale overlay snapshot must never resurrect a closed holding.
   if b.get('fill_id') is None and key not in rows:continue
   try:
    item=get_overlay(db,record['lot_key']); b=item['binding'];s=item['state']
   except (ValueError,KeyError,TypeError,sqlite3.Error):
    integrity+=1
    if key in rows:
     rows[key]['data_status']='保护记录校验未通过，执行状态待核查'
     rows[key]['last_reason']='新保护覆盖记录未通过完整性核验；不能视作正常执行。'
    continue
   quantity=source['remaining'] if source else rows[key]['quantity'] if b.get('fill_id') is None else s.get('remaining_quantity')
   if quantity is None or quantity<=0:continue
   row=dict(rows.get(key) or _empty_profit_row(b,names,quantity))
   p=s.get('policy_state') or {};p=p if isinstance(p,dict) else {}
   execution_mode=s.get('execution_mode') or b.get('policy_config',{}).get('mode')
   execution_mode='paper_live' if execution_mode=='paper_live' and p else 'registered'
   status=s.get('execution_status') or 'unknown'
   status=status if status in _PROFIT_STATUS else 'unknown'
   if status=='integrity_hold':integrity+=1
   target=p.get('protected_target_shares');core=p.get('core_target_shares')
   filled=s.get('protected_filled_quantity',0)
   effective_version=p.get('version') or b['policy_version']
   details=dict(version=effective_version,binding_version=b['policy_version'],mode=execution_mode,lot_key=record['lot_key'],migrated_at=b['migrated_at'],original_quantity=b['original_quantity'],protect_quantity=target,core_quantity=core,protect_line=p.get('protect_line'),core_line=p.get('core_line'),protected_filled_shares=filled,ledger_filled_shares=s.get('ledger_filled_quantity'),requested_shares=s.get('requested_shares'),execution_status=status,activation_price=p.get('activation_price'),initial_r=p.get('initial_r'),split_reason=p.get('split_reason'),protect_line_effective_after=p.get('protect_line_effective_after'),core_line_effective_after=p.get('core_line_effective_after'))
   price=s.get('last_price');entry=b['entry_price'];atr=p.get('last_accepted_atr_receipt') or {}
   row.update(quantity=quantity,entry_price=entry,initial_stop=b['stop_price'],current_stop=p.get('protect_line'),high=p.get('observed_high'),active=bool(p.get('active')) if p else None,current_atr=atr.get('atr'),unrealized_pct=(price/entry-1)*100 if price is not None and entry else None,fee_floor=p.get('fee_break_even_price'),exit_policy_version=b['policy_version'],policy_mode=execution_mode,quote_time=p.get('last_quote_timestamp'),quote_price=price,data_status=_PROFIT_STATUS[status],profit_protection=details,last_reason=explain([_PROFIT_REASON_LABELS.get(str(x),str(x)) for x in s.get('reasons',[])]) or None,explanation='达到显著盈利门槛后，整手保护约半仓，余仓继续跟踪趋势；100股无法拆分时全部归保护份额。保护线只升不降，新抬线只用于严格后续报价。原硬止损与策略结构退出仍可全退；固定止盈转为里程碑。迁移前高点不回填；触发、排队和成交分别记录。')
   if source:row['bought']=source['bought']
   row['exit_policy_version']=effective_version
   if effective_version==POLICY_VERSION_V2:
    row['explanation']='上涨达到0.75倍入场ATR与费用滑点门槛的较高者后激活。保护线取原止损、成本加35%已观察最大浮盈、高点减2.5倍当前ATR的最高值；量价弱化时收紧至1.5倍ATR。趋势底仓按3.5倍ATR跟踪，浮盈达到2倍入场ATR后加入费用回本线。所有已生效线只升不降，新线仅用于后续报价；原硬风险仍优先，软均线信号不单独全退。迁移不回填旧高点，原经济账本不重置。'
   context=p.get('market_context') or s.get('market_context') or {}
   row['market_context']=_market_projection(context)
   row['current_action']=_current_action(status,p,filled)
   if not p:row['data_status']='保护已登记，策略与执行状态待同步'
   rows[key]=row;covered+=1;live+=execution_mode=='paper_live'
 for row in rows.values():
  position=positions.get(row['symbol']) or {}
  row['position_quantity']=position.get('quantity')
  row['position_available_quantity']=position.get('available_quantity')
 out['rows']=list(rows.values())
 effective_v2=any((r.get('profit_protection') or {}).get('version')==POLICY_VERSION_V2 for r in rows.values())
 out['profit_protection']=dict(version=POLICY_VERSION_V2 if effective_v2 or v2_enabled(account) else POLICY_VERSION,configured_enabled=enabled(account),mode='paper_live' if live else 'registered' if covered else 'uncovered',covered_lots=covered,live_lots=live,uncovered_lots=len(rows)-covered,integrity_holds=integrity)


def _current_action(status,policy,filled):
 if status in ('pending_t1','awaiting_quote','queued','pending_order','partially_filled','integrity_hold','triggered'):return _PROFIT_STATUS[status]
 if status in ('filled','protected_filled') or (policy.get('protected_target_shares') and filled>=policy['protected_target_shares']):return '保护份额已成交，趋势底仓继续跟踪'
 return '继续持有，按已生效保护线跟踪' if policy.get('active') else '继续观察，尚未达到保护激活门槛' if policy else '等待保护记录同步'


def _market_projection(context):
 context=context if isinstance(context,dict) else {}
 availability=context.get('availability') or {}
 reasons={'em_auction_window':'开盘竞价窗口不参与量价增强，基础保护继续','em_crosscheck_failed':'当日1分钟与5分钟量额或收盘价未对齐，量价增强暂不参与','recording_unavailable':'尚无录制行情','market_context_storage_unavailable':'量价记录暂不可读','closed_window_incomplete':'闭合分钟窗口不足','historical_baseline_insufficient':'同时间历史量能样本不足','historical_baseline_zero':'历史量能基准无效','vwap_unavailable':'成交均价依据不足','quote_stale_or_missing':'缺少新鲜报价','evaluated':'已完成闭合量价核验'}
 weak=context.get('weak');weak=weak if type(weak) is bool else None
 source=context.get('minute_source') or context.get('source')
 details={key:context.get(key) for key in ('minute_source_status_label','minute_source_time','minute_received_at','history_status_label','history_received_at','baseline_sessions')}
 return dict(weak=weak,availability=availability,reason=reasons.get(context.get('reason'),'量价资料待同步'),source=source,closed_minute_count=context.get('closed_minute_count'),status='量价弱化，收紧部分保护' if weak is True else '未见量价弱化，按基础保护跟踪' if weak is False else '量价未知，沿用基础价格保护',**details)
