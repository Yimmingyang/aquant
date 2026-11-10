"""Allocated PAPER accounts: independent daily decisions, one original fill ledger."""
import hashlib,json,math,os
from datetime import datetime
import pandas as pd
from aquant.cn_manager_adapter import TransactionAdapter,check_quote
from aquant.cn_manager_ownership import Ledger,MANAGERS,OwnershipError,minor
from aquant.cn_policy import sleeve
from aquant.backtest.engine import _execution_price
from aquant.models import OrderSide
from aquant.cn_decision_audit import Audit,error_code
from aquant.cn_candidate_priority import priority_key

def enabled():
    return os.getenv('AQUANT_FOUR_MANAGERS_ENABLED','false').lower() in {'true','1','yes'}

def native_observation_symbols(store):
    result=set()
    with store._connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_allocation'").fetchone():return result
        allocated=db.execute('SELECT account_id FROM fm_allocation').fetchall()
        for account, in allocated:
            result.update(r[0] for r in db.execute("SELECT symbol FROM fm_lots WHERE account_id=? AND remaining>0 AND manager!='trend_repair'",(account,)))
    if allocated:
        from aquant.cn_manager_runtime import prepare_rows
        rows,_=prepare_rows('all','shared')
        result.update(r['symbol'] for r in rows[:50]);result.add('000300.SH')
    return result

def observation_symbols(store):
    result=native_observation_symbols(store)
    from aquant.cn_repair_discovery import latest_candidates
    result.update(r['symbol'] for r in latest_candidates())
    with store._connect() as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_lots'").fetchone():result.update(r[0] for r in db.execute('SELECT symbol FROM fm_lots WHERE remaining>0'))
    from aquant.cn_exit_state import shadow_symbols
    extra=shadow_symbols(store,result);store._exit_shadow_only=extra
    return result|extra

def identity(manager,version,symbol,day,side,contract):
    return hashlib.sha256(json.dumps([manager,version,symbol,day,side,contract],sort_keys=True,separators=(',',':')).encode()).hexdigest()

def market(frame,quote,now,reference,side):
    check_quote(now,datetime.fromisoformat(quote['source_time']),float(quote['last']),reference if side=='BUY' else float(quote['last']))
    row=frame.iloc[-1]
    suspended=row.get('is_suspended')
    if suspended is None or pd.isna(suspended) or bool(suspended) or not float(row.get('volume',0))>0:raise OwnershipError('suspended_or_unknown')
    for limit in ('limit_up','limit_down'):
        value=row.get(limit)
        if value is None or pd.isna(value) or not math.isfinite(float(value)) or float(value)<=0:raise OwnershipError('price_limit_unknown')
    bound='limit_up' if side=='BUY' else 'limit_down'
    # Original execution engine also validates inferred limits on its current bar.
    for key in (bound+'_price',bound):
        value=row.get(key)
        if value is not None and pd.notna(value) and not isinstance(value,bool):
            if (side=='BUY' and float(quote['last'])>=float(value)) or (side=='SELL' and float(quote['last'])<=float(value)):raise OwnershipError('price_limit')

