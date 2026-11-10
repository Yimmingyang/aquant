"""Independent daily-close repair discovery. Effect unvalidated; paper trial only.

No execution or account policy lives here. Contract exits are intentions subject
to the shared executor (including batch ownership, T+1 and account guards).
"""
from datetime import datetime, time, timedelta, timezone
from math import isfinite

VERSION = 'trend-repair-0.1.0'
MANAGER = 'trend_repair'
CN = timezone(timedelta(hours=8))
PARAMETERS = dict(history=70, prior_gain=.20, adjustment_min=.08,
                  adjustment_max=.35, deep_threshold=.18, repair_min=.04,
                  repair_max=.15, relative_strength_min=.01,
                  evidence_max_days=180, stop_buffer=.02, max_holding_sessions=20)


def _dt(value):
    value = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return value.replace(tzinfo=CN) if value.tzinfo is None else value


def _records(frame):
    return frame.to_dict('records') if hasattr(frame, 'to_dict') else list(frame)


def _bars(frame, decision, benchmark=False):
    rows = []
    for raw in _records(frame):
        day = _dt(raw.get('trade_date', raw.get('date'))).date()
        close_time = datetime.combine(day, time(15), CN)
        # Future rows have no influence; same-day forming rows cannot confirm.
        if close_time > decision:
            continue
        if raw.get('complete', True) is not True:
            raise ValueError('incomplete_daily_bar')
        if _dt(raw.get('available_at', close_time)) > decision:
            raise ValueError('unavailable_daily_bar')
        row = {'date': day, 'close': float(raw['close'])}
        for key in (() if benchmark else ('high', 'low', 'volume')):
            row[key] = float(raw[key])
        if any(not isfinite(v) or v <= 0 for k, v in row.items() if k != 'date'):
            raise ValueError('invalid_nonpositive_or_nonfinite_bar')
        if not benchmark and not row['low'] <= row['close'] <= row['high']:
            raise ValueError('invalid_ohlc')
        rows.append(row)
    rows.sort(key=lambda r: r['date'])
    if len({r['date'] for r in rows}) != len(rows):
        raise ValueError('duplicate_daily_bar')
    return rows


def evaluate_repair(frame, benchmark, operating_evidence, decision_time, symbol=''):
    """Return entry/watch/reject. Evidence: kind, positive, detail, source,
    available_at; only contemporaneously available real operating facts qualify.
    Benchmark must share the last 21 dates. No native-strategy hit is needed.
    """
    result = dict(manager_id=MANAGER, strategy_version=VERSION, symbol=symbol,
                  effect_status='unvalidated_paper_trial', status='reject',
                  reasons=[], evidence=[], shape=None, contract=None)
    def end(status, reason):
        result['status'] = status
        result['reasons'].append(reason)
        return result
    try:
        decision = _dt(decision_time)
        bars = _bars(frame, decision)
        bench = _bars(benchmark, decision, True)
    except (TypeError, ValueError, KeyError, OverflowError) as exc:
        return end('reject', 'data_quality:' + str(exc))
    if len(bars) < PARAMETERS['history']:
        return end('watch', 'data_gap:70_complete_sessions_required')
    bars = bars[-70:]
    c = [r['close'] for r in bars]
    # Peak must precede at least three adjustment sessions; trend measured
    # from 20 sessions before the peak rather than retrospectively to today.
    peak_i = max(range(20, 67), key=lambda i: bars[i]['high'])
    peak = bars[peak_i]['high']
    gain = c[peak_i] / c[peak_i-20] - 1
    trough_i = min(range(peak_i+1, 69), key=lambda i: bars[i]['low'])
    trough = bars[trough_i]['low']
    adjustment = 1 - trough / peak
    repair = c[-1] / trough - 1
    result['metrics'] = dict(prior_gain=gain, adjustment=adjustment, repair=repair)
    result['shape'] = 'deep_repair' if adjustment >= PARAMETERS['deep_threshold'] else 'normal_consolidation'
    if gain < .20 or not .08 <= adjustment <= .35:
        return end('reject', 'prior_trend_or_material_adjustment_failed')
    if not .04 <= repair <= .15 or c[-1] <= c[-2] or c[-1] <= max(c[-4:-1]):
        return end('watch', 'early_right_repair_unconfirmed')
    bmap = {r['date']: r['close'] for r in bench}
    if any(r['date'] not in bmap for r in bars[-21:]):
        return end('watch', 'data_gap:aligned_benchmark_required')
    relative = c[-1]/c[-21] - bmap[bars[-1]['date']]/bmap[bars[-21]['date']]
    result['metrics']['relative_strength_20'] = relative
    if relative < .01:
        return end('watch', 'relative_strength_insufficient')
    evidence = []
    for item in operating_evidence or []:
        try:
            age = decision - _dt(item['available_at'])
            if timedelta(0) <= age <= timedelta(days=180) and item.get('kind') == 'operating' and item.get('source') and item.get('detail'):
                evidence.append(dict(item))
        except (ValueError, KeyError, TypeError):
            continue
    if any(item.get('positive') is False for item in evidence):
        return end('reject', 'adverse_operating_evidence')
    result['evidence'] = [e for e in evidence if e.get('positive') is True]
    if not result['evidence']:
        return end('watch', 'data_gap:available_operating_evidence_required')
    result['contract'] = dict(strategy_version=VERSION, entry_date=str(bars[-1]['date']),
        entry_reference=c[-1], invalidation_price=trough*.98, target_price=peak,
        max_holding_sessions=20, entry_timing='next_session_shared_executor',
        failure_conditions=['close_below_invalidation', 'adverse_operating_evidence', 'time_expiry'],
        account_guard='shared_executor_unchanged', effect_status='unvalidated_paper_trial')
    return end('entry', 'prior_uptrend_adjustment_early_repair_with_relative_strength_and_operating_evidence')


def exit_repair(frame, contract, decision_time, adverse_operating_evidence=False):
    """Use the original batch contract, irrespective of current active version.
    Close-based intentions; never claim an intraday stop fill or executable sale.
    """
    try:
        rows = _bars(frame, _dt(decision_time))
        if not rows:
            return dict(action='watch', reason='data_gap')
        last = rows[-1]
        if str(last['date']) <= contract['entry_date']:
            return dict(action='hold', reason='no_post_entry_close')
        reason = None
        if adverse_operating_evidence:
            reason = 'adverse_operating_evidence'
        elif last['close'] < contract['invalidation_price']:
            reason = 'close_below_invalidation'
        elif last['close'] >= contract['target_price']:
            reason = 'prior_peak_reached'
        elif sum(str(r['date']) > contract['entry_date'] for r in rows) >= contract['max_holding_sessions']:
            reason = 'time_expiry'
        return dict(action='exit' if reason else 'hold', reason=reason,
                    contract_version=contract['strategy_version'], execution='shared_executor')
    except (ValueError, KeyError, TypeError) as exc:
        return dict(action='watch', reason='data_quality:' + str(exc))
