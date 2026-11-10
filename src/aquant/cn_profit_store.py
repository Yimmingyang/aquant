"""Profit protection overlay. All writes use the caller's existing transaction.

No account, position, ownership lot, order or frozen contract is ever modified.
Quote freshness and exchange sessions must be verified by the caller.
"""
import hashlib
import json
import math
from datetime import date, datetime


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def _tx(db):
    if not db.in_transaction:
        raise ValueError('profit overlay requires caller transaction')


def _stamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('source timestamp must include timezone')
    return parsed


def _positive(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError('positive finite price required')
    return float(value)


def _quantity(value):
    if type(value) is not int or value < 0:
        raise ValueError('nonnegative integer quantity required')
    return value


def _row(db, sql, args=()):
    cursor = db.execute(sql, args)
    row = cursor.fetchone()
    return dict(zip([x[0] for x in cursor.description], row)) if row else None


def _table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def ensure_schema(db):
    _tx(db)
    db.execute('CREATE TABLE IF NOT EXISTS cn_profit_overlays(lot_key TEXT PRIMARY KEY,binding TEXT NOT NULL,binding_hash TEXT NOT NULL,state TEXT NOT NULL,state_hash TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS cn_profit_events(id TEXT PRIMARY KEY,lot_key TEXT NOT NULL,known_at TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS cn_profit_reentry(id TEXT PRIMARY KEY,account TEXT NOT NULL,symbol TEXT NOT NULL,manager TEXT NOT NULL,known_at TEXT NOT NULL,trade_date TEXT NOT NULL,stop_related INTEGER NOT NULL,payload TEXT NOT NULL)')
    for table in ('cn_profit_events', 'cn_profit_reentry'):
        for op in ('UPDATE', 'DELETE'):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'immutable profit audit'); END")
    db.execute("CREATE TRIGGER IF NOT EXISTS cn_profit_binding_immutable BEFORE UPDATE OF binding,binding_hash,lot_key ON cn_profit_overlays BEGIN SELECT RAISE(ABORT,'immutable profit binding'); END")
    db.execute("CREATE TRIGGER IF NOT EXISTS cn_profit_overlay_no_delete BEFORE DELETE ON cn_profit_overlays BEGIN SELECT RAISE(ABORT,'immutable profit overlay'); END")


def _source(db, account, symbol, manager, fill_id):
    if fill_id is not None:
        lot = _row(db,'SELECT * FROM fm_lots WHERE fill_id=?',(fill_id,))
        if not lot or (str(lot['account_id']),lot['symbol'],lot['manager']) != (str(account),symbol,manager):
            raise ValueError('actual lot ownership mismatch')
        fill = _row(db,'SELECT * FROM paper_fills WHERE id=?',(fill_id,))
        if not fill:
            raise ValueError('actual entry fill missing')
        return json.loads(lot['contract']), int(lot['remaining']), float(fill['price'])
    if manager != 'legacy':
        raise ValueError('legacy ownership cannot be inferred')
    baseline = _row(db,'SELECT inventory FROM fm_baseline WHERE account_id=?',(account,))
    if not baseline:
        raise ValueError('frozen legacy baseline missing')
    positions = json.loads(baseline['inventory'])['positions']
    contract = next((p for p in positions if p['symbol']==symbol),None)
    if not contract:
        raise ValueError('frozen legacy position missing')
    sold = db.execute("SELECT coalesce(sum(quantity),0) FROM fm_fills WHERE account_id=? AND manager='legacy' AND symbol=? AND upper(side)='SELL'",(account,symbol)).fetchone()[0]
    return contract, int(contract['quantity'])-int(sold), float(contract['cost_basis'])


def _event(db, key, stamp, kind, payload):
    item = dict(lot_key=key,known_at=stamp,kind=kind,payload=payload)
    db.execute('INSERT OR IGNORE INTO cn_profit_events VALUES(?,?,?,?,?)',(digest(item),key,stamp,kind,canonical(payload)))