def risk(db,account,context,extra=(),replace=None):
    """Whole reservation set, current quotes, same policy at planning and fill."""
    quotes,now,frames=context[:3]
    if len(context)>3:config=context[3]
    else:
        from aquant.config import AppConfig
        config=AppConfig()
    cash=float(db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0])
    values={};labels={r['symbol']:r['industry'] for r in db.execute('SELECT symbol,industry FROM paper_universe_rows WHERE account_id=? ORDER BY trade_date',(account,))}
    labels.update({s:f.attrs.get('industry') for s,f in frames.items() if f.attrs.get('industry')})
    for r in db.execute('SELECT symbol,quantity FROM paper_positions WHERE account_id=?',(account,)):
        q=quotes.get(r['symbol'],{});check_quote(now,datetime.fromisoformat(q['source_time']),float(q['last']),float(q['last']))
        values[r['symbol']]=r['quantity']*float(q['last'])
    equity=cash+sum(values.values())
    if equity<=0:raise OwnershipError('invalid_equity')
    from aquant.cn_portfolio_guard import evaluate_guard
    guard=evaluate_guard(db,account,quotes,now,.20)
    if not guard['allowed']:raise OwnershipError(guard['reason'])
    reservations=[]
    for r in db.execute("SELECT * FROM fm_orders WHERE account_id=? AND status='reserved' AND side='BUY'",(account,)):
        if replace and r['order_id']==replace[0]:continue
        symbol=r['symbol'];quote=quotes.get(symbol,{})
        contract=json.loads(r['contract'])
        try:
            market(frames[symbol],quote,now,float(contract['entry_reference']),'BUY')
        except (KeyError,TypeError,ValueError) as exc:
            raise OwnershipError('pending_market_unverified') from exc
        if len(context)>3:config=context[3]
        else:
            from aquant.config import AppConfig
            config=AppConfig()
        price=_execution_price(float(quote['last']),OrderSide.BUY,config.slippage_bps)
        check_quote(now,datetime.fromisoformat(quote['source_time']),price,float(contract['entry_reference']))
        amount=r['quantity']*price
        cost=amount+round(max(config.min_commission,amount*config.commission_rate),2)
        reservations.append((symbol,max(r['risk']/100,amount),max(r['reserved']/100,cost),r['quantity']*float(quote['last'])))
    before_values=dict(values)
    for item in extra:
        symbol,value,cost=item[:3]
        mark=item[3] if len(item)>3 else value/(1+config.slippage_bps/10000)
        reservations.append((symbol,value,cost,mark))
    if replace:reservations.append(replace[1:])
    equity-=sum(max(0,cost-mark) for symbol,value,cost,mark in reservations)
    if equity<=0:raise OwnershipError('post_reservation_equity_invalid')
    if guard.get('high_water') and 1-equity/float(guard['high_water'])>=.20:
        raise OwnershipError('post_reservation_drawdown_stop')
    for symbol,value,cost,mark in reservations:
        values[symbol]=values.get(symbol,0)+value;cash-=cost
    from aquant.cn_manager_capacity import policy,shared_settings
    shared=shared_settings(account)
    capacity=policy(db,account)
    gross_cap=capacity['gross_cap'] if capacity else equity*.4
    if cash<(0 if shared else 10000)-1e-6 or (not shared and sum(values.values())>gross_cap+1e-6):raise OwnershipError('account_cash_or_gross_cap')
    if not shared and len(values)>10:raise OwnershipError('holdings_cap')
    groups={};buckets={}
    for symbol,value in values.items():
        industry=str(labels.get(symbol) or '').strip()
        if not industry:raise OwnershipError('industry_unknown')
        groups.setdefault(industry,set()).add(symbol)
        bucket=sleeve(industry)
        buckets[bucket]=buckets.get(bucket,0)+value
        if value>equity*(shared['symbol_fraction'] if shared else .1)+1e-6:raise OwnershipError('symbol_cap')
    if shared:
        from aquant.cn_manager_capacity import check_shared_concentration
        check_shared_concentration(account,values,labels,equity)
        return equity
    if any(len(v)>2 for v in groups.values()):raise OwnershipError('industry_cap')
    if capacity:
        # Existing excess may fall; proposed and pending buys cannot increase it.
        previous={}
        for symbol,value in before_values.items():
            bucket=sleeve(labels.get(symbol));previous[bucket]=previous.get(bucket,0)+value
        for bucket in ('technology','defense'):
            if buckets.get(bucket,0)>max(capacity[bucket+'_cap'],previous.get(bucket,0))+1e-6:raise OwnershipError('sleeve_cap')
    elif buckets.get('technology',0)>equity*.3+1e-6 or buckets.get('defense',0)>equity*.1+1e-6:raise OwnershipError('sleeve_cap')

