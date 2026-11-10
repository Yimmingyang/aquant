"""Paper-only bridge from immutable ownership lots to profit overlay intents.

Reservation is never a fill. Only authoritative fm_fills allocations consume the
protection target; the original contract and economic records remain untouched.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone

from aquant.cn_manager_adapter import check_quote
from aquant.cn_profit_policy import (
    POLICY_VERSION, POLICY_VERSION_V2, initialize_profit_policy, evaluate_profit_policy,
    validate_atr_receipt, initialize_profit_policy_v2, migrate_profit_policy_v2,
    evaluate_profit_policy_v2,
)
from aquant import cn_profit_store as store


def enabled(account, service=None):
    return (os.getenv('AQUANT_CN_PROFIT_PROTECTION_ENABLED','false').lower() in {'1','true','yes'}
            and str(account) in {x.strip() for x in os.getenv('AQUANT_CN_PROFIT_ACCOUNTS','').split(',') if x.strip()})


def v2_enabled(account):
    return enabled(account) and os.getenv('AQUANT_CN_PROFIT_POLICY_VERSION') == 'cn-profit-protection-v2'


def prepare_entry_contract(contract, atr, reference, now, account=None):
    """Freeze structural stop and verified ATR for a scoped v2 entry."""
    if account is None or not v2_enabled(account):
        return contract
    from aquant.cn_profit_policy import prepare_entry_stop
    receipt = _atr_receipt(atr, now)
    quote = dict(price=reference, timestamp=now.isoformat(), coordinate='raw', receipt_id='entry-risk-validation')
    validate_atr_receipt(receipt, quote=quote, now=now.isoformat(), price_coordinate='raw', max_age_seconds=32*86400)
    structural = float(contract.get('invalidation_price') or contract.get('stop') or 0)
    stop = prepare_entry_stop(reference, structural, float(receipt['atr']))
    updated = dict(contract)
    updated['stop'] = stop
    # The v2 bridge owns production exits. Avoid registering a second shadow
    # exit contract for new entries while keeping older frozen contracts intact.
    updated.pop('exit_policy', None)
    updated['entry_risk_v2'] = dict(version='cn-entry-risk-v2', structural_level=structural,
                                   atr0=receipt['atr'], stop=stop, reference=reference,
                                   atr_receipt=receipt, atr_factor=atr['factor'])
    return updated


def validate_entry_risk(contract, fill, config):
    """Final economic risk check, using the allocator's same cost formula."""
    details = contract.get('entry_risk_v2')
    if not details:
        return
    from aquant.cn_manager_ownership import OwnershipError
    import math
    try:
        budget = float(details['risk_budget_yuan'])
        stop = float(contract['stop'])
        quantity = int(fill.quantity)
        price = float(fill.price)
        if details.get('structural_level') is not None and price <= float(details['structural_level']):
            raise ValueError('entry_structure_already_broken')
        slip = config.slippage_bps / 10000
        sell_price = stop * (1-slip)
        sell_notional = quantity * sell_price
        loss = (quantity*(price-sell_price) + float(fill.commission)
                + max(config.min_commission, sell_notional*config.commission_rate)
                + sell_notional*config.stamp_duty_rate)
        if not all(math.isfinite(x) and x > 0 for x in (budget, stop, price)) or quantity <= 0 or loss > budget + .01:
            raise ValueError('actual fill exceeds frozen stop risk budget')
    except (KeyError, TypeError, ValueError) as exc:
        if str(exc)=='entry_structure_already_broken':
            raise OwnershipError('实际成交价已失守本批次入场结构，等待新信号') from exc
        raise OwnershipError('实际成交价或数量超出本批次止损风险预算，需重新规划') from exc


def _atr_receipt(atr,now):
    if atr.get('status')!='ok' or atr.get('coordinate')!='raw' or not atr.get('input_hash') or not atr.get('factor'):
        return None
    return dict(atr=atr['value'],timestamp=atr['last_bar_date']+'T15:00:00+08:00',
                coordinate='raw',source='official',receipt_id=atr['input_hash'],complete=True,
                last_bar_date=atr['last_bar_date'],as_of=atr['as_of'],known_at=now.isoformat())