def _state_hash(binding_hash, state):
    return digest(dict(binding_hash=binding_hash,state=state))


def get_overlay(db, lot_key):
    if not _table(db,'cn_profit_overlays'):
        return None
    row = _row(db,'SELECT * FROM cn_profit_overlays WHERE lot_key=?',(lot_key,))
    if not row:
        return None
    binding, state = json.loads(row['binding']), json.loads(row['state'])
    if digest(binding) != row['binding_hash'] or _state_hash(row['binding_hash'],state) != row['state_hash']:
        raise ValueError('profit overlay integrity mismatch')
    key = f"lot:{binding['fill_id']}" if binding['fill_id'] is not None else f"legacy:{binding['account']}:{binding['symbol']}"
    if key != lot_key:
        raise ValueError('profit overlay key integrity mismatch')
    actual, _, entry = _source(db,binding['account'],binding['symbol'],binding['manager'],binding['fill_id'])
    if digest(actual) != binding['original_contract_hash'] or entry != binding['entry_price']:
        raise ValueError('profit overlay original contract integrity mismatch')
    return dict(lot_key=lot_key,binding=binding,state=state)


def register_overlay(db, *, account, symbol, manager, actual_quantity, entry_price,
                     stop_price, current_price, known_at, policy_version, policy_config,
                     contract=None, fill_id=None, legacy_confirmed=False):
    _tx(db)
    _stamp(known_at)
    if not policy_version or not isinstance(policy_config,dict) or not symbol or not manager:
        raise ValueError('explicit policy and identity required')
    quantity = _quantity(actual_quantity)
    entry, stop, current = map(_positive,(entry_price,stop_price,current_price))
    if not quantity:
        raise ValueError('cannot migrate empty position')
    if fill_id is None and not legacy_confirmed:
        raise ValueError('explicit frozen legacy confirmation required')
    actual, remaining, actual_entry = _source(db,account,symbol,manager,fill_id)
    if contract is None or digest(contract) != digest(actual) or actual_entry != entry:
        raise ValueError('migration must match actual immutable contract and actual fill entry')
    frozen_stop = actual.get('stop',actual.get('stop_loss_price',actual.get('invalidation_price',actual.get('stop_loss'))))
    if frozen_stop is None or float(frozen_stop) != stop:
        raise ValueError('migration stop differs from original contract')
    key = f'lot:{fill_id}' if fill_id is not None else f'legacy:{account}:{symbol}'
    old = get_overlay(db,key)
    if old:
        b = old['binding']
        if b['original_quantity'] != quantity or b['policy_version'] != policy_version or b['policy_config'] != policy_config or b['stop_price'] != stop:
            raise ValueError('conflicting migration replay')
        return old
    if remaining != quantity:
        raise ValueError('migration quantity differs from confirmed remaining ledger')
    binding = dict(account=account,symbol=symbol,manager=manager,fill_id=fill_id,
                   original_quantity=quantity,entry_price=entry,stop_price=stop,migrated_at=known_at,
                   policy_version=policy_version,policy_config=policy_config,original_contract_hash=digest(actual))
    state = dict(high=max(entry,current),last_price=current,updated_at=known_at,
                 ledger_filled_quantity=0,protected_filled_quantity=0,remaining_quantity=quantity)
    h = digest(binding)
    db.execute('INSERT INTO cn_profit_overlays VALUES(?,?,?,?,?)',(key,canonical(binding),h,canonical(state),_state_hash(h,state)))
    _event(db,key,known_at,'migration',dict(binding=binding,state=state))
    return get_overlay(db,key)