def fill_preflight(db,account,order_id,fill,context):
    if context is None:raise OwnershipError('current_execution_context_required')
    quotes,now,frames=context[:3]
    r=db.execute('SELECT * FROM fm_orders WHERE order_id=?',(order_id,)).fetchone();contract=json.loads(r['contract'])
    from aquant.cn_manager_capacity import entry_pause_reason
    if r['side']=='BUY' and entry_pause_reason(account):raise OwnershipError(entry_pause_reason(account))
    from aquant.cn_profit_execution import enabled as profit_enabled
    if r['side']=='BUY' and profit_enabled(account):
        from aquant.cn_profit_store import check_reentry
        allowed,reason=check_reentry(db,account=account,symbol=fill.symbol,manager=r['manager'],trade_date=now.date().isoformat(),signal_date=contract.get('complete_signal_date'),signal_complete=bool(contract.get('complete_signal_date')))
        if not allowed:raise OwnershipError(reason)
    if r['side']=='SELL' and profit_enabled(account):
        from aquant.cn_profit_execution import validate_profit_fill_preflight
        validate_profit_fill_preflight(db,order_id,now=now,frames=frames,quotes=quotes)
    market(frames[fill.symbol],quotes[fill.symbol],now,float(contract.get('entry_reference') or fill.price),r['side'])
    if r['side']=='BUY':
        from aquant.cn_profit_execution import validate_entry_risk
        validate_entry_risk(contract,fill,context[3] if len(context)>3 else None)
        check_quote(now,datetime.fromisoformat(quotes[fill.symbol]['source_time']),float(fill.price),float(contract['entry_reference']))
        from aquant.cn_exit_policy import opted,propose_contract
        if opted(contract):
            meta=contract['exit_policy'];costs=meta['costs'];checked=propose_contract(contract,reference_price=fill.price,quantity=fill.quantity,buy_fee=fill.commission,atr=meta['atr'],decision_time=now.isoformat(),**costs)
            if checked['status']!='ok':raise OwnershipError('exit_entry_risk_unverified:'+str(checked['reasons']))
        if minor(fill.price*fill.quantity)>r['risk'] or minor(fill.price*fill.quantity+fill.commission+fill.stamp_duty)>r['reserved']:
            raise OwnershipError('fill_exceeds_frozen_reservation')
        risk(db,account,context,replace=(order_id,fill.symbol,fill.price*fill.quantity,fill.price*fill.quantity+fill.commission+fill.stamp_duty,fill.quantity*float(quotes[fill.symbol]['last'])))

def completed(frame,now):
    f=frame.loc[pd.to_datetime(frame.trade_date).dt.date<now.date()].copy()
    if f.empty or str(pd.Timestamp(f.iloc[-1].trade_date).date())!=str(frame.attrs.get('previous_trade_date')):raise OwnershipError('completed_daily_missing')
    f.attrs.update(frame.attrs)
    return f