def _fee_break_even(service, entry, quantity, buy_fee):
    config=service.config
    rate=config.commission_rate+config.stamp_duty_rate
    slip=config.slippage_bps/10000
    if rate>=1 or slip>=1:raise ValueError('invalid execution fee configuration')
    # Conservative: sell minimum commission plus proportional tax/commission.
    return (entry+buy_fee/quantity+config.min_commission/quantity)/((1-rate)*(1-slip))


def _stop_related(reasons):
    return any('stop' in r or r in ('trend_core_line','profit_protect_line','initial_protection','trailing_protection','repair_close_below_invalidation','daily_structure_break') for r in reasons)


def _read_market_context(service, symbol, now):
    from aquant.cn_market_recording import build_intraday_context
    try:
        return build_intraday_context(service.store, symbol, now)
    except sqlite3.Error:
        return dict(weak=None, quality='unavailable', reason='market_context_storage_unavailable')


def evaluate_profit_lot(db,service,lot,quote,atr,now,native_reasons,*,legacy=False,blocked=False,available=None):
    """Return owned=False for unavailable initialization, otherwise an owned intent.

    Called within the existing immediate transaction, before old exit arbitration.
    Duplicate observations cannot execute; queued intent remains in durable state.
    """
    account=lot['account_id']
    if not enabled(account):return dict(owned=False)
    use_v2=v2_enabled(account)
    context=None
    price=float(quote['last']);stamp=quote['source_time']
    check_quote(now,datetime.fromisoformat(stamp),price,price)
    contract=json.loads(lot['contract']) if isinstance(lot['contract'],str) else lot['contract']
    key=f"legacy:{account}:{lot['symbol']}" if legacy else f"lot:{lot['fill_id']}"
    old=store.get_overlay(db,key)
    receipt=_atr_receipt(atr,now)
    q=dict(price=price,timestamp=stamp,coordinate='raw',receipt_id=store.digest(dict(symbol=lot['symbol'],quote=quote)))
    snapshot_id=None
    if use_v2:
        from aquant.cn_market_recording import record_snapshot
        recorded=record_snapshot(db,dict(symbol=lot['symbol'],event_time=stamp,received_at=now.isoformat(),
            source=quote.get('source') or 'execution_quote',price_coordinate='unadjusted',volume_unit='shares',
            quote=quote,closed_minutes=[],atr_receipt=receipt,quality=dict(scope='exit_decision')))
        snapshot_id=recorded['snapshot_id']
    full=[r for r in native_reasons if r!='fixed_take' and r!='repair_prior_peak_reached']
    if not old:
        if blocked:return dict(owned=False)
        if receipt is None:return dict(owned=False)
        try:validate_atr_receipt(receipt,quote=q,now=now.isoformat(),price_coordinate='raw',max_age_seconds=32*86400)
        except (ValueError,TypeError,KeyError):return dict(owned=False)
        stop=contract.get('stop',contract.get('stop_loss_price'))
        if not stop or float(stop)<=0:return dict(owned=False)
        if legacy:
            entry=float(contract['cost_basis']);buy_fee=0.
        else:
            fill=db.execute('SELECT price,commission,quantity FROM paper_fills WHERE id=?',(lot['fill_id'],)).fetchone()
            if not fill:raise ValueError('actual entry fill missing')
            entry=float(fill['price']);buy_fee=float(fill['commission'])*int(lot['remaining'])/int(fill['quantity'])
        initializer=initialize_profit_policy_v2 if use_v2 else initialize_profit_policy
        entry_options={}
        frozen_entry=contract.get('entry_risk_v2') if use_v2 and not legacy else None
        if frozen_entry:
            if frozen_entry.get('version')!='cn-entry-risk-v2' or frozen_entry.get('atr_factor')!=atr['factor']:
                raise ValueError('entry_atr_coordinate_unverified')
            frozen_receipt=frozen_entry.get('atr_receipt')
            if not isinstance(frozen_receipt,dict) or float(frozen_receipt.get('atr',0))!=float(frozen_entry.get('atr0',0)):
                raise ValueError('entry_atr_contract_inconsistent')
            entry_options['entry_atr_receipt']=frozen_receipt
        policy=initializer(actual_entry_price=entry,original_stop_price=float(stop),quantity=int(lot['remaining']),
              price_coordinate='raw',quote=q,now=now.isoformat(),atr_receipt=receipt,
              fee_break_even_price=_fee_break_even(service,entry,int(lot['remaining']),buy_fee),migration=not bool(frozen_entry),
              max_quote_age_seconds=90,max_atr_age_seconds=32*86400,**entry_options)
        # official_atr has independently verified the exact previous exchange session.
        # Do not initialize if the receipt is malformed even below activation.
        datetime.fromisoformat(receipt['timestamp'])
        if float(receipt['atr'])<=0:raise ValueError('invalid official ATR')
        store.ensure_schema(db)
        old=store.register_overlay(db,account=account,symbol=lot['symbol'],manager=lot['manager'],actual_quantity=int(lot['remaining']),
               entry_price=entry,stop_price=float(stop),current_price=price,known_at=stamp,policy_version=POLICY_VERSION_V2 if use_v2 else POLICY_VERSION,
               policy_config=dict(quote_age_seconds=90,atr_coordinate='raw',atr_factor=atr['factor']),contract=contract,
               fill_id=None if legacy else lot['fill_id'],legacy_confirmed=legacy)
        # Hard/native risk exits already known at migration remain immediately valid.
        if price<=float(stop) and 'initial_stop' not in full:full.append('initial_stop')
        if full:policy['full_exit_latched_reason']=';'.join(full)
        result=dict(state=policy,valid=True,action='exit_all' if full else 'hold',requested_shares=int(lot['remaining']) if full else 0,reasons=full or ['migration_observed'])
    else:
        policy=old['state']['policy_state']
        # Every old line is in the frozen denominator. A corporate action
        # requires verified rebasing before even hard-stop comparisons are legal.
        if atr.get('status')=='ok' and atr.get('factor')!=old['binding']['policy_config']['atr_factor']:
            if datetime.fromisoformat(stamp)>=datetime.fromisoformat(old['state']['updated_at']):
                store.update_overlay(db,key,known_at=stamp,state_patch=dict(execution_mode='paper_live',execution_status='integrity_hold',requested_shares=0,reasons=['price_coordinate_factor_changed']))
            return dict(owned=True,quantity=0,execution_status='integrity_hold',reasons=['price_coordinate_factor_changed'])
        if use_v2 and policy.get('version')==POLICY_VERSION and receipt is not None:
            upgraded=migrate_profit_policy_v2(policy,quote=q,now=now.isoformat(),atr_receipt=receipt)
            if full and not upgraded.get('full_exit_latched_reason'):
                upgraded['full_exit_latched_reason']=';'.join(full)
            old=store.revise_policy(db,key,known_at=stamp,new_policy_state=upgraded,
                evidence=dict(atr_receipt_id=receipt['receipt_id'],quote_receipt_id=q['receipt_id']))
            policy=upgraded
        options=dict(quote=q,now=now.isoformat(),atr_receipt=receipt,
                     protected_filled_shares=old['state']['protected_filled_quantity'],
                     total_remaining_shares=int(lot['remaining']),full_exit_reason=';'.join(full) if full else None)
        if policy.get('version')==POLICY_VERSION_V2:
            context=_read_market_context(service,lot['symbol'],now)
            options['weak_context']=context.get('weak') is True
            result=evaluate_profit_policy_v2(policy,**options)
            result['state']['market_context']=context
        else:
            result=evaluate_profit_policy(policy,**options)
    if not result['valid']:
        # Crash recovery may replay a still-fresh identical observation. Reuse
        # only its already frozen latch; never advance a peak or line twice.
        if (old and q['timestamp']==policy['last_quote_timestamp']
                and q['receipt_id']==policy['last_quote_receipt_id']):
            if policy.get('full_exit_latched_reason'):
                action,requested='exit_all',int(lot['remaining'])
            elif policy.get('protection_triggered'):
                action='protect';requested=min(int(lot['remaining']),max(0,policy['protected_target_shares']-old['state']['protected_filled_quantity']))
            else:action,requested='hold',0
            result=dict(state=policy,valid=True,action=action,requested_shares=requested,reasons=old['state'].get('reasons',[]))
        else:
            return dict(owned=True,quantity=0,execution_status='awaiting_quote',reasons=result['reasons'])
    state=result['state'];quantity=int(result['requested_shares']);reasons=result['reasons']
    if state.get('version')==POLICY_VERSION_V2:
        state['market_context']=context if context is not None else _read_market_context(service,lot['symbol'],now)
    if snapshot_id:
        state['market_snapshot_id']=snapshot_id
    if state.get('full_exit_latched_reason'):reasons=list(dict.fromkeys(reasons+[state['full_exit_latched_reason']]))
    elif state.get('protection_triggered'):reasons=list(dict.fromkeys(reasons+['profit_protect_line']))
    can_sell=int(lot['remaining']) if lot.get('bought','9999-12-31')<now.date().isoformat() else 0
    if available is not None:can_sell=min(int(available),int(lot['remaining']))
    status='monitoring'
    if quantity:
        status='pending_order' if blocked else ('pending_t1' if can_sell<=0 else 'triggered')
        if result['action']=='exit_all' and _stop_related(reasons):
            store.record_exit_guard(db,account=account,symbol=lot['symbol'],manager=lot['manager'],known_at=stamp,
                 trade_date=now.date().isoformat(),reason=';'.join(reasons),case='retained_profit_risk_exit',stop_related=True,confirmed_or_retained=True)
    store.update_overlay(db,key,known_at=stamp,current_price=price,state_patch=dict(policy_state=state,
         execution_mode='paper_live',execution_status=status,requested_shares=quantity,reasons=reasons))
    quantity=0 if blocked else min(quantity,can_sell)
    return dict(owned=True,quantity=quantity,profit_overlay_key=key,profit_action=result['action'],
                effective_stop=state.get('core_line') or state['original_stop_price'],execution_status=status,reasons=reasons)


