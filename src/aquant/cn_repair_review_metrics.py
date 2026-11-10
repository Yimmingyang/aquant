"""Causal fixed-session observations, deliberately separate from paper returns.

Inputs are caller-owned immutable report snapshots. No I/O, clock, orders, or
feature reconstruction occurs here. A factor is the raw-to-adjusted multiplier;
one terminal factor divides every displayed price, including the frozen anchor.
The native close contract delegates to its original strategy interpreter.
"""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from math import frexp, isfinite, ldexp

CN = timezone(timedelta(hours=8))
PROTOCOL = 'repair-observation-d1-open-v1'


def _dt(value):
    value = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('timestamp_requires_timezone')
    return value.astimezone(CN)


def _close(day):
    return datetime.combine(date.fromisoformat(day), time(15), CN)


def _number(value):
    try:
        value = float(value)
        return value if isfinite(value) and value > 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def _fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def _ratio(numerators, denominators):
    """Multiply/divide finite prices without overflowing a shared factor first."""
    mantissa, exponent = 1.0, 0
    for values, direction in ((numerators, 1), (denominators, -1)):
        for value in values:
            fraction, power = frexp(value)
            mantissa = mantissa*fraction if direction == 1 else mantissa/fraction
            exponent += direction*power
    try:
        result = ldexp(mantissa, exponent)
        return result if isfinite(result) and result > 0 else None
    except OverflowError:
        return None


def _snapshot(rows, cutoff, dates, gaps, label):
    """Retain invalid dates explicitly; never substitute the following bar."""
    out = {}
    duplicates = set()
    wanted = set(dates)
    for raw in rows:
        day = str(raw.get('date', raw.get('trade_date', '')))[:10]
        if day not in wanted:
            continue
        try:
            if _close(day) > cutoff:
                continue
            if raw.get('available_at') and _dt(raw['available_at']) > cutoff:
                continue
            if raw.get('factor_known_at') and _dt(raw['factor_known_at']) > cutoff:
                continue
        except (ValueError, TypeError):
            gaps.append(label+':invalid_availability:'+day)
            continue
        if day in out:
            duplicates.add(day)
        values = {key: _number(raw.get(key)) for key in ('open', 'high', 'low', 'close', 'factor')}
        price_valid = all(values[k] is not None for k in ('open', 'high', 'low', 'close'))
        if price_valid:
            price_valid = (values['low'] <= min(values['open'], values['close']) <=
                           max(values['open'], values['close']) <= values['high'])
        if raw.get('complete', True) is not True:
            price_valid = False
        values.update(date=day, valid=bool(price_valid and values['factor'] is not None),
                      price_valid=bool(price_valid))
        out[day] = values
    for day in duplicates:
        out[day]['valid'] = out[day]['price_valid'] = False
        gaps.append(label+':duplicate_date:'+day)
    return out


def _window_metrics(days, data):
    missing = [d for d in days if not data.get(d, {}).get('valid')]
    if missing or not days:
        return None, missing
    rows = [data[d] for d in days]
    reference = (rows[0]['open'], rows[0]['factor'])
    relative = [{key: _ratio((r[key], r['factor']), reference)
                 for key in ('close', 'high', 'low')} for r in rows]
    missing = [r['date'] for r, values in zip(rows, relative) if any(v is None for v in values.values())]
    if missing:
        return None, missing
    closes = [r['close'] for r in relative]
    peak, drawdown = closes[0], 0.0
    for close in closes:
        peak = max(peak, close)
        drawdown = max(drawdown, 1-close/peak)
    return dict(return_=closes[-1]-1, max_drawdown=drawdown,
                max_adverse=max(0.0, 1-min(r['low'] for r in relative)),
                max_favorable=max(0.0, max(r['high'] for r in relative)-1)), []