def decisions(service,account,now,frames,quotes,audit=None):
    from aquant.cn_manager_runtime import native,evidence
    from aquant.cn_repair_strategy import evaluate_repair,exit_repair
    candidates=[];exits=[]
    from aquant.cn_exit_manager import evaluate_exits
    exits=evaluate_exits(service,account,now,frames,quotes,audit)
    from aquant.cn_profit_execution import evaluate_legacy_profit_exits
    exits+=evaluate_legacy_profit_exits(service,account,now,frames,quotes,audit)
    try:benchmark=completed(frames['000300.SH'],now) if '000300.SH' in frames else []
    except OwnershipError:benchmark=[]
    for symbol,frame in sorted(frames.items()):
        if symbol=='000300.SH':continue
        if symbol in getattr(service.store,'_exit_shadow_only',set()):continue
        from aquant.cn_repair_discovery import managers_for_frame
        entry_managers=managers_for_frame(frame)
        for mid in entry_managers:
            if audit:audit.record(mid,symbol,'evaluated')
        if symbol not in quotes or not sleeve(frame.attrs.get('industry')):
            code='stale/future/invalid quote' if symbol not in quotes else 'industry_unknown' if not frame.attrs.get('industry') else 'industry_outside_policy'
            for mid in entry_managers:
                if audit:audit.record(mid,symbol,'data',code)
            continue
        try:f=completed(frame,now)
        except OwnershipError as exc:
            for mid in entry_managers:
                if audit:audit.record(mid,symbol,'data',str(exc))
            continue
        for mid in entry_managers:
            if audit:audit.record(mid,symbol,'data')
        day=str(pd.Timestamp(f.iloc[-1].trade_date).date())
        for manager in entry_managers:
            result=evaluate_repair(f,benchmark,evidence(symbol,now.isoformat()),now.isoformat(),symbol) if manager=='trend_repair' else native(manager,f,benchmark,{},now.isoformat())
            if manager=='trend_repair':
                from aquant.cn_repair_entry_policy import apply_entry_policy
                result=apply_entry_policy(result,day,now.isoformat())
            if result.get('action',result.get('status'))!='entry':
                if audit:audit.record(manager,symbol,'signal',(result.get('reasons') or ['native_signal_not_matched'])[0] if manager=='trend_repair' else 'native_signal_not_matched')
                continue
            if audit:audit.record(manager,symbol,'signal')
            contract=dict(result['contract']);reference=float(contract['entry_reference']);version=result.get('strategy_version') or contract.get('strategy_version')
            contract.update(entry_reason='；'.join(result.get('reasons') or result.get('reason_codes') or ['完整日线独立条件满足']),knowledge_time=now.isoformat(),complete_signal_date=day,strategy_version=version,stop=float(contract['invalidation_price']),take=float(contract.get('target_price') or reference*(1+{'trend_momentum':.18,'breakout':.15,'volume_trend':.16}.get(manager,.2))),industry=frame.attrs.get('industry'),exit_ma_period=None if manager=='trend_repair' else 20,exit_ma_slow=60 if manager=='trend_momentum' else None,verified_operating_evidence=result.get('evidence',[]))
            from aquant.cn_exit_state import mode,official_atr,attach_policy
            from aquant.cn_manager_capacity import shared_enabled
            if mode()!='native' or shared_enabled(account):
                atr=official_atr(service.store.path,symbol,now,f.attrs.get('previous_trade_date'))
                if atr.get('status')=='ok':contract=attach_policy(contract,atr,service.config)
                elif mode()=='trial':
                    if audit:audit.record(manager,symbol,'data','exit_atr_unavailable')
                    continue
                from aquant.cn_profit_execution import prepare_entry_contract
                try:contract=prepare_entry_contract(contract,atr,reference,now,account=account)
                except ValueError as exc:
                    if audit:audit.record(manager,symbol,'data',str(exc))
                    continue
            from aquant.cn_candidate_priority import metrics
            priority=metrics(f,benchmark,(result.get('features') or {}).get('score'))
            contract['selection_priority']=priority
            if manager=='trend_repair':
                from aquant.cn_repair_entry_policy import signal_opportunity
                contract['opportunity_id']=signal_opportunity(f,symbol,now.isoformat())
            try:market(frame,quotes[symbol],now,reference,'BUY')
            except (OwnershipError,KeyError,ValueError) as exc:
                if audit:audit.record(manager,symbol,'market',error_code(exc))
                continue
            if audit:audit.record(manager,symbol,'market',note='原生分'+str(priority.get('native_score'))+'；20日相对强度'+str(priority.get('relative_strength_20'))+'；排序'+priority['version'])
            decision=identity(manager,version,symbol,day,'BUY',{'signal_date':day})
            # Retain the rejected order. One fresh, fully revalidated intent can
            # retry this specific integration failure; never reopen failed stops.
            with service.store._connect() as retry_db:
                failed=retry_db.execute("SELECT id FROM paper_orders WHERE account_id=? AND manager_id=? AND strategy_version=? AND decision_id=? AND symbol=? AND status='rejected' AND rejection_reason='industry_unknown'",(account,manager,version,decision,symbol)).fetchone()
            if failed and manager=='trend_repair':
                contract['retry_of_order']=failed['id'];contract['entry_reason']+='；旧单行业字段未传到成交层，本次按冻结行业重新复核'
                decision=identity(manager,version,symbol,day,'BUY',{'signal_date':day,'retry':'frozen-industry-v1','old_order':failed['id']})
            candidates.append(dict(manager=manager,version=version,decision=decision,symbol=symbol,side='BUY',day=day,reference=reference,contract=contract))
    return candidates,exits

def expire_entries(store,account,frames):
    """Only a proven completed-day rollover expires entries; quotes may be absent."""
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE');ledger=Ledger(db)
        for r in db.execute("SELECT * FROM fm_orders WHERE account_id=? AND status='reserved' AND side='BUY'",(account,)).fetchall():
            frame=frames.get(r['symbol'])
            if frame is None:continue
            previous=frame.attrs.get('previous_trade_date');signal=json.loads(r['contract']).get('complete_signal_date')
            if previous and signal and str(signal)<str(previous):
                ledger.cancel(r['order_id'])
                db.execute("UPDATE paper_orders SET status='cancelled',rejection_reason='manager_completed_signal_expired' WHERE id=? AND status IN ('planned','pending')",(r['order_id'],))