def update_overlay(db, lot_key, *, known_at, current_price=None, source_filled_quantity=None,
                   source_fill_id=None, protected_filled_quantity=None, state_patch=None):
    """Synchronize cumulative confirmed sold shares since migration, then policy state.

    source_fill_id is an actual fm_fills / paper_fills SELL fill id. Pending and
    retained decisions never increase the sold quantity.
    """
    _tx(db)
    stamp = _stamp(known_at)
    item = get_overlay(db,lot_key)
    if item is None:
        raise ValueError('profit overlay missing')
    binding, state = item['binding'], dict(item['state'])
    if stamp < _stamp(state['updated_at']):
        raise ValueError('out of order profit observation')
    if current_price is not None:
        state['last_price'] = _positive(current_price)
        state['high'] = max(state['high'],state['last_price'])
    if source_filled_quantity is not None:
        filled = _quantity(source_filled_quantity)
        if source_fill_id is None or filled < state['ledger_filled_quantity'] or filled > binding['original_quantity']:
            raise ValueError('confirmed monotone fill evidence required')
        fill = _row(db,'SELECT * FROM fm_fills WHERE fill_id=?',(source_fill_id,))
        source = _row(db,'SELECT * FROM paper_fills WHERE id=?',(source_fill_id,))
        if not fill or not source or fill['side'].upper()!='SELL' or (str(fill['account_id']),fill['symbol'],fill['manager']) != (str(binding['account']),binding['symbol'],binding['manager']):
            raise ValueError('confirmed source sell fill missing or mismatched')
        if binding['fill_id'] is not None and not any(str(k)==str(binding['fill_id']) and q>0 for k,q in json.loads(fill['allocations'])):
            raise ValueError('source sell does not allocate this lot')
        _, remaining, _ = _source(db,binding['account'],binding['symbol'],binding['manager'],binding['fill_id'])
        if binding['original_quantity']-remaining != filled:
            raise ValueError('fill total does not match confirmed ownership ledger')
        state.update(ledger_filled_quantity=filled,remaining_quantity=remaining)
    if protected_filled_quantity is not None:
        protected = _quantity(protected_filled_quantity)
        if source_filled_quantity is None or protected < state['protected_filled_quantity'] or protected > state['ledger_filled_quantity']:
            raise ValueError('protection quantity requires confirmed cumulative sell evidence')
        state['protected_filled_quantity'] = protected
    if state_patch:
        if set(state_patch) & {'high','last_price','updated_at','ledger_filled_quantity','protected_filled_quantity','remaining_quantity'}:
            raise ValueError('policy patch cannot overwrite observed price or quantity')
        state.update(state_patch)
    state['updated_at'] = known_at
    canonical(state)
    if state == item['state']:
        return item
    h = digest(binding)
    db.execute('UPDATE cn_profit_overlays SET state=?,state_hash=? WHERE lot_key=?',(canonical(state),_state_hash(h,state),lot_key))
    _event(db,lot_key,known_at,'state_update',dict(state=state,source_fill_id=source_fill_id))
    return get_overlay(db,lot_key)


def record_exit_guard(db, *, account, symbol, manager, known_at, trade_date, reason,
                      case, stop_related, confirmed_or_retained):
    _tx(db)
    _stamp(known_at)
    date.fromisoformat(trade_date)
    if not reason or not case or not manager or not symbol:
        raise ValueError('auditable exit reason and identity required')
    if not confirmed_or_retained:
        return None
    payload = dict(account=str(account),symbol=symbol,manager=manager,known_at=known_at,
                   trade_date=trade_date,reason=reason,case=case,stop_related=bool(stop_related))
    key = digest(payload)
    db.execute('INSERT OR IGNORE INTO cn_profit_reentry VALUES(?,?,?,?,?,?,?,?)',
               (key,str(account),symbol,manager,known_at,trade_date,int(bool(stop_related)),canonical(payload)))
    return key