def legacy_profit_owned(service,account,symbol):
    if not enabled(account):return False
    with service.store._connect() as db:
        return store.get_overlay(db,f'legacy:{account}:{symbol}') is not None


def evaluate_legacy_profit_exits(service,account,now,frames,quotes,audit=None):
    if not enabled(account):return []
    from aquant.cn_manager_execution import completed,identity
    from aquant.cn_manager_ownership import Ledger
    from aquant.cn_exit_state import official_atr
    result=[]
    with service.store._connect() as db:
        db.execute('BEGIN IMMEDIATE');ledger=Ledger(db)
        baseline=db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(account,)).fetchone()
        if not baseline:return []
        for contract in json.loads(baseline[0])['positions']:
            symbol=contract['symbol']
            if symbol not in quotes:continue
            try:
                sold=db.execute("SELECT coalesce(sum(quantity),0) FROM fm_fills WHERE account_id=? AND manager='legacy' AND symbol=? AND upper(side)='SELL'",(account,symbol)).fetchone()[0]
                remaining=int(contract['quantity'])-int(sold)
                if remaining<=0:continue
                quote=quotes[symbol];price=float(quote['last'])
                check_quote(now,datetime.fromisoformat(quote['source_time']),price,price)
                try:f=completed(frames[symbol],now) if symbol in frames else None
                except (ValueError,KeyError,TypeError):f=None
                atr=official_atr(service.store.path,symbol,now,f.attrs.get('previous_trade_date')) if f is not None and len(f) else {}
                stop=float(contract.get('stop_loss_price') or 0);take=float(contract.get('take_profit_price') or 0)
                reasons=(['initial_stop'] if stop and price<=stop else [])+(['fixed_take'] if take and price>=take else [])
                blocked=bool(db.execute("SELECT 1 FROM fm_orders WHERE account_id=? AND manager='legacy' AND symbol=? AND side='SELL' AND status='reserved'",(account,symbol)).fetchone())
                lot=dict(account_id=account,manager='legacy',symbol=symbol,contract=contract,remaining=remaining,bought=contract.get('opened_trade_date','9999-12-31'))
                out=evaluate_profit_lot(db,service,lot,quote,atr,now,reasons,legacy=True,blocked=blocked,available=ledger.legacy_available(account,symbol,now.date().isoformat()))
                if not out.get('quantity'):continue
                decision=identity('legacy','frozen-legacy',symbol,now.date().isoformat(),'SELL',dict(contract=contract,quote_time=quote['source_time'],overlay=out['profit_overlay_key']))
                result.append(dict(manager='legacy',version='frozen-legacy',symbol=symbol,side='SELL',day=now.date().isoformat(),decision=decision,
                       reference=price,contract=contract,source_time=quote['source_time'],exit_reasons=out['reasons'],**{k:v for k,v in out.items() if k not in ('owned','reasons')}))
            except (ValueError,TypeError,KeyError):
                if audit:audit.record('legacy',symbol,'data','profit_overlay_unavailable',side='SELL')
    return result