def execute_tick(service,now,frames,quotes,entry_symbols):
    from aquant.paper_trading import Order,OrderSide
    if not enabled():return dict(status='manager_frozen_disabled',planned=0,filled=0,rejected=0)
    store=service.store;account=store.ensure_account(service.account_name,service.config.initial_cash)
    store._manager_context=(quotes,now,frames,service.config)
    store.release_t_plus_one(account.id,now.date())
    fresh={}
    for symbol,q in quotes.items():
        try:
            check_quote(now,datetime.fromisoformat(q['source_time']),float(q['last']),float(q['last']));fresh[symbol]=float(q['last'])
        except (OwnershipError,ValueError,KeyError):pass
    store.refresh_prices(account.id,fresh)
    expire_entries(store,account.id,frames)
    audit=Audit(account.id,now)
    for symbol,code in getattr(store,'_manager_input_issues',{}).items():
        for mid in (['trend_repair'] if symbol in getattr(store,'_repair_only_symbols',set()) else MANAGERS):
            audit.record(mid,symbol,'evaluated');audit.record(mid,symbol,'data',code)
    candidates,exits=decisions(service,account.id,now,frames,quotes,audit)
    planned=filled=rejected=0
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE');adapter=TransactionAdapter(db);ledger=Ledger(db)
        # Deterministic one lot per manager turn; full proposed set checked before persistence.
        allocations={};approved=[];groups={m:sorted([c for c in candidates if c['manager']==m],key=priority_key) for m in MANAGERS}
        from aquant.cn_manager_capacity import shared_settings
        shared=shared_settings(account.id)
        manager_order=MANAGERS
        if shared:
            groups={m:sorted(groups[m],key=lambda c:(0 if sleeve(c['contract'].get('industry'))=='technology' else 1,priority_key(c))) for m in MANAGERS}
            ledger.treasury_schema()
            rotation=db.execute('SELECT next_manager FROM fm_shared_rotation WHERE account_id=?',(account.id,)).fetchone()
            start=rotation[0] if rotation else 0
            manager_order=MANAGERS[start:]+MANAGERS[:start]
            db.execute('INSERT OR REPLACE INTO fm_shared_rotation VALUES(?,?)',(account.id,(start+1)%len(MANAGERS)))
        costs={m:0 for m in MANAGERS};limits={}
        progress=True
        while progress:
            progress=False
            for m in manager_order:
                for c in groups[m]:
                    from aquant.cn_manager_capacity import entry_pause_reason
                    if entry_pause_reason(account.id):limits[c['decision']]=entry_pause_reason(account.id);continue
                    from aquant.cn_profit_execution import enabled as profit_enabled
                    if profit_enabled(account.id):
                        from aquant.cn_profit_store import check_reentry
                        allowed,reason=check_reentry(db,account=account.id,symbol=c['symbol'],manager=m,trade_date=now.date().isoformat(),signal_date=c['contract'].get('complete_signal_date'),signal_complete=bool(c['contract'].get('complete_signal_date')))
                        if not allowed:limits[c['decision']]=reason;continue
                    from aquant.cn_repair_entry_policy import duplicate_opportunity
                    if duplicate_opportunity(db,account.id,c):
                        limits[c['decision']]='同一机会仍有旧版本委托或持仓，未重复买入';continue
                    if db.execute('SELECT 1 FROM fm_orders WHERE account_id=? AND manager=? AND version=? AND decision=? AND side=? AND symbol=?',(account.id,m,c['version'],c['decision'],'BUY',c['symbol'])).fetchone():
                        limits[c['decision']]='existing_decision';continue
                    price=_execution_price(float(quotes[c['symbol']]['last']),OrderSide.BUY,service.config.slippage_bps)
                    qty=allocations.get(c['decision'],0)+100
                    # existing core cost model reserves commission exactly, plus conservative lot minimum.
                    cost=qty*price+round(max(service.config.min_commission,qty*price*service.config.commission_rate),2)
                    prev=next((a for a in approved if a[0]==c['decision']),None)
                    marginal=cost-(prev[3] if prev else 0)
                    if shared:
                        if sum(costs.values())+minor(marginal)>ledger.shared_available_cash(account.id):limits[c['decision']]='shared_cash_insufficient';continue
                    elif costs[m]+minor(marginal)>ledger.available_cash(account.id,m):limits[c['decision']]='manager has insufficient own cash';continue
                    proposal=[a for a in approved if a[0]!=c['decision']]+[(c['decision'],c['symbol'],qty*price,cost,qty*float(quotes[c['symbol']]['last']))]
                    try:
                        equity=risk(db,account.id,store._manager_context,[(a[1],a[2],a[3],a[4]) for a in proposal])
                        if shared:
                            stop=float(c['contract'].get('stop') or 0)
                            if not 0<stop<price:raise OwnershipError('initial_stop_unverified')
                            budget=equity*shared['entry_risk_fraction']
                            # Loss through the frozen stop includes buy and expected sell costs.
                            sell=stop*(1-service.config.slippage_bps/10000)
                            loss=qty*(price-sell)+(cost-qty*price)+max(service.config.min_commission,qty*sell*service.config.commission_rate)+qty*sell*service.config.stamp_duty_rate
                            if loss>budget+1e-6:raise OwnershipError('entry_stop_risk_cap')
                            c['contract'].setdefault('entry_risk_v2',{})['risk_budget_yuan']=budget
                            c['contract']['cash_policy']=dict(shared)
                    except (OwnershipError,KeyError,ValueError) as exc:limits[c['decision']]=error_code(exc);continue
                    allocations[c['decision']]=qty;approved=proposal;costs[m]+=minor(marginal);progress=True;break
        for c in exits+candidates:
            quantity=c.get('quantity') or allocations.get(c['decision'],0)
            if not quantity:
                audit.record(c['manager'],c['symbol'],'funding',limits.get(c['decision'],'allocation_not_granted'),side=c['side']);continue
            audit.record(c['manager'],c['symbol'],'funding',side=c['side'])
            amount=next((a for a in approved if a[0]==c['decision']),None)
            if c['manager']=='legacy':
                prior=db.execute("SELECT id FROM paper_orders WHERE account_id=? AND manager_id='legacy' AND decision_id=? AND symbol=?",(account.id,c['decision'],c['symbol'])).fetchone()
                if prior:continue
                cur=db.execute("INSERT INTO paper_orders(account_id,manager_id,strategy_version,decision_id,symbol,side,quantity,signal_date,requested_price,reason,stop_loss_price,take_profit_price,strategy_name) VALUES(?,?,?,?,?,'sell',?,?,?,?,?,?,?)",(account.id,'legacy',c['version'],c['decision'],c['symbol'],quantity,c['day'],c['reference'],'遗留仓盈利保护退出',c['contract'].get('stop_loss_price',c['contract'].get('stop')),c['contract'].get('take_profit_price',c['contract'].get('take')),c['contract'].get('strategy_name','legacy')))
                order_id=cur.lastrowid;ledger.reserve_legacy_exit(order_id,c['contract'])
            else:
                order_id=adapter.plan(account.id,c['manager'],c['version'],c['decision'],c['symbol'],c['side'],quantity,c['day'],c['reference'],c['contract'],minor(amount[3]) if amount else 0,minor(amount[2]) if amount else 0,selected_lots=c.get('selected_lots'))
            planned+=1
            from aquant.cn_profit_execution import bind_profit_order
            bind_profit_order(db,order_id,c,now)
            if c.get('exit_reasons') and c['manager']!='legacy':
                from aquant.cn_exit_audit import record_exit
                record_exit(db,order_id,c,now)
            audit.record(c['manager'],c['symbol'],'order',side=c['side'],identity=order_id)
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE');ledger=Ledger(db)
        baseline=json.loads(db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(account.id,)).fetchone()[0])
        for pos in baseline['positions']:
            symbol=pos['symbol']
            from aquant.cn_profit_execution import legacy_profit_owned
            if legacy_profit_owned(service,account.id,symbol):continue
            if symbol not in quotes or symbol not in frames:continue
            price=float(quotes[symbol]['last']);stop=float(pos.get('stop_loss_price') or 0);take=float(pos.get('take_profit_price') or 0)
            if not ((stop and price<=stop) or (take and price>=take)):continue
            from aquant.cn_profit_execution import record_native_stop_guard
            record_native_stop_guard(db,dict(account_id=account.id,manager='legacy',symbol=symbol),now=now,quote=quotes[symbol],reasons=['initial_stop'] if stop and price<=stop else ['fixed_take'])
            if db.execute("SELECT 1 FROM fm_orders WHERE account_id=? AND manager='legacy' AND symbol=? AND side='SELL' AND status='reserved'",(account.id,symbol)).fetchone():continue
            quantity=ledger.legacy_available(account.id,symbol,now.date().isoformat())
            if quantity<=0:continue
            decision=identity('legacy','frozen-legacy',symbol,now.date().isoformat(),'SELL',pos)
            old=db.execute("SELECT id FROM paper_orders WHERE account_id=? AND manager_id='legacy' AND decision_id=? AND symbol=?",(account.id,decision,symbol)).fetchone()
            if old:continue
            cur=db.execute("INSERT INTO paper_orders(account_id,manager_id,strategy_version,decision_id,symbol,side,quantity,signal_date,requested_price,reason,stop_loss_price,take_profit_price,strategy_name) VALUES(?,?,?,?,?,'sell',?,?,?,?,?,?,?)",(account.id,'legacy','frozen-legacy',decision,symbol,quantity,now.date().isoformat(),price,'frozen_legacy_exit',stop,take,pos.get('strategy_name')))
            ledger.reserve_legacy_exit(cur.lastrowid,pos);planned+=1
            audit.record('legacy',symbol,'order',side='SELL',identity=cur.lastrowid)
    for record in store.planned_orders(account.id):
        record=dict(record)
        symbol=record['symbol']
        if symbol not in frames or symbol not in quotes:
            audit.record(record.get('manager_id') or 'legacy',symbol,'fill','stale/future/invalid quote',side=str(record['side']).upper(),identity=record['id']);continue
        try:
            with store._connect() as db:r=Ledger(db).reservation(record['id'])
            if not r:
                store.reject_order(record['id'],'unowned_pending_quarantine');rejected+=1;audit.record(record.get('manager_id') or 'legacy',symbol,'fill','unowned_pending_quarantine',side=str(record['side']).upper(),identity=record['id']);continue
            market(frames[symbol],quotes[symbol],now,float(record['requested_price']),r['side'])
            price=float(quotes[symbol]['last']);bar=frames[symbol].iloc[-1].copy();bar['open']=price
            order=Order(symbol,OrderSide(record['side']),int(record['quantity']),price,reason=record['reason'])
            outcome=service.execution.execute_order(order,bar,store._account_by_id(account.id).cash,store.positions(account.id))
            mid=record.get('manager_id') or 'legacy';side=str(record['side']).upper()
            if outcome.fill is None:
                audit.record(mid,symbol,'fill',str(outcome.reason_code or 'execution_blocked'),side=side,identity=record['id']);continue
            if store.apply_fill(account.id,int(record['id']),outcome.fill,now.date()):
                filled+=1;audit.record(mid,symbol,'fill',side=side,identity=record['id'])
            else:
                rejected+=1
                with store._connect() as db:
                    failure=db.execute('SELECT rejection_reason FROM paper_orders WHERE id=?',(record['id'],)).fetchone()[0]
                code=str(failure or 'atomic_fill_rejected').split(': ',1)[-1]
                audit.record(mid,symbol,'fill',code,side=side,identity=record['id'])
        except (OwnershipError,KeyError,ValueError) as exc:
            code=error_code(exc);store.reject_order(int(record['id']),'manager_execution_'+type(exc).__name__+': '+code);rejected+=1
            audit.record(record.get('manager_id') or 'legacy',symbol,'fill',code,side=str(record['side']).upper(),identity=record['id'])
    audit_status=audit.persist(store.path)
    return dict(status='completed',mode='independent_managers',planned=planned,filled=filled,rejected=rejected,decision_audit=audit_status,fresh_symbols=sum(s!='000300.SH' for s in fresh),input_symbols=sum(s!='000300.SH' for s in frames))