def _invalidation(event, data, days, known, cutoff, calendar_ok):
    contract = event.get('contract')
    unknown = lambda reason: dict(status='unknown', at=None, reason=reason)
    if known > cutoff:
        return unknown('event_not_known_at_cutoff')
    if not calendar_ok:
        return unknown('calendar_unreliable')
    if not isinstance(contract, dict) or not _number(contract.get('invalidation_price')):
        return unknown('original_contract_missing')
    mode = contract.get('invalidation_mode', contract.get('condition', 'close'))
    if mode not in ('close', 'intraday'):
        return unknown('unsupported_original_contract_mode')
    required = ('entry_date', 'strategy_version', 'target_price', 'max_holding_sessions')
    if mode == 'close' and (any(k not in contract for k in required) or
                            not _number(contract.get('target_price')) or
                            not _number(contract.get('max_holding_sessions'))):
        return unknown('original_contract_incomplete')
    stop = float(contract['invalidation_price'])
    take = _number(contract.get('target_price'))
    anchor_factor = _number(event.get('anchor_factor'))
    uncertainty = None
    history = []
    tracked = 0
    # Original interpreter counts all post-entry sessions, including pre-D1.
    from .cn_repair_strategy import exit_repair
    for day in days:
        row = data.get(day)
        if row and row['price_valid']:
            # exit_repair uses only close/date/evidence, but its original _bars
            # adapter requires positive volume. This validation-only sentinel
            # never enters a market observation, feature, fill, or trade output.
            history.append(dict(date=day, close=row['close'], high=row['high'], low=row['low'], volume=1))
        if day < known.date().isoformat() or _close(day) < known:
            continue
        tracked += 1
        if not row or not row['valid']:
            uncertainty = uncertainty or 'missing_contract_tracking_bar_or_factor'
            continue
        if anchor_factor is None:
            uncertainty = uncertainty or 'original_anchor_factor_missing'
            continue
        if row['factor'] != anchor_factor and contract.get('corporate_action_policy') not in ('raw_unchanged', 'raw_price'):
            uncertainty = uncertainty or 'corporate_action_original_contract_ambiguous'
            continue
        # Once original corporate-action handling is unknown, later raw prices
        # cannot establish a contract decision by silently adjusting the stop.
        if uncertainty and 'corporate_action' in uncertainty:
            continue
        same_day = day == known.date().isoformat()
        if mode == 'intraday':
            touched = row['low'] <= stop
            target_touched = take is not None and row['high'] >= take
            if same_day and known.time() > time(9, 30) and (touched or target_touched):
                uncertainty = uncertainty or 'intraday_recommendation_bar_order_unknown'
                continue
            if touched and target_touched:
                uncertainty = uncertainty or 'stop_take_intraday_order_unknown'
                continue
            if touched:
                return dict(status='invalidated', at=day+'T15:00:00+08:00',
                            reason='intraday_invalidation_touched', uncertain_before=bool(uncertainty),
                            earliest_date_known=not bool(uncertainty), uncertainty_reason=uncertainty)
            if target_touched:
                return unknown(uncertainty) if uncertainty else dict(status='intact', at=None,
                    reason='prior_peak_reached', ended_at=day+'T15:00:00+08:00')
        else:
            # Only evidence actually available by each historical close may be
            # passed to the original interpreter; future news has no influence.
            adverse = False
            for evidence in event.get('evidence_refs') or []:
                if not isinstance(evidence, dict) or evidence.get('positive') is not False:
                    continue
                if evidence.get('kind') != 'operating' or not evidence.get('available_at'):
                    continue
                try:
                    adverse |= known <= _dt(evidence['available_at']) <= min(_close(day), cutoff)
                except (ValueError, TypeError):
                    continue
            decision = exit_repair(history, contract, _close(day).isoformat(), adverse_operating_evidence=adverse)
            if decision.get('action') == 'watch':
                uncertainty = uncertainty or 'original_contract_interpreter_data_gap'
            if decision.get('action') == 'exit':
                reason = decision.get('reason')
                if reason == 'prior_peak_reached':
                    return unknown(uncertainty) if uncertainty else dict(status='intact', at=None,
                        reason=reason, ended_at=day+'T15:00:00+08:00')
                return dict(status='invalidated', at=day+'T15:00:00+08:00', reason=reason,
                            uncertain_before=bool(uncertainty), earliest_date_known=not bool(uncertainty),
                            uncertainty_reason=uncertainty)
    if uncertainty:
        return unknown(uncertainty)
    if not tracked:
        return unknown('no_post_recommendation_complete_bar')
    return dict(status='intact', at=None, reason='no_original_invalidation_observed')