def _binding_schema(db):
    if not db.in_transaction:raise ValueError('profit binding requires transaction')
    db.execute('CREATE TABLE IF NOT EXISTS cn_profit_order_bindings(order_id INTEGER PRIMARY KEY,lot_key TEXT NOT NULL,payload TEXT NOT NULL,hash TEXT NOT NULL)')
    for op in ('UPDATE','DELETE'):
        db.execute(f"CREATE TRIGGER IF NOT EXISTS cn_profit_order_binding_no_{op.lower()} BEFORE {op} ON cn_profit_order_bindings BEGIN SELECT RAISE(ABORT,'immutable profit order binding'); END")


def bind_profit_order(db,orderid,c,now):
    if not c.get('profit_overlay_key'):return
    _binding_schema(db);overlay=store.get_overlay(db,c['profit_overlay_key'])
    if not overlay:raise ValueError('order overlay missing')
    row=db.execute('SELECT account_id,manager,symbol,side,quantity FROM fm_orders WHERE order_id=?',(orderid,)).fetchone()
    b=overlay['binding']
    if not row or tuple(row)[:4]!=(b['account'],b['manager'],b['symbol'],'SELL') or int(row[4])!=int(c['quantity']):raise ValueError('profit order ownership mismatch')
    payload=dict(lot_key=c['profit_overlay_key'],action=c['profit_action'],quantity=int(c['quantity']),reasons=c['exit_reasons'],known_at=now.isoformat())
    old=db.execute('SELECT payload,hash FROM cn_profit_order_bindings WHERE order_id=?',(orderid,)).fetchone()
    if old:
        previous=json.loads(old[0])
        if store.digest(previous)!=old[1] or any(previous[k]!=payload[k] for k in ('lot_key','action','quantity','reasons')):raise ValueError('conflicting profit binding replay')
        return
    db.execute('INSERT INTO cn_profit_order_bindings VALUES(?,?,?,?)',(orderid,c['profit_overlay_key'],store.canonical(payload),store.digest(payload)))


