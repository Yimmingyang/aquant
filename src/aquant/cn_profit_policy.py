"""Pure, JSON-serializable, lot-local paper profit protection.

The caller owns persistence, ownership, confirmed fills, sellability/T+1 and
execution. Prices and ATR must use the same explicit coordinate. No order is
created here and a trigger is never represented as an execution guarantee.
"""
from copy import deepcopy
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo
import math

POLICY_VERSION = 'cn-profit-protection-v1'
POLICY_VERSION_V2 = 'cn-profit-protection-v2'


def _number(value, name, positive=True):
    if isinstance(value, bool):
        raise ValueError(name + ': invalid number')
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(name + ': invalid number') from None
    if not math.isfinite(value) or (value <= 0 if positive else value < 0):
        raise ValueError(name + ': invalid number')
    return value


def _shares(value, name, positive=False):
    n = _number(value, name, positive=False)
    if int(n) != n or (positive and n == 0):
        raise ValueError(name + ': invalid shares')
    return int(n)


def _time(value):
    if not isinstance(value, str):
        raise ValueError('timestamp must be an aware ISO string')
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ValueError('invalid timestamp') from None
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError('timestamp must include timezone')
    return dt.astimezone(timezone.utc)


def _quote(quote, now, coordinate, max_age):
    if not isinstance(quote, dict):
        raise ValueError('missing quote')
    p = _number(quote.get('price'), 'quote_price')
    stamp = _time(quote.get('timestamp'))
    age = (_time(now) - stamp).total_seconds()
    if age < 0 or age > max_age:
        raise ValueError('future_or_stale_quote')
    if quote.get('coordinate') != coordinate:
        raise ValueError('quote_coordinate_mismatch')
    if not isinstance(quote.get('receipt_id'), str) or not quote['receipt_id'].strip():
        raise ValueError('missing_quote_receipt_id')
    return p, stamp


def validate_atr_receipt(receipt, *, quote, now, price_coordinate, max_age_seconds=86400):
    """Validate official, completed-session ATR available at decision time.

    Upstream must verify the exchange calendar's exact prior trading session.
    This guard independently rejects incomplete/current/future bars and future
    availability, including when initialization is still below activation.
    """
    return _atr(receipt, quote, price_coordinate, max_age_seconds, now)


def _atr(receipt, quote, coordinate, max_age, now):
    if not isinstance(receipt, dict):
        raise ValueError('missing_official_atr')
    if receipt.get('source') != 'official':
        raise ValueError('atr_not_official')
    if receipt.get('coordinate') != coordinate:
        raise ValueError('atr_coordinate_mismatch')
    if not isinstance(receipt.get('receipt_id'), str) or not receipt['receipt_id'].strip():
        raise ValueError('missing_atr_receipt_id')
    value = _number(receipt.get('atr'), 'atr')
    if receipt.get('complete') is not True:
        raise ValueError('atr_complete_session_required')
    zone = ZoneInfo('Asia/Shanghai')
    decision = _time(now)
    quote_day = _time(quote['timestamp']).astimezone(zone).date()
    try:
        bar_day = date.fromisoformat(receipt.get('last_bar_date', ''))
        as_of = receipt.get('as_of', '')
        as_of_day = date.fromisoformat(as_of) if len(as_of) == 10 else _time(as_of).astimezone(zone).date()
    except (ValueError, TypeError):
        raise ValueError('atr_session_dates_required') from None
    if bar_day >= quote_day or as_of_day < bar_day or as_of_day > decision.astimezone(zone).date():
        raise ValueError('atr_current_or_future_session')
    known = _time(receipt.get('known_at'))
    bar_close = datetime.combine(bar_day,time(15),tzinfo=zone).astimezone(timezone.utc)
    if known > decision or known < bar_close:
        raise ValueError('atr_unavailable_at_decision')
    age = (decision - _time(receipt.get('timestamp'))).total_seconds()
    if age < 0 or age > max_age:
        raise ValueError('future_or_stale_atr')
    return value


def _tighten(state, quote, receipt, reasons, now):
    if not state['active']:
        return
    try:
        a = _atr(receipt, quote, state['price_coordinate'], state['max_atr_age_seconds'], now)
    except ValueError as exc:
        reasons.append(str(exc) + ': existing_lines_retained')
        return
    entry, high = state['actual_entry_price'], state['observed_high']
    candidates = {
        'protect_line': max(state['original_stop_price'], state['fee_break_even_price'], entry + .5 * (high - entry), high - 2 * a),
        'core_line': max(state['original_stop_price'], state['fee_break_even_price'], high - 3 * a),
    }
    for name, candidate in candidates.items():
        old = state[name]
        if old is None or candidate > old:
            state[name] = candidate
            state[name + '_effective_after'] = quote['timestamp']
    state['last_accepted_atr_receipt'] = deepcopy(receipt)