def check_reentry(db, *, account, symbol, manager, trade_date, signal_date, signal_complete):
    """Caller supplies verified exchange session; no weekday/calendar guessing."""
    day = date.fromisoformat(trade_date)
    if not _table(db,'cn_profit_reentry'):
        return True, '无止损退出限制'
    row = _row(db,'SELECT * FROM cn_profit_reentry WHERE account=? AND symbol=? AND stop_related=1 AND trade_date<=? ORDER BY trade_date DESC,known_at DESC LIMIT 1',(str(account),symbol,trade_date))
    if not row:
        return True, '无止损退出限制'
    payload = json.loads(row['payload'])
    if digest(payload) != row['id'] or any(str(payload[k]) != str(row[k]) for k in ('account','symbol','manager','known_at','trade_date')) or not payload['stop_related']:
        raise ValueError('reentry audit integrity mismatch')
    exit_day = date.fromisoformat(row['trade_date'])
    if day == exit_day:
        return False, f"同账户同标的当日止损后禁止回补（{payload['reason']}）"
    if not signal_complete or not signal_date or date.fromisoformat(signal_date) < exit_day or date.fromisoformat(signal_date) >= day:
        return False, '止损后需退出日或之后的新完整交易日信号，旧信号不可复用'
    return True, '跨交易日且已有退出日或之后的新完整信号'


def revise_policy(db, lot_key, *, known_at, new_policy_state, evidence):
    """Append an audited policy migration without rewriting the frozen binding.

    The caller validates current official prices and ATR. This transaction gate
    preserves ownership, observed peaks, already-effective lines and exit latches.
    """
    _tx(db)
    _stamp(known_at)
    item = get_overlay(db, lot_key)
    if item is None:
        raise ValueError('profit revision requires existing overlay')
    old = item['state'].get('policy_state') or {}
    new = dict(new_policy_state)
    if not isinstance(evidence, dict) or any(not evidence.get(k) for k in ('atr_receipt_id', 'quote_receipt_id')):
        raise ValueError('profit revision requires official data evidence')
    db.execute('CREATE TABLE IF NOT EXISTS cn_profit_policy_revisions(lot_key TEXT NOT NULL,version TEXT NOT NULL,payload TEXT NOT NULL,hash TEXT NOT NULL,PRIMARY KEY(lot_key,version))')
    for operation in ('UPDATE', 'DELETE'):
        db.execute(f"CREATE TRIGGER IF NOT EXISTS cn_profit_revision_no_{operation.lower()} BEFORE {operation} ON cn_profit_policy_revisions BEGIN SELECT RAISE(ABORT,'immutable profit revision'); END")
    version = new.get('version')
    previous = db.execute('SELECT payload,hash FROM cn_profit_policy_revisions WHERE lot_key=? AND version=?', (lot_key, version)).fetchone()
    if previous:
        payload = json.loads(previous[0])
        if digest(payload) != previous[1] or payload['new_policy_state'] != new or payload['evidence'] != evidence:
            raise ValueError('profit revision replay integrity mismatch')
        return item
    if old.get('version') != 'cn-profit-protection-v1' or version != 'cn-profit-protection-v2':
        raise ValueError('unsupported profit policy revision')
    for key in ('actual_entry_price', 'original_stop_price', 'initial_quantity',
                'price_coordinate', 'protected_target_shares', 'core_target_shares',
                'protected_filled_shares'):
        if key in old and new.get(key) != old[key]:
            raise ValueError('profit revision changed frozen lot input: ' + key)
    for key in ('protect_line', 'core_line', 'observed_high'):
        if old.get(key) is not None and (new.get(key) is None or new[key] < old[key]):
            raise ValueError('profit revision loosened observed protection: ' + key)
    for key in ('active', 'protection_triggered'):
        if old.get(key) and not new.get(key):
            raise ValueError('profit revision discarded active exit state: ' + key)
    if old.get('full_exit_latched_reason') and not new.get('full_exit_latched_reason'):
        raise ValueError('profit revision discarded full exit latch')
    payload = dict(lot_key=lot_key, from_version=old['version'], version=version,
                   known_at=known_at, old_policy_hash=digest(old),
                   new_policy_state=new, evidence=evidence)
    db.execute('INSERT INTO cn_profit_policy_revisions VALUES(?,?,?,?)',
               (lot_key, version, canonical(payload), digest(payload)))
    return update_overlay(db, lot_key, known_at=known_at, state_patch={'policy_state': new})