def record_profit_fill(db,fillid,tokenidentity=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='cn_profit_order_bindings'").fetchone():return
    fill=db.execute('SELECT * FROM fm_fills WHERE fill_id=?',(fillid,)).fetchone()
    if not fill or fill['side']!='SELL':return
    row=db.execute('SELECT lot_key,payload,hash FROM cn_profit_order_bindings WHERE order_id=?',(fill['order_id'],)).fetchone()
    if not row:return
    payload=json.loads(row['payload'])
    if store.digest(payload)!=row['hash']:raise ValueError('profit order binding integrity')
    item=store.get_overlay(db,row['lot_key']);b=item['binding']
    if (str(fill['account_id']),fill['manager'],fill['symbol'])!=(str(b['account']),b['manager'],b['symbol']):raise ValueError('profit fill ownership mismatch')
    if b['fill_id'] is None:
        total=int(db.execute("SELECT coalesce(sum(quantity),0) FROM fm_fills WHERE account_id=? AND manager='legacy' AND symbol=? AND side='SELL'",(b['account'],b['symbol'])).fetchone()[0])
        baseline=json.loads(db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(b['account'],)).fetchone()[0])
        frozen=next(p for p in baseline['positions'] if p['symbol']==b['symbol'])
        remaining=int(frozen['quantity'])-total
    else:remaining=int(db.execute('SELECT remaining FROM fm_lots WHERE fill_id=?',(b['fill_id'],)).fetchone()[0])
    protected=0
    for sale in db.execute("SELECT f.quantity,f.allocations,p.payload,p.hash FROM fm_fills f JOIN cn_profit_order_bindings p ON p.order_id=f.order_id WHERE p.lot_key=? AND f.side='SELL'",(row['lot_key'],)):
        meta=json.loads(sale[2])
        if store.digest(meta)!=sale[3]:raise ValueError('profit sale binding integrity')
        if meta['action']=='protect':
            protected+=int(sale[0]) if b['fill_id'] is None else sum(int(q) for k,q in json.loads(sale[1]) if str(k)==str(b['fill_id']))
    order=db.execute('SELECT filled_at FROM paper_orders WHERE id=?',(fill['order_id'],)).fetchone()
    stamp=order[0] if order and order[0] else datetime.now(timezone.utc).isoformat()
    parsed=datetime.fromisoformat(stamp)
    if parsed.tzinfo is None:stamp=parsed.replace(tzinfo=timezone.utc).isoformat()
    if datetime.fromisoformat(stamp)<datetime.fromisoformat(item['state']['updated_at']):stamp=item['state']['updated_at']
    state=dict(item['state']['policy_state']);state['protected_filled_shares']=protected
    store.update_overlay(db,row['lot_key'],known_at=stamp,source_filled_quantity=b['original_quantity']-remaining,
        protected_filled_quantity=protected,source_fill_id=fillid,state_patch=dict(policy_state=state,execution_status='filled' if remaining==0 or protected>=state['protected_target_shares'] else 'partially_filled'))
    if payload['action']=='exit_all' and _stop_related(payload['reasons']):
        day=db.execute('SELECT trade_date FROM paper_fills WHERE id=?',(fillid,)).fetchone()[0]
        store.record_exit_guard(db,account=b['account'],symbol=b['symbol'],manager=b['manager'],known_at=stamp,trade_date=day,
             reason=';'.join(payload['reasons']),case='confirmed_profit_risk_exit',stop_related=True,confirmed_or_retained=True)