def initialize_profit_policy(*, actual_entry_price, original_stop_price, quantity,
                             price_coordinate, quote, now,
                             fee_break_even_price, atr_receipt=None,
                             migration=False, max_quote_age_seconds=120,
                             max_atr_age_seconds=86400):
    """Return a fresh state, with immutable lot inputs captured at actual fill.

    Migration begins observation at this receipt; it never imports an old peak.
    Fees must be calculated externally for this lot including expected exit fees.
    A single 100-share lot becomes entirely protected after activation, because
    no legal 100-share split can preserve both sleeves.
    """
    entry = _number(actual_entry_price, 'actual_entry_price')
    stop = _number(original_stop_price, 'original_stop_price')
    count = _shares(quantity, 'quantity', positive=True)
    fee = _number(fee_break_even_price, 'fee_break_even_price')
    if fee < entry:
        raise ValueError('fee_break_even_below_actual_entry')
    if not isinstance(price_coordinate, str) or not price_coordinate.strip():
        raise ValueError('explicit_price_coordinate_required')
    quote_age = _number(max_quote_age_seconds, 'max_quote_age_seconds')
    atr_age = _number(max_atr_age_seconds, 'max_atr_age_seconds')
    price, _ = _quote(quote, now, price_coordinate, quote_age)
    initial_r = max(0., entry - stop)
    distance = min(.08 * entry, max(.03 * entry, 2 * initial_r))
    # Floor half to round lots; one round lot goes to protection when indivisible.
    protected = min(count, max(100, (count // 200) * 100))
    high = max(entry, price)
    state = dict(version=POLICY_VERSION, actual_entry_price=entry,
                 original_stop_price=stop, initial_quantity=count,
                 price_coordinate=price_coordinate, fee_break_even_price=fee,
                 initial_r=initial_r, significant_profit_distance=distance,
                 activation_price=entry + distance,
                 protected_target_shares=protected, core_target_shares=count-protected,
                 split_reason='single_round_lot_all_protected' if count <= 100 else 'half_floor_round_lots',
                 observed_high=high, active=high >= entry + distance,
                 protect_line=None, core_line=None,
                 protect_line_effective_after=None, core_line_effective_after=None,
                 protection_triggered=False, full_exit_latched_reason=None,
                 protected_filled_shares=0, migration=bool(migration),
                 initialized_at=quote['timestamp'], last_quote_timestamp=quote['timestamp'],
                 last_quote_receipt_id=quote['receipt_id'],
                 max_quote_age_seconds=quote_age, max_atr_age_seconds=atr_age,
                 last_accepted_atr_receipt=None, initialization_reasons=[])
    _tighten(state, quote, atr_receipt, state['initialization_reasons'], now)
    return state


def _result(state, valid, reasons, remaining=None):
    remaining = state['initial_quantity'] - state['protected_filled_shares'] if remaining is None else remaining
    desired = state['protected_target_shares'] if state['protection_triggered'] else 0
    pending = max(0, desired - state['protected_filled_shares'])
    if state['full_exit_latched_reason']:
        action, requested = 'exit_all', remaining
    elif pending:
        action, requested = 'protect', min(pending, remaining)
    else:
        action, requested = 'hold', 0
    if not valid:
        action, requested = 'hold', 0
    return dict(state=state, valid=valid, action=action, requested_shares=requested,
                desired_cumulative_protected_shares=desired, reasons=reasons,
                trigger_is_not_fill=True)


def evaluate_profit_policy(state, *, quote, now, atr_receipt=None,
                           protected_filled_shares=0, total_remaining_shares=None,
                           full_exit_reason=None):
    """Evaluate only a strictly newer receipt, returning a new state and intent.

    Persist the returned state atomically with audit. Protection intent survives
    quote recovery until cumulative *confirmed* protected fills reach its target.
    Never decrement a latch because an order was created, queued or rejected.
    Hard stop and MA/native risk exits own the full remaining lot. Fixed take
    profit is a milestone under this policy, leaving the trend sleeve intact.
    """
    s = deepcopy(state)
    if s.get('version') != POLICY_VERSION:
        raise ValueError('unsupported_profit_policy_version')
    reasons = []
    try:
        price, stamp = _quote(quote, now, s['price_coordinate'], s['max_quote_age_seconds'])
        if stamp <= _time(s['last_quote_timestamp']) or quote['receipt_id'] == s['last_quote_receipt_id']:
            raise ValueError('duplicate_or_out_of_order_quote')
        filled = _shares(protected_filled_shares, 'protected_filled_shares')
        if filled > s['protected_target_shares'] or filled < s['protected_filled_shares']:
            raise ValueError('invalid_cumulative_protected_fills')
        remaining = s['initial_quantity'] - filled if total_remaining_shares is None else _shares(total_remaining_shares, 'total_remaining_shares')
        if remaining > s['initial_quantity'] - filled:
            raise ValueError('remaining_exceeds_unfilled_lot')
    except (ValueError, KeyError) as exc:
        return _result(s, False, [str(exc)])
    s['protected_filled_shares'] = filled
    if price <= s['original_stop_price']:
        s['full_exit_latched_reason'] = 'original_hard_stop'
        reasons.append('original_hard_stop')
    if full_exit_reason in ('fixed_take', 'fixed_take_profit', 'take_profit'):
        reasons.append('fixed_take_milestone_only')
    elif full_exit_reason:
        s['full_exit_latched_reason'] = str(full_exit_reason)
        reasons.append('native_full_exit:' + str(full_exit_reason))
    # Test OLD lines before observing this price or tightening any line.
    for name in ('core_line', 'protect_line'):
        old, effective = s[name], s[name + '_effective_after']
        if old is not None and effective and stamp > _time(effective) and price <= old:
            if name == 'core_line' and s['core_target_shares'] > 0:
                s['full_exit_latched_reason'] = 'trend_core_line'
                reasons.append('trend_core_line')
            if name == 'protect_line':
                s['protection_triggered'] = True
                reasons.append('profit_protect_line')
    s['observed_high'] = max(s['observed_high'], price)
    if not s['active'] and s['observed_high'] >= s['activation_price']:
        s['active'] = True
        reasons.append('significant_profit_activated')
    _tighten(s, quote, atr_receipt, reasons, now)
    s['last_quote_timestamp'], s['last_quote_receipt_id'] = quote['timestamp'], quote['receipt_id']
    return _result(s, True, reasons or ['no_exit_trigger'], remaining)


def prepare_entry_stop(entry, structural_level, atr0):
    """Freeze a structural stop with noise/minimum-distance buffers.

    Position sizing belongs to the shared account risk approver. A missing or
    nonpositive structural result is an entry gap, never a synthetic stop.
    """
    entry = _number(entry, 'actual_entry_price')
    structure = _number(structural_level, 'structural_level')
    a0 = _number(atr0, 'entry_atr')
    if structure >= entry:
        raise ValueError('entry_structure_already_broken')
    return _number(min(structure - .25 * a0, entry - .75 * a0), 'initial_stop_price')


def prepare_entry_risk(*, actual_entry_price, structural_level, atr0, original_contract=None):
    """Return risk inputs without rewriting the strategy's original contract."""
    entry = _number(actual_entry_price, 'actual_entry_price')
    stop = prepare_entry_stop(entry, structural_level, atr0)
    return dict(actual_entry_price=entry, structural_level=float(structural_level),
                entry_atr=float(atr0), initial_stop_price=stop,
                risk_per_share=entry-stop, original_contract=deepcopy(original_contract))


def _v2_cost_buffer(entry, fee_break_even, buffer):
    # The caller includes expected round-trip fees and slippage per share.
    return _number(fee_break_even-entry if buffer is None else buffer,
                   'round_trip_cost_buffer', positive=False)


def _tighten_v2(state, quote, receipt, reasons, now, weak_context=False):
    try:
        a = _atr(receipt, quote, state['price_coordinate'], state['max_atr_age_seconds'], now)
    except ValueError as exc:
        reasons.append(str(exc) + ': existing_lines_retained')
        return
    # Retain provenance even below activation; A0 remains immutable.
    state['last_accepted_atr_receipt'] = deepcopy(receipt)
    if not state['active']:
        return
    entry, high = state['actual_entry_price'], state['observed_high']
    mfe = max(0., high-entry)
    protect = max(state['original_stop_price'], entry + .35*mfe, high-2.5*a)
    if weak_context is True:
        protect = max(protect, high-1.5*a)
    core = max(state['original_stop_price'], high-3.5*a)
    if mfe >= 2*state['entry_atr']:
        core = max(core, state['fee_break_even_price'])
    for name, candidate in (('protect_line', protect), ('core_line', core)):
        if state[name] is None or candidate > state[name]:
            state[name] = candidate
            state[name + '_effective_after'] = quote['timestamp']


def initialize_profit_policy_v2(*, actual_entry_price, original_stop_price, quantity,
                                price_coordinate, quote, now, fee_break_even_price,
                                atr_receipt, round_trip_cost_buffer=None, entry_atr_receipt=None,
                                migration=False, max_quote_age_seconds=120,
                                max_atr_age_seconds=86400):
    """Initialize V2 from a real fill/current migration quote and verified ATR.

    Upstream validates the exact prior exchange session. This function also
    enforces the original independent freshness/availability/coordinate guards.
    """
    s = initialize_profit_policy(actual_entry_price=actual_entry_price,
        original_stop_price=original_stop_price, quantity=quantity,
        price_coordinate=price_coordinate, quote=quote, now=now,
        fee_break_even_price=fee_break_even_price, atr_receipt=None,
        migration=migration, max_quote_age_seconds=max_quote_age_seconds,
        max_atr_age_seconds=max_atr_age_seconds)
    # Current A controls trailing distance. Frozen A0 controls activation for a
    # genuine v2 entry even if its first overlay is created on a later session.
    _atr(atr_receipt, quote, price_coordinate, s['max_atr_age_seconds'], now)
    entry_receipt = atr_receipt if entry_atr_receipt is None else entry_atr_receipt
    if entry_atr_receipt is not None:
        frozen_at = entry_receipt.get('known_at')
        if _time(frozen_at) > _time(now):
            raise ValueError('entry_atr_unavailable_at_decision')
        entry_quote = dict(quote, timestamp=frozen_at)
        a0 = _atr(entry_receipt, entry_quote, price_coordinate, s['max_atr_age_seconds'], frozen_at)
    else:
        a0 = _atr(entry_receipt, quote, price_coordinate, s['max_atr_age_seconds'], now)
    buffer = _v2_cost_buffer(s['actual_entry_price'], s['fee_break_even_price'], round_trip_cost_buffer)
    distance = max(.75*a0, buffer)
    s.update(version=POLICY_VERSION_V2, entry_atr=a0,
             entry_atr_receipt=deepcopy(entry_receipt),
             entry_atr_origin='migration_current_verified_atr' if migration else 'entry_verified_atr',
             round_trip_cost_buffer=buffer, significant_profit_distance=distance,
             activation_price=s['actual_entry_price']+distance,
             active=s['observed_high'] >= s['actual_entry_price']+distance,
             initialization_reasons=[])
    _tighten_v2(s, quote, atr_receipt, s['initialization_reasons'], now)
    return s


def migrate_profit_policy_v2(state, *, quote, now, atr_receipt, round_trip_cost_buffer=None):
    """Upgrade a persisted lot without fabricating historical peaks or fills.

    The store must bind this revision atomically to its original contract/hash.
    Repeating an already applied migration returns the frozen V2 state unchanged.
    A fresh migration receipt first tests the already-effective V1 risks. Any
    newly computed V1 lines are discarded before V2 candidates are calculated.
    Pending intentions survive; new V2 lines apply only to later receipts.
    """
    if state.get('version') == POLICY_VERSION_V2:
        return deepcopy(state)
    if state.get('version') != POLICY_VERSION:
        raise ValueError('unsupported_profit_policy_version')
    price, stamp = _quote(quote, now, state['price_coordinate'], state['max_quote_age_seconds'])
    if stamp < _time(state['last_quote_timestamp']):
        raise ValueError('out_of_order_migration_quote')
    if stamp > _time(state['last_quote_timestamp']) and quote['receipt_id'] == state['last_quote_receipt_id']:
        raise ValueError('duplicate_migration_quote_receipt')
    if stamp == _time(state['last_quote_timestamp']) and (
            quote['receipt_id'] != state['last_quote_receipt_id'] or price > state['observed_high']):
        raise ValueError('inconsistent_migration_quote')
    a0 = _atr(atr_receipt, quote, state['price_coordinate'], state['max_atr_age_seconds'], now)
    s = deepcopy(state)
    reasons = []
    if stamp > _time(state['last_quote_timestamp']):
        observed = evaluate_profit_policy(state, quote=quote, now=now,
            atr_receipt=atr_receipt, protected_filled_shares=state['protected_filled_shares'])
        if not observed['valid']:
            raise ValueError('invalid_migration_observation:' + ','.join(observed['reasons']))
        s = observed['state']
        # Preserve the actual old lines/activation. The cutover receipt may
        # observe a new high and hit old risks, but must not create V1 lines
        # that would then be carried forward as if previously effective.
        for name in ('protect_line', 'core_line', 'protect_line_effective_after',
                     'core_line_effective_after', 'active'):
            s[name] = state[name]
        # V1's loop can replace a hard-stop or older pending reason with its
        # core-line reason. Migration preserves the highest-priority latch.
        if price <= state['original_stop_price']:
            s['full_exit_latched_reason'] = 'original_hard_stop'
        elif state['full_exit_latched_reason']:
            s['full_exit_latched_reason'] = state['full_exit_latched_reason']
        reasons.extend(reason for reason in observed['reasons']
                       if reason in ('original_hard_stop', 'trend_core_line', 'profit_protect_line'))
    buffer = _v2_cost_buffer(s['actual_entry_price'], s['fee_break_even_price'], round_trip_cost_buffer)
    distance = max(.75*a0, buffer)
    high = max(_number(s['observed_high'], 'observed_high'), price)
    s.update(version=POLICY_VERSION_V2, migrated_from_version=POLICY_VERSION,
             migrated_at=quote['timestamp'], migration=True,
             entry_atr=a0, entry_atr_receipt=deepcopy(atr_receipt),
             entry_atr_origin='migration_current_verified_atr',
             round_trip_cost_buffer=buffer, significant_profit_distance=distance,
             activation_price=s['actual_entry_price']+distance,
             observed_high=high, active=bool(s['active']) or high >= s['actual_entry_price']+distance,
             last_quote_timestamp=quote['timestamp'], last_quote_receipt_id=quote['receipt_id'])
    _tighten_v2(s, quote, atr_receipt, reasons, now)
    s['migration_reasons'] = reasons
    return s


def evaluate_profit_policy_v2(state, *, quote, now, atr_receipt=None,
                              protected_filled_shares=0, total_remaining_shares=None,
                              full_exit_reason=None, weak_context=False):
    """Evaluate old effective lines first, then raise V2 lines for later quotes.

    Only literal True enables weak-context tightening; upstream owns evidence
    verification. No context can relax an effective line or a latched intent.
    The caller owns T+1/sellability and records only confirmed cumulative fills.
    """
    s = deepcopy(state)
    if s.get('version') != POLICY_VERSION_V2:
        raise ValueError('unsupported_profit_policy_version')
    reasons = []
    try:
        price, stamp = _quote(quote, now, s['price_coordinate'], s['max_quote_age_seconds'])
        if stamp <= _time(s['last_quote_timestamp']) or quote['receipt_id'] == s['last_quote_receipt_id']:
            raise ValueError('duplicate_or_out_of_order_quote')
        filled = _shares(protected_filled_shares, 'protected_filled_shares')
        if filled > s['protected_target_shares'] or filled < s['protected_filled_shares']:
            raise ValueError('invalid_cumulative_protected_fills')
        remaining = s['initial_quantity']-filled if total_remaining_shares is None else _shares(total_remaining_shares, 'total_remaining_shares')
        if remaining > s['initial_quantity']-filled:
            raise ValueError('remaining_exceeds_unfilled_lot')
    except (ValueError, KeyError) as exc:
        return _result(s, False, [str(exc)])
    s['protected_filled_shares'] = filled
    if price <= s['original_stop_price']:
        s['full_exit_latched_reason'] = 'original_hard_stop'
        reasons.append('original_hard_stop')
    if full_exit_reason in ('fixed_take', 'fixed_take_profit', 'take_profit'):
        reasons.append('fixed_take_milestone_only')
    elif full_exit_reason:
        # Exit arbitration supplies confirmed native structural/event reasons.
        if not s['full_exit_latched_reason']:
            s['full_exit_latched_reason'] = str(full_exit_reason)
        reasons.append('native_full_exit:' + str(full_exit_reason))
    for name in ('core_line', 'protect_line'):
        old, effective = s[name], s[name + '_effective_after']
        if old is not None and effective and stamp > _time(effective) and price <= old:
            if name == 'core_line' and s['core_target_shares'] > 0:
                if not s['full_exit_latched_reason']:
                    s['full_exit_latched_reason'] = 'trend_core_line'
                reasons.append('trend_core_line')
            if name == 'protect_line':
                s['protection_triggered'] = True
                reasons.append('profit_protect_line')
    s['observed_high'] = max(s['observed_high'], price)
    if not s['active'] and s['observed_high'] >= s['activation_price']:
        s['active'] = True
        reasons.append('significant_profit_activated')
    _tighten_v2(s, quote, atr_receipt, reasons, now, weak_context)
    s['last_quote_timestamp'], s['last_quote_receipt_id'] = quote['timestamp'], quote['receipt_id']
    return _result(s, True, reasons or ['no_exit_trigger'], remaining)