def evaluate_observation(event, stock_rows, benchmark_rows, calendar, cutoff):
    """Evaluate fixed D1-open 5/10/20 sessions using a frozen data snapshot.

    Ratios are decimal (0.01 is 1%). Missing benchmark data leaves the stock
    result visible but marks the combined window insufficient. ``chart.stock``
    and ``chart.benchmark`` are normalized close / D1-open ratios. ``d1.open``
    is raw and ``adjusted_open`` shares the chart's fixed price coordinate.
    Unknown invalidation is never interpreted as a successful structure.
    """
    end = _dt(cutoff)
    known = _dt(event['known_at'])
    gaps = []
    calendar_ok = calendar.get('complete') is True
    try:
        calendar_ok &= _dt(calendar['known_at']) <= end
    except (KeyError, ValueError, TypeError):
        calendar_ok = False
    days = []
    for day in calendar.get('days', []):
        try:
            if _close(day) <= end:
                days.append(day)
        except (ValueError, TypeError):
            calendar_ok = False
    if len(days) != len(set(days)):
        calendar_ok = False
    days = sorted(set(days))
    if not calendar_ok:
        gaps.append('calendar_unreliable_or_not_known_at_cutoff')
    if known > end:
        gaps.append('event_not_known_at_cutoff')
    after = [d for d in days if d > known.date().isoformat()][:20] if known <= end else []
    before = [d for d in days if d < known.date().isoformat()][-20:]
    if known.date().isoformat() in days:
        before.append(known.date().isoformat())
    displayed = before + after
    # Keep history through the signal date for the original contract's count;
    # charts and factor fingerprints remain bounded to the displayed snapshot.
    entry_date = (event.get('contract') or {}).get('entry_date', event.get('signal_date', ''))
    tracking_days = [d for d in days if d >= min(str(entry_date), known.date().isoformat()) and
                     (not after or d <= after[-1])]
    needed = sorted(set(displayed + tracking_days))
    stock = _snapshot(stock_rows, end, needed, gaps, 'stock')
    benchmark = _snapshot(benchmark_rows, end, displayed, gaps, 'benchmark')
    for label, data in (('stock', stock), ('benchmark', benchmark)):
        missing = [d for d in displayed if not data.get(d, {}).get('valid')]
        if missing:
            gaps.append(label+'_chart_missing:'+','.join(missing))
    normalizer = next((stock[d]['factor'] for d in reversed(displayed)
                       if stock.get(d, {}).get('valid')), None)
    d1_day = after[0] if after else None
    first = stock.get(d1_day, {})
    d1 = None
    if d1_day and first.get('valid') and calendar_ok and known <= end:
        d1 = dict(date=d1_day, open=first['open'], factor=first['factor'],
                  adjusted_open=_ratio((first['open'], first['factor']), (normalizer,)))
    windows = {}
    for n in (5, 10, 20):
        selected = after[:n]
        window = dict(status='not_due', **{'return': None}, benchmark_return=None,
                      excess_return=None, max_drawdown=None, max_adverse=None,
                      max_favorable=None, missing_dates=[], endpoint=selected[-1] if len(selected) == n else None)
        if not calendar_ok or known > end:
            window['status'] = 'insufficient_data'
        elif len(selected) == n:
            values, missing = _window_metrics(selected, stock)
            base_values, base_missing = _window_metrics(selected, benchmark)
            window['missing_dates'] = sorted(set(missing + base_missing))
            window['status'] = 'complete' if values and base_values else 'insufficient_data'
            if values:
                window.update({key: value for key, value in values.items() if key != 'return_'})
                window['return'] = values['return_']
            if base_values:
                window['benchmark_return'] = base_values['return_']
            if values and base_values:
                window['excess_return'] = values['return_']-base_values['return_']
            if missing:
                gaps.append('stock_window_'+str(n)+':'+','.join(missing))
            if base_missing:
                gaps.append('benchmark_window_'+str(n)+':'+','.join(base_missing))
        windows[str(n)] = window
        window['structure_status'] = 'unknown'
        if window['endpoint'] and calendar_ok and known <= end:
            local_days = [d for d in tracking_days if d <= window['endpoint']]
            window['invalidation'] = _invalidation(event, stock, local_days, known,
                                                   _close(window['endpoint']), calendar_ok)
            window['structure_status'] = window['invalidation']['status']
    anchor_factor = _number(event.get('anchor_factor'))
    stop = _number((event.get('contract') or {}).get('invalidation_price'))
    if stop and anchor_factor is None:
        gaps.append('original_anchor_factor_missing_stop_not_mapped')
    reference = (first['open'], first['factor']) if first.get('valid') else None
    base_first = benchmark.get(d1_day, {})
    base_reference = (base_first['open'], base_first['factor']) if base_first.get('valid') else None
    chart = []
    for day in displayed:
        row, base = stock.get(day, {}), benchmark.get(day, {})
        adjusted = _ratio((row['close'], row['factor']), (normalizer,)) if row.get('valid') and normalizer else None
        chart.append(dict(date=day, stock=_ratio((row['close'], row['factor']), reference) if row.get('valid') and reference else None,
                          benchmark=_ratio((base['close'], base['factor']), base_reference) if base.get('valid') and base_reference else None,
                          raw_close=row.get('close') if row.get('price_valid') else None,
                          adjusted_close=adjusted, factor=row.get('factor'),
                          mapped_stop=_ratio((stop, anchor_factor), (normalizer,)) if stop and anchor_factor and normalizer else None))
        if row.get('valid') and adjusted is None:
            gaps.append('chart_adjusted_price_unrepresentable:'+day)
    invalidation = _invalidation(event, stock, tracking_days, known, end, calendar_ok)
    if invalidation['status'] == 'unknown' or invalidation.get('uncertain_before'):
        gaps.append('invalidation:'+invalidation['reason'])
    factors = {label: [[d, data.get(d, {}).get('factor')] for d in displayed]
               for label, data in (('stock', stock), ('benchmark', benchmark))}
    factors['anchor_factor'] = anchor_factor
    calendar_snapshot = dict(days=displayed, known_at=calendar.get('known_at'),
                             source=calendar.get('source'), complete=calendar_ok)
    return dict(windows=windows, d1=d1, invalidation=invalidation, chart=chart,
                factor_fingerprint=_fingerprint(factors),
                calendar_fingerprint=_fingerprint(calendar_snapshot),
                gaps=sorted(set(gaps)), cutoff=end.isoformat(), protocol=PROTOCOL)