def validate_profit_fill_preflight(db,orderid,*,now,frames,quotes,main_path=None):
    """Revalidate every pending bound sell against current official coordinates.

    Call before economic mutation. The existing matcher and ownership preflight
    still own limits, T+1, lot selection and aggregate risk.
    """
    from aquant.cn_manager_ownership import OwnershipError
    from aquant.cn_exit_state import official_atr
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='cn_profit_order_bindings'").fetchone():return
    row=db.execute('SELECT * FROM cn_profit_order_bindings WHERE order_id=?',(orderid,)).fetchone()
    if not row:return
    try:
        payload=json.loads(row['payload'])
        if store.digest(payload)!=row['hash'] or payload['lot_key']!=row['lot_key']:raise ValueError('profit binding integrity')
        item=store.get_overlay(db,row['lot_key'])
        if item is None:raise ValueError('profit overlay missing')
        b=item['binding'];order=db.execute('SELECT account_id,manager,symbol,side,quantity FROM fm_orders WHERE order_id=?',(orderid,)).fetchone()
        if not order or tuple(order)!=(b['account'],b['manager'],b['symbol'],'SELL',payload['quantity']):raise ValueError('profit pending order ownership mismatch')
        if item['state'].get('execution_status')=='integrity_hold':raise ValueError('profit overlay integrity hold')
        symbol=b['symbol'];q=quotes[symbol];price=float(q['last']);check_quote(now,datetime.fromisoformat(q['source_time']),price,price)
        previous=frames[symbol].attrs.get('previous_trade_date')
        if not previous:raise ValueError('profit official prior session missing')
        if main_path is None:
            main_path=next(r[2] for r in db.execute('PRAGMA database_list') if r[1]=='main')
        atr=official_atr(main_path,symbol,now,previous)
        receipt=_atr_receipt(atr,now)
        if receipt is None or atr.get('factor')!=b['policy_config']['atr_factor']:raise ValueError('profit pending coordinate unverified')
        quote=dict(price=price,timestamp=q['source_time'],coordinate='raw',receipt_id=store.digest(q))
        validate_atr_receipt(receipt,quote=quote,now=now.isoformat(),price_coordinate='raw',max_age_seconds=32*86400)
    except (KeyError,TypeError,ValueError,StopIteration) as exc:
        raise OwnershipError('profit_fill_preflight:'+str(exc)) from exc

def record_native_stop_guard(db,lot,*,now,quote,reasons):
    """Retain a verified native stop independently of overlay/ATR availability."""
    if not enabled(lot['account_id']) or not _stop_related(reasons) or int(lot.get('remaining',1))<=0:return
    price=float(quote['last']);stamp=quote['source_time']
    check_quote(now,datetime.fromisoformat(stamp),price,price)
    store.ensure_schema(db)
    return store.record_exit_guard(db,account=lot['account_id'],symbol=lot['symbol'],manager=lot['manager'],
          known_at=stamp,trade_date=now.date().isoformat(),reason=';'.join(reasons),case='retained_native_stop',
          stop_related=True,confirmed_or_retained=True)
