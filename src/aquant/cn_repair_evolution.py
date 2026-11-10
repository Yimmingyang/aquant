"""Bounded, entry-only repair evolution. No orders, network or executable rules.

Cohorts are complete PRE-FILTER frozen opportunity populations, never survivors.
Their shared event/observation schema is in the approved weekly-review plan.
Only ``live_recommendation`` is admissible. Industry is the event-time industry;
if the data adapter cannot prove it, it must supply None, not a current label.

propose accepts a records list or {records, candidates:[{feature,op,value}]} and
returns {experiments,rejected,readiness}. readiness is computed from the actual
cohort, including the number of complete, reliable mature weeks and blockers.
Without candidates it deterministically proposes the next untried registered
conditions, at most two new hypotheses per current week; it never optimizes
thresholds from validation results. Once exhausted it only appends evidence.
freeze accepts records or {records,validation_start}; default is next Monday.
The four calendar weeks are reserved atomically for the proposal-week batch.
All candidates must freeze before any batch validation result is inspected.
The first passing validation candidate is selected irrevocably before shadow;
other candidates' comparisons remain recorded, but cannot become fallbacks.
validate stages are validation, shadow and monitor (rolling post-activation).

record_compatibility(id, report_path, now) reads a regression runner's JSON:
{protocol:'repair-compatibility-v1', experiment_id, policy_hash, completed_at,
 source_hashes:{absolute_source_path:sha256},
 suites:[{id,tests:positive_int,failures:0,errors:0,skipped:0}]}.
All COMPATIBILITY_SUITES and COMPATIBILITY_SOURCES including this running
module's hash are required. Integration must run the real named suites.
This is local trusted regression evidence, not a public API or a
caller-passed success flag. It is copied/hash-bound and source hashes rechecked
on activation and batch loading. No code or commands from the report execute.

bind_batch returns a JSON policy {enabled,version,config,protocol,registry_hash,
hash}. Existing day bindings are immutable; activation starts strictly AFTER
both activation date and the latest bound signal date. Emergency rollback
supersedes an unsafe old binding on the entry path only, with an audit record.
Tables are append-only rr_* research tables; state() includes the entire audit.
"""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sqlite3
import sys
from statistics import median

CN = timezone(timedelta(hours=8))
BASE_VERSION = 'trend-repair-0.1.0'
PROTOCOL = 'repair-evolution-d20-v1'
COMPATIBILITY_SUITES = ('executor_compatibility', 'old_risk_regression', 'ownership',
                        'capital_cap', 't_plus_one', 'old_exit_contract', 'cross_version_dedupe', 'exit_protection')
COMPATIBILITY_SOURCES = ('cn_manager_execution.py', 'cn_manager_ownership.py',
                        'cn_manager_capacity.py', 'cn_repair_strategy.py', 'cn_repair_evolution.py',
                        'cn_manager_adapter.py','cn_exit_batches.py','cn_exit_policy.py','cn_exit_state.py',
                        'cn_exit_manager.py','cn_exit_audit.py','cn_repair_compatibility.py')
# Bounds mirror cn_repair_strategy.PARAMETERS; only the listed tighter values
# are executable. Changing this registry invalidates old attestations/policies.
REGISTRY = (
    {'feature': 'relative_strength_20', 'op': 'gte', 'base': .01, 'values': (.02, .03)},
    {'feature': 'adjustment', 'op': 'lte', 'base': .35, 'values': (.30, .25)},
    {'feature': 'repair', 'op': 'lte', 'base': .15, 'values': (.12, .10)},
)
TABLES = ('rr_experiments', 'rr_evolution_log', 'rr_policy', 'rr_batches')


def _json(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _digest(obj):
    return sha256(_json(obj).encode('utf8')).hexdigest()


def _dt(value):
    result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if result.tzinfo is None:
        raise ValueError('explicit_timezone_required')
    return result.astimezone(CN)


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _week(value):
    day = date.fromisoformat(str(value))
    if day.weekday() != 0:
        raise ValueError('week_must_be_monday')
    return str(day)


def _weeks(start, count=4):
    start = date.fromisoformat(_week(start))
    return [str(start + timedelta(weeks=i)) for i in range(count)]


def _next_week(now):
    day = _dt(now).date()
    return str(day + timedelta(days=7 - day.weekday()))


def _records(value):
    return value.get('records', []) if isinstance(value, dict) else list(value or [])


def _cohort_hash(records):
    return _digest(sorted(records, key=lambda r: r['opportunity_id']))


def _condition(config):
    if not isinstance(config, dict) or set(config) != {'feature', 'op', 'value'}:
        raise ValueError('exactly_one_registered_condition_required')
    if not _number(config['value']):
        raise ValueError('finite_registered_threshold_required')
    for item in REGISTRY:
        if config['feature'] == item['feature'] and config['op'] == item['op'] and config['value'] in item['values']:
            return dict(config)
    raise ValueError('unregistered_or_not_tightening')


def _policy(config=None, experiment_id=''):
    value = {'enabled': config is not None, 'version': ('trend-repair-entry-' + experiment_id[:16])
             if config is not None else BASE_VERSION, 'config': config,
             'protocol': PROTOCOL, 'registry_hash': _digest(REGISTRY)}
    value['hash'] = _digest(value)
    return value


def _validate_policy(policy):
    if not isinstance(policy, dict) or set(policy) != {'enabled', 'version', 'config', 'protocol', 'registry_hash', 'hash'}:
        raise ValueError('policy_shape_corruption')
    if policy['hash'] != _digest({k: v for k, v in policy.items() if k != 'hash'}):
        raise ValueError('policy_digest_corruption')
    if policy['protocol'] != PROTOCOL or policy['registry_hash'] != _digest(REGISTRY):
        raise ValueError('registry_or_protocol_corruption')
    if policy['enabled'] is True:
        _condition(policy['config'])
    elif policy['enabled'] is not False or policy['config'] is not None or policy['version'] != BASE_VERSION:
        raise ValueError('policy_enabled_corruption')
    return policy


def _kept(record, config):
    features = record.get('features')
    value = features.get(config['feature']) if isinstance(features, dict) else None
    if not _number(value):
        raise ValueError('frozen_feature_missing')
    return value >= config['value'] if config['op'] == 'gte' else value <= config['value']


def filter_entry(raw, policy):
    """Preserve native identity when disabled or non-entry; never alter exits.

    An invalid configuration or missing feature denies only native new entries.
    Native reasons and the old exit contract are retained without mutation.
    """
    if raw.get('manager_id', 'trend_repair') != 'trend_repair':
        return raw
    if str(raw.get('action', '')).upper() in ('SELL', 'EXIT'):
        return raw
    if raw.get('status') != 'entry' and str(raw.get('action', '')).upper() != 'BUY':
        return raw
    if policy is None:
        return raw
    try:
        _validate_policy(policy)
        if not policy['enabled']:
            return raw
        allowed = _kept({'features': raw.get('metrics', raw.get('features', {}))}, policy['config'])
        reason = 'validated_entry_filter_not_met'
    except (ValueError, TypeError, KeyError, OverflowError):
        allowed, reason = False, 'entry_policy_integrity_or_feature_gap'
    result = dict(raw)
    if not allowed:
        if 'status' in raw:
            result['status'] = 'watch'
        if str(raw.get('action', '')).upper() == 'BUY':
            result['action'] = 'watch'
        result['reasons'] = list(raw.get('reasons') or []) + [reason]
    safe_policy = policy if isinstance(policy, dict) else {}
    result['entry_policy'] = {'version': safe_policy.get('version'), 'hash': safe_policy.get('hash'), 'allowed': allowed}
    return result


def _window(record):
    observation = record.get('observation')
    windows = observation.get('windows') if isinstance(observation, dict) else None
    window = windows.get('20') if isinstance(windows, dict) else None
    return window if isinstance(window, dict) else {}


def _quality(records, now=None):
    errors, ids, versions = [], set(), set()
    for r in records:
        try:
            oid = r['opportunity_id']
            if not oid or oid in ids:
                errors.append('duplicate_or_missing_opportunity')
            ids.add(oid)
            if not r.get('symbol') or not r.get('industry'):
                errors.append('symbol_or_historical_industry_missing')
            if r.get('source_class') != 'live_recommendation':
                errors.append('unreliable_source')
            known, outcome = _dt(r['known_at']), _dt(r['outcome_known_at'])
            expected_week = str(known.date() - timedelta(days=known.weekday()))
            if r['week'] != expected_week:
                errors.append('event_week_mismatch')
            if now is not None and (outcome > _dt(now) or known > _dt(now)):
                errors.append('outcome_not_yet_known')
            if r.get('industry_known_at') and _dt(r['industry_known_at']) > known:
                errors.append('industry_not_known_at_event')
            if r.get('features_known_at') and _dt(r['features_known_at']) > known:
                errors.append('features_not_known_at_event')
            obs, window = r.get('observation') or {}, _window(r)
            d1 = obs.get('d1') or {}
            if not _number(d1.get('open')) or d1['open'] <= 0 or date.fromisoformat(d1['date']) <= known.date():
                errors.append('d1_missing_or_invalid')
            if window.get('status') != 'complete':
                errors.append('d20_not_complete')
            if any(not _number(window.get(k)) for k in ('return', 'benchmark_return', 'excess_return', 'max_drawdown')):
                errors.append('outcome_or_risk_missing')
            else:
                if not 0 <= window['max_drawdown'] <= 1:
                    errors.append('drawdown_must_be_nonnegative_loss')
                if abs(window['return'] - window['benchmark_return'] - window['excess_return']) > 1e-9:
                    errors.append('excess_return_inconsistent')
            endpoint = date.fromisoformat(window['endpoint'])
            if endpoint < date.fromisoformat(d1['date']) or outcome < datetime.combine(endpoint, time(15), CN):
                errors.append('label_window_time_inconsistent')
            if obs.get('invalidation', {}).get('status') not in ('intact', 'invalidated'):
                errors.append('invalidation_unknown')
            if obs.get('invalidation', {}).get('uncertain_before') or obs.get('gaps'):
                errors.append('observation_gap_or_unknown_ordering')
            if not obs.get('factor_fingerprint') or not obs.get('calendar_fingerprint'):
                errors.append('observation_provenance_missing')
            if obs.get('protocol') != 'repair-observation-d1-open-v1':
                errors.append('observation_protocol_mismatch')
            versions.add(r.get('strategy_version', BASE_VERSION))
        except (KeyError, TypeError, ValueError, OverflowError):
            errors.append('required_record_data_missing')
    if len(versions) > 1:
        errors.append('mixed_baseline_versions')
    return sorted(set(errors))


def _quantile(values, q):
    values = sorted(values)
    index = (len(values) - 1) * q
    low = int(index)
    return values[low] + (values[min(low + 1, len(values) - 1)] - values[low]) * (index - low)


def study_readiness(cohort, now):
    """Real cohort maturity gate, including when no feature is proposable."""
    records = _records(cohort)
    errors = _quality(records, now)
    weeks = sorted({r.get('week') for r in records if r.get('week')})
    mature_weeks = [w for w in weeks if not _quality([r for r in records if r.get('week') == w], now)]
    if len(mature_weeks) < 8:
        errors.append('study_requires_8_mature_weeks')
    if len(records) < 20:
        errors.append('each_group_requires_20_opportunities')
    return {'ready': not errors, 'mature_week_count': len(mature_weeks), 'mature_weeks': mature_weeks,
            'record_count': len(records), 'reliable_count': sum(r.get('source_class') == 'live_recommendation' for r in records),
            'blocks': sorted(set(errors)), 'protocol': PROTOCOL}


def _summary(records):
    excess = [_window(r)['excess_return'] for r in records]
    drawdowns = [_window(r)['max_drawdown'] for r in records]
    return {'count': len(records), 'industries': len({r['industry'] for r in records}),
            'median_excess': median(excess), 'positive_fraction': sum(v > 0 for v in excess) / len(excess),
            'drawdown_median': median(drawdowns), 'drawdown_p90': _quantile(drawdowns, .9),
            'invalidation_rate': sum(r['observation']['invalidation']['status'] == 'invalidated'
                                     for r in records) / len(records)}


def _population(baseline, filtered, expected_weeks=None, coverage=True):
    errors = []
    if len(baseline) < 20 or len(filtered) < 20:
        errors.append('each_group_requires_20_opportunities')
    for group in (baseline, filtered):
        if len({r.get('industry') for r in group if r.get('industry')}) < 3:
            errors.append('each_group_requires_3_historical_industries')
    weeks = expected_weeks if expected_weeks is not None else sorted({r['week'] for r in baseline})
    if coverage and (not baseline or len(filtered) / len(baseline) < .6):
        errors.append('overall_coverage_below_60_percent')
    for week in weeks:
        b = [r for r in baseline if r['week'] == week]
        f = [r for r in filtered if r['week'] == week]
        if len(b) < 3 or len(f) < 3:
            errors.append('weekly_each_group_requires_3_opportunities:' + week)
        if coverage and (not b or len(f) / len(b) < .6):
            errors.append('weekly_coverage_below_60_percent:' + week)
    return errors


def check_metrics(baseline, filtered):
    """Actual D20 calculations. Never trusts caller success/summary flags."""
    baseline, filtered = list(baseline), list(filtered)
    errors = _quality(baseline) + _quality(filtered)
    base_map = {r.get('opportunity_id'): r for r in baseline}
    if any(r != base_map.get(r.get('opportunity_id')) for r in filtered):
        errors.append('filtered_must_be_unchanged_baseline_subset')
    weeks = sorted({r.get('week', '') for r in baseline})
    if len(weeks) != 4:
        errors.append('requires_exactly_4_reserved_weeks')
    errors += _population(baseline, filtered, weeks)
    result = {'passed': False, 'blocks': sorted(set(errors)), 'quantile_method': 'linear-v1',
              'protocol': PROTOCOL, 'coverage': len(filtered) / len(baseline) if baseline else 0,
              'baseline_count': len(baseline), 'filtered_count': len(filtered)}
    if errors:
        return result
    b, f = _summary(baseline), _summary(filtered)
    diff = f['median_excess'] - b['median_excess']
    if diff < .01 - 1e-12:
        errors.append('median_excess_improvement_below_1pp')
    if f['positive_fraction'] < b['positive_fraction']:
        errors.append('positive_fraction_worse')
    for key in ('drawdown_median', 'drawdown_p90', 'invalidation_rate'):
        if f[key] > b[key] + 1e-12:
            errors.append(key + '_worse')
    per_week = []
    for week in weeks:
        wb = [r for r in baseline if r['week'] == week]
        wf = [r for r in filtered if r['week'] == week]
        sb, sf = _summary(wb), _summary(wf)
        wd = sf['median_excess'] - sb['median_excess']
        per_week.append({'week': week, 'baseline': sb, 'filtered': sf,
                         'median_excess_improvement': wd, 'coverage': len(wf) / len(wb)})
        if wd < -.02 - 1e-12:
            errors.append('week_below_minus_2pp:' + week)
    if sum(w['median_excess_improvement'] > 0 for w in per_week) < 3:
        errors.append('fewer_than_3_positive_weeks')
    leave_one = []
    for symbol in sorted({r['symbol'] for r in baseline}):
        lb = [r for r in baseline if r['symbol'] != symbol]
        lf = [r for r in filtered if r['symbol'] != symbol]
        delta = median([_window(r)['excess_return'] for r in lf]) - median([_window(r)['excess_return'] for r in lb]) if lb and lf else None
        leave_one.append({'symbol': symbol, 'median_excess_improvement': delta})
        if delta is None or delta <= 0:
            errors.append('leave_one_symbol_out_not_positive:' + symbol)
    result.update(passed=not errors, blocks=sorted(set(errors)), baseline=b, filtered=f,
                  median_excess_improvement=diff, weeks=per_week, leave_one_symbol_out=leave_one)
    kept_ids = {r['opportunity_id'] for r in filtered}
    removed = [r for r in baseline if r['opportunity_id'] not in kept_ids]
    cite = lambda r: {'opportunity_id': r['opportunity_id'], 'symbol': r['symbol'], 'week': r['week'],
                      'd20_excess': _window(r)['excess_return'], 'window': '20'}
    result['selection_cost'] = {'removed_count': len(removed), 'retained_fraction': result['coverage'],
                                'removed_positive_count': sum(_window(r)['excess_return'] > 0 for r in removed)}
    result['supporting_cases'] = [cite(r) for r in sorted(filtered, key=lambda r: _window(r)['excess_return'], reverse=True)[:3]]
    result['counterexamples'] = [dict(cite(r), reason='positive_native_opportunity_excluded') for r in
                                  sorted(removed, key=lambda r: _window(r)['excess_return'], reverse=True)[:3]
                                  if _window(r)['excess_return'] > 0]
    result['counterexamples'] += [dict(cite(r), reason='retained_nonpositive_opportunity') for r in
                                   sorted(filtered, key=lambda r: _window(r)['excess_return'])[:3]
                                   if _window(r)['excess_return'] <= 0]
    return result


class EvolutionStore:
    """Serialized SQLite research state, with immutable snapshots and audit."""
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            for table in TABLES:
                db.execute(f'CREATE TABLE IF NOT EXISTS {table} (seq INTEGER PRIMARY KEY, subject TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, checksum TEXT NOT NULL, created_at TEXT NOT NULL)')
                for verb in ('UPDATE', 'DELETE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_immutable_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'immutable evolution history'); END")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _append(self, db, table, subject, kind, payload, now):
        stamp = _dt(now).isoformat()
        text = _json(payload)
        checksum = _digest({'subject': subject, 'kind': kind, 'payload': payload, 'created_at': stamp})
        db.execute(f'INSERT INTO {table}(subject,kind,payload,checksum,created_at) VALUES(?,?,?,?,?)',
                   (subject, kind, text, checksum, stamp))

    def _read(self, db, table, subject=None, kind=None):
        rows = db.execute(f'SELECT subject,kind,payload,checksum,created_at FROM {table} ORDER BY seq').fetchall()
        result = []
        for subject_id, row_kind, text, checksum, stamp in rows:
            payload = json.loads(text)
            if checksum != _digest({'subject': subject_id, 'kind': row_kind, 'payload': payload, 'created_at': stamp}):
                raise ValueError('evolution_history_digest_corruption:' + table)
            if (subject is None or subject == subject_id) and (kind is None or kind == row_kind):
                result.append({'subject': subject_id, 'kind': row_kind, 'payload': payload, 'created_at': stamp})
        return result

    def _experiments(self, db):
        latest = {}
        for row in self._read(db, 'rr_experiments'):
            latest[row['subject']] = row['payload']
        return latest

    def _save(self, db, e, now):
        self._append(db, 'rr_experiments', e['id'], e['status'], e, now)
        return e

    def _audit(self, db, subject, kind, data, now):
        self._append(db, 'rr_evolution_log', subject, kind, data, now)

    def _attempt(self, db, e, stage, blocks, report, now):
        result = dict(e, blocks=sorted(set(blocks)))
        self._audit(db, e['id'], stage, {'blocks': result['blocks'], 'report': report, 'status': e['status']}, now)
        return result

    def propose(self, week, cohort, now):
        week, records = _week(week), _records(cohort)
        today = _dt(now).date()
        if week != str(today - timedelta(days=today.weekday())):
            raise ValueError('proposal_week_must_match_now')
        candidates = cohort.get('candidates') if isinstance(cohort, dict) else None
        answer = {'experiments': [], 'rejected': [], 'readiness': study_readiness(records, now)}
        with self._db() as db:
            experiments = self._experiments(db)
            if candidates is None:
                available = [{'feature': r['feature'], 'op': r['op'], 'value': value}
                             for r in REGISTRY for value in r['values']
                             if records and all(isinstance(x.get('features'), dict) and
                                                _number(x['features'].get(r['feature'])) for x in records)]
                tried = {e['hypothesis_hash'] for e in experiments.values()}
                untried = [c for c in available if _digest({'config': c, 'protocol': PROTOCOL, 'registry': REGISTRY}) not in tried]
                remaining = max(0, 2 - sum(e['week'] == week for e in experiments.values()))
                candidates = untried[:remaining]
                if not candidates:
                    candidates = [c for c in available if _digest({'config': c, 'protocol': PROTOCOL, 'registry': REGISTRY}) in tried][:2]
            for candidate in candidates:
                try:
                    config = _condition(candidate)
                    if not records or any(not _number(r.get('features', {}).get(config['feature'])) for r in records):
                        raise ValueError('frozen_feature_missing')
                    key = _digest({'config': config, 'protocol': PROTOCOL, 'registry': REGISTRY})
                    existing = next((e for e in experiments.values() if e['hypothesis_hash'] == key), None)
                    if existing:
                        self._audit(db, existing['id'], 'hypothesis_evidence_added',
                                    {'week': week, 'opportunity_ids': [r.get('opportunity_id') for r in records]}, now)
                        answer['experiments'].append(existing)
                        continue
                    if sum(e['week'] == week for e in experiments.values()) >= 2:
                        raise ValueError('weekly_hypothesis_limit')
                    eid = _digest({'hypothesis': key, 'week': week})[:24]
                    experiment = {'id': eid, 'week': week, 'batch_id': 'repair-' + week,
                                  'hypothesis_hash': key, 'status': 'proposed', 'proposed_at': _dt(now).isoformat(),
                                  'policy': _policy(config, eid), 'protocol': PROTOCOL,
                                  'hypothesis': '收紧一个原选股条件：'+{'relative_strength_20':'20日相对强度下限','adjustment':'调整幅度上限','repair':'修复幅度上限'}[config['feature']]+' '+str(round(config['value']*100,2))+'%；验证20日超额与风险是否改善',
                                  'expected_cost': '可能减少原合格机会；验证及影子每周与总体均至少保留60%',
                                  'evidence_ids': [r.get('opportunity_id') for r in records],
                                  'limitations': ['Observational correlated symbols/weeks, not independent trials.',
                                                 'At most two comparisons; no statistical significance claim.',
                                                 'Observation returns are not executable net trading returns.']}
                    self._save(db, experiment, now)
                    self._audit(db, eid, 'proposed', {'config': config, 'evidence_ids': experiment['evidence_ids']}, now)
                    experiments[eid] = experiment
                    answer['experiments'].append(experiment)
                except (ValueError, TypeError, KeyError) as exc:
                    rejection = {'candidate': repr(candidate), 'reason': str(exc)}
                    answer['rejected'].append(rejection)
                    self._audit(db, week, 'hypothesis_rejected', rejection, now)
            if not candidates:
                self._audit(db, week, 'no_proposable_frozen_feature', {'count': len(records)}, now)
        return answer

    def _reserve(self, db, batch, stage, weeks, now):
        reservations = self._read(db, 'rr_batches', kind='reservation')
        for row in reservations:
            old = row['payload']
            if old['batch_id'] == batch and old['stage'] == stage:
                if old['weeks'] != weeks:
                    raise ValueError('batch_interval_immutable')
                return
            if set(old['weeks']) & set(weeks):
                raise ValueError('interval_already_consumed')
        self._append(db, 'rr_batches', batch, 'reservation',
                     {'batch_id': batch, 'stage': stage, 'weeks': weeks, 'registered_at': _dt(now).isoformat()}, now)

    def freeze(self, experiment_id, study, now):
        records = _records(study)
        with self._db() as db:
            e = self._experiments(db)[experiment_id]
            if e['status'] != 'proposed':
                return e
            errors = _quality(records, now)
            if _dt(now) < _dt(e['proposed_at']):
                errors.append('freeze_precedes_proposal')
            mature_weeks = set(study_readiness(records, now)['mature_weeks'])
            if len(mature_weeks) < 8:
                errors.append('study_requires_8_mature_weeks')
            try:
                kept = [r for r in records if _kept(r, e['policy']['config'])]
            except (ValueError, KeyError, TypeError):
                kept = []
                errors.append('frozen_feature_missing')
            # Study has an eight-week and total-count gate, not the per-week
            # minimum that is specified only for validation and shadow.
            errors += _population(records, kept, [], coverage=False)
            start = study.get('validation_start', _next_week(now)) if isinstance(study, dict) else _next_week(now)
            try:
                weeks = _weeks(start)
                boundary = datetime.combine(date.fromisoformat(start), time(), CN)
                if boundary <= _dt(now):
                    errors.append('validation_must_be_future')
                if any(_dt(r['outcome_known_at']) >= boundary or date.fromisoformat(_window(r)['endpoint']) >= boundary.date() for r in records):
                    errors.append('study_label_window_overlaps_validation')
                if self._read(db, 'rr_batches', e['batch_id'], 'validation_seen'):
                    errors.append('batch_already_observed_no_late_candidate')
            except (ValueError, KeyError, TypeError):
                errors.append('invalid_validation_boundary_or_study_labels')
            if errors:
                return self._attempt(db, e, 'freeze_blocked', errors, {'mature_weeks': len(mature_weeks)}, now)
            for sibling in self._experiments(db).values():
                if sibling['batch_id'] == e['batch_id'] and sibling.get('study_hash') and sibling['study_hash'] != _cohort_hash(records):
                    return self._attempt(db, e, 'freeze_blocked', ['batch_study_population_mismatch'], {}, now)
            try:
                self._reserve(db, e['batch_id'], 'validation', weeks, now)
            except ValueError as exc:
                return self._attempt(db, e, 'freeze_blocked', [str(exc)], {}, now)
            e.update(status='frozen', frozen_at=_dt(now).isoformat(), validation_start=start,
                     validation_weeks=weeks, study_ids=[r['opportunity_id'] for r in records],
                     study_hash=_cohort_hash(records), study_label_end=max(r['outcome_known_at'] for r in records),
                     study_report={'weeks': sorted(mature_weeks), 'baseline': _summary(records), 'filtered': _summary(kept),
                                   'coverage': len(kept) / len(records)})
            self._audit(db, e['id'], 'frozen', {'policy': e['policy'], 'study': e['study_report'],
                                             'study_hash': e['study_hash'], 'validation_weeks': weeks}, now)
            return self._save(db, e, now)

    def _event_manifest(self, records):
        keys = ('opportunity_id', 'symbol', 'industry', 'week', 'known_at', 'source_class', 'strategy_version', 'features')
        return {r['opportunity_id']: _digest({k: r.get(k) for k in keys}) for r in records}

    def validate(self, experiment_id, cohort, now, stage='validation'):
        if stage not in ('validation', 'shadow', 'monitor'):
            raise ValueError('unsupported_evaluation_stage')
        records = _records(cohort)
        with self._db() as db:
            e = self._experiments(db)[experiment_id]
            if stage == 'monitor':
                return self._monitor(db, e, records, now)
            expected = 'frozen' if stage == 'validation' else 'shadow'
            if e['status'] != expected:
                return self._attempt(db, e, stage + '_blocked', ['stage_not_available'], {}, now)
            weeks = e[stage + '_weeks']
            registered_at = e['frozen_at'] if stage == 'validation' else e['shadow_registered_at']
            errors = _quality(records, now)
            if _dt(now) < _dt(registered_at):
                errors.append('evaluation_precedes_registration')
            # Reserve/consume at batch level before exposing any validation values.
            if stage == 'validation':
                self._append(db, 'rr_batches', e['batch_id'], 'validation_seen', {'experiment_id': e['id']}, now)
            try:
                manifest = self._event_manifest(records)
                for r in records:
                    if r['week'] not in weeks or _dt(r['known_at']) <= _dt(registered_at):
                        errors.append('event_outside_preregistered_unseen_interval')
                    if r['opportunity_id'] in e['study_ids']:
                        errors.append('study_event_reused')
                sightings = self._read(db, 'rr_batches', e['batch_id'], stage + '_manifest')
                for sighting in sightings:
                    for oid, digest in sighting['payload'].items():
                        if manifest.get(oid) != digest:
                            errors.append('baseline_population_changed_or_omitted')
                self._append(db, 'rr_batches', e['batch_id'], stage + '_manifest', manifest, now)
                kept = [r for r in records if _kept(r, e['policy']['config'])]
            except (ValueError, KeyError, TypeError):
                kept = []
                errors.append('frozen_feature_or_event_manifest_missing')
            errors += _population(records, kept, weeks)
            # Polling an empty/partial or immature future cohort is not a formal
            # evaluation. Freeze its immutable population only after the whole
            # reserved interval and all labels/population gates are complete.
            interval_end = date.fromisoformat(weeks[-1]) + timedelta(days=7)
            if not errors and _dt(now).date() >= interval_end:
                mature_hash = _cohort_hash(records)
                evaluated = self._read(db, 'rr_batches', e['batch_id'], stage + '_evaluated_cohort')
                if evaluated and any(r['payload']['hash'] != mature_hash for r in evaluated):
                    errors.append('batch_evaluated_cohort_changed')
                elif not evaluated:
                    self._append(db, 'rr_batches', e['batch_id'], stage + '_evaluated_cohort', {'hash': mature_hash}, now)
            report = check_metrics(records, kept)
            errors += report['blocks']
            # Missing future weeks/labels are waiting, not manufactured failures.
            end = date.fromisoformat(weeks[-1]) + timedelta(days=7)
            incomplete_future = (_dt(now).date() < end or 'outcome_not_yet_known' in errors
                                 or any(_window(r).get('status') == 'not_due' for r in records))
            if errors and incomplete_future:
                return self._attempt(db, e, stage + '_waiting', errors, report, now)
            if errors:
                e['status'] = stage + '_rejected'
                e[stage + '_report'] = report
                self._save(db, e, now)
                return self._attempt(db, e, stage + '_rejected', errors, report, now)
            e[stage + '_report'] = report
            e[stage + '_passed_at'] = _dt(now).isoformat()
            e[stage + '_cohort_hash'] = _cohort_hash(records)
            if stage == 'validation':
                chosen = self._read(db, 'rr_batches', e['batch_id'], 'selection')
                if chosen:
                    e['status'] = 'validation_not_selected'
                else:
                    start = _next_week(now)
                    shadow_weeks = _weeks(start)
                    try:
                        self._reserve(db, e['batch_id'], 'shadow', shadow_weeks, now)
                    except ValueError as exc:
                        e['status'] = 'validation_rejected'
                        self._save(db, e, now)
                        return self._attempt(db, e, 'shadow_interval_rejected', [str(exc)], report, now)
                    self._append(db, 'rr_batches', e['batch_id'], 'selection', {'experiment_id': e['id']}, now)
                    e.update(status='shadow', shadow_start=start, shadow_weeks=shadow_weeks,
                             shadow_registered_at=_dt(now).isoformat())
            else:
                e['status'] = 'shadow_passed'
            self._audit(db, e['id'], stage + '_passed', report, now)
            return self._save(db, e, now)

    def _compatibility_errors(self, report, e, now):
        errors = []
        try:
            if report['protocol'] != 'repair-compatibility-v1' or report['experiment_id'] != e['id'] or report['policy_hash'] != e['policy']['hash']:
                errors.append('compatibility_binding_mismatch')
            if not _dt(e['shadow_passed_at']) <= _dt(report['completed_at']) <= _dt(now):
                errors.append('compatibility_time_invalid')
            suites = {r['id']: r for r in report['suites']}
            for name in COMPATIBILITY_SUITES:
                suite = suites.get(name, {})
                if type(suite.get('tests')) is not int or suite['tests'] < 1 or any(type(suite.get(k)) is not int or suite[k] != 0 for k in ('failures', 'errors', 'skipped')):
                    errors.append('compatibility_suite_missing_or_failed:' + name)
            hashes = report['source_hashes']
            if str(Path(__file__).resolve()) not in hashes:
                errors.append('running_evolution_module_not_attested')
            if not set(COMPATIBILITY_SOURCES).issubset({Path(p).name for p in hashes}):
                errors.append('protected_executor_sources_not_attested')
            for name in COMPATIBILITY_SOURCES:
                loaded = sys.modules.get('aquant.' + name[:-3])
                if loaded is not None and getattr(loaded, '__file__', None) and str(Path(loaded.__file__).resolve()) not in hashes:
                    errors.append('running_protected_module_not_attested:' + name)
            for path, expected_hash in hashes.items():
                source = Path(path)
                if not source.is_absolute() or sha256(source.read_bytes()).hexdigest() != expected_hash:
                    errors.append('compatibility_source_changed')
            _validate_policy(e['policy'])
            # Direct executable compatibility of the only policy operation.
            native = {'status': 'entry', 'metrics': {e['policy']['config']['feature']: e['policy']['config']['value']},
                      'contract': {'invalidation_price': 10}, 'reasons': []}
            if filter_entry(native, None) is not native or filter_entry(native, e['policy'])['contract'] != native['contract']:
                errors.append('native_contract_compatibility_failed')
            sell = {'action': 'SELL'}
            if filter_entry(sell, e['policy']) is not sell:
                errors.append('exit_compatibility_failed')
        except (KeyError, TypeError, ValueError, OSError):
            errors.append('compatibility_evidence_invalid')
        return sorted(set(errors))

    def record_compatibility(self, experiment_id, report_path, now):
        with self._db() as db:
            e = self._experiments(db)[experiment_id]
            try:
                raw = Path(report_path).read_bytes()
                report = json.loads(raw)
                errors = self._compatibility_errors(report, e, now)
            except (OSError, ValueError, TypeError):
                errors, report = ['compatibility_artifact_invalid'], {}
            if errors:
                return self._attempt(db, e, 'compatibility_rejected', errors, report, now)
            self._append(db, 'rr_batches', e['id'], 'compatibility',
                         {'artifact_sha256': sha256(raw).hexdigest(), 'report': report}, now)
            self._audit(db, e['id'], 'compatibility_recorded', {'artifact_sha256': sha256(raw).hexdigest()}, now)
            return dict(e, compatibility='verified', blocks=[])

    def _current_policy_state(self, db):
        rows = self._read(db, 'rr_policy')
        return rows[-1]['payload'] if rows else {'policy': _policy(), 'experiment_id': None, 'status': 'native'}

    def activate(self, experiment_id, now):
        with self._db() as db:
            e = self._experiments(db)[experiment_id]
            if e.get('activated_at'):
                return e
            if e['status'] != 'shadow_passed':
                return self._attempt(db, e, 'activation_blocked', ['shadow_not_passed'], {}, now)
            attestations = self._read(db, 'rr_batches', experiment_id, 'compatibility')
            errors = self._compatibility_errors(attestations[-1]['payload']['report'], e, now) if attestations else ['compatibility_missing']
            if errors:
                return self._attempt(db, e, 'activation_blocked', errors, {}, now)
            previous = self._current_policy_state(db)
            if previous.get('policy',{}).get('enabled'):
                old_condition=previous['policy']['config'];new_condition=e['policy']['config']
                same=old_condition['feature']==new_condition['feature'] and old_condition['op']==new_condition['op']
                tighter=same and (new_condition['value']>=old_condition['value'] if old_condition['op']=='gte' else new_condition['value']<=old_condition['value'])
                if not tighter:return self._attempt(db,e,'activation_blocked',['active_condition_cannot_be_removed_or_loosened'],{},now)
            bindings = self._read(db, 'rr_batches', kind='binding')
            activation_clock=_dt(now)
            boundary=activation_clock.date() if activation_clock.time()>=time(15) else activation_clock.date()-timedelta(days=1)
            cutoff = max([str(boundary)] + [r['subject'] for r in bindings])
            e.update(status='active', activated_at=_dt(now).isoformat(), effective_after_signal_date=cutoff,
                     previous_policy=previous['policy'], previous_experiment_id=previous.get('experiment_id'))
            self._append(db, 'rr_policy', e['id'], 'activation',
                         {'policy': e['policy'], 'experiment_id': e['id'], 'status': 'active',
                          'effective_after_signal_date': cutoff, 'previous_policy': previous['policy'],
                          'previous_experiment_id': previous.get('experiment_id')}, now)
            self._audit(db, e['id'], 'activated', {'scope': 'future_new_repair_entries_only',
                        'effective_after_signal_date': cutoff, 'old_policy': previous['policy'], 'new_policy': e['policy'],
                        'rollback': 'immediate integrity/compatibility failure; rolling four mature week deterioration'}, now)
            return self._save(db, e, now)

    def _rollback(self, db, reason, now):
        try:
            current = self._current_policy_state(db)
            e = self._experiments(db).get(current.get('experiment_id'))
            restore = current.get('previous_policy', _policy())
            _validate_policy(restore)
        except (ValueError, TypeError, KeyError):
            current, e, restore = {}, None, _policy()
        if e and e.get('status') == 'active':
            e.update(status='rolled_back', rolled_back_at=_dt(now).isoformat(), rollback_reason=str(reason))
            self._save(db, e, now)
        value = {'policy': restore, 'experiment_id': current.get('previous_experiment_id'), 'status': 'rolled_back',
                 'revoked_hash': current.get('policy', {}).get('hash'), 'reason': str(reason), 'rolled_back_at': _dt(now).isoformat()}
        self._append(db, 'rr_policy', 'rollback', 'rollback', value, now)
        self._audit(db, current.get('experiment_id') or 'policy', 'rolled_back', value, now)
        return e or value

    def rollback(self, reason, now):
        with self._db() as db:
            return self._rollback(db, reason, now)

    def bind_batch(self, signal_date, now):
        day = date.fromisoformat(str(signal_date))
        if datetime.combine(day, time(15), CN) > _dt(now):
            raise ValueError('signal_day_not_completed')
        with self._db() as db:
            try:
                current = self._current_policy_state(db)
                _validate_policy(current['policy'])
                if current['policy']['enabled']:
                    e = self._experiments(db)[current['experiment_id']]
                    attestations = self._read(db, 'rr_batches', e['id'], 'compatibility')
                    if not attestations or self._compatibility_errors(attestations[-1]['payload']['report'], e, now):
                        raise ValueError('active_compatibility_or_data_corruption')
                old = self._read(db, 'rr_batches', str(day), 'binding')
                revoked = {r['payload'].get('revoked_hash') for r in self._read(db, 'rr_policy', kind='rollback')}
                if old and old[-1]['payload']['hash'] not in revoked:
                    return _validate_policy(old[-1]['payload'])
                policy = current['policy']
                if current.get('status') == 'active' and str(day) <= current['effective_after_signal_date']:
                    policy = current['previous_policy']
                _validate_policy(policy)
                if not old:
                    self._append(db, 'rr_batches', str(day), 'binding', policy, now)
                else:
                    self._audit(db, str(day), 'unsafe_batch_entry_policy_overridden', {'replacement_hash': policy['hash']}, now)
                return policy
            except (ValueError, TypeError, KeyError, OSError) as exc:
                self._rollback(db, str(exc), now)
                # Native recovery is confined to new-entry gateway. Existing
                # position exits have already executed and never read this store.
                return dict(_policy(), integrity_error=str(exc))

    def _monitor(self, db, e, records, now):
        if e['status'] != 'active' or self._current_policy_state(db).get('experiment_id') != e['id']:
            return self._attempt(db, e, 'monitor_blocked', ['experiment_not_current_active'], {}, now)
        finished = [r for r in records if _window(r).get('status') != 'not_due']
        errors = _quality(finished, now)
        if any(r.get('source_class') != 'live_recommendation' for r in records):
            errors.append('unreliable_source')
        corruption = [x for x in errors if x not in ('outcome_not_yet_known', 'd20_not_complete')]
        if corruption:
            self._audit(db, e['id'], 'monitor_data_corruption', {'blocks': corruption}, now)
            return self._rollback(db, 'monitor_data_integrity:' + ','.join(corruption), now)
        mature = []
        for week in sorted({r.get('week') for r in records}):
            group = [r for r in records if r.get('week') == week]
            if group and not _quality(group, now) and all(_dt(r['known_at']) > _dt(e['activated_at']) for r in group):
                mature.append(week)
        if len(mature) < 4:
            return self._attempt(db, e, 'monitor_observing', ['monitor_requires_4_mature_weeks'], {'mature_weeks': mature}, now)
        weeks = mature[-4:]
        baseline = [r for r in records if r['week'] in weeks]
        try:
            filtered = [r for r in baseline if _kept(r, e['policy']['config'])]
        except (ValueError, KeyError, TypeError):
            return self._rollback(db, 'monitor_frozen_feature_corruption', now)
        gaps = _population(baseline, filtered, weeks, coverage=False)
        # Rollback sample rule is count-based; no promotion coverage gate here.
        gaps = [g for g in gaps if 'historical_industries' not in g]
        if gaps:
            return self._attempt(db, e, 'monitor_observing', gaps, {'weeks': weeks}, now)
        b, f = _summary(baseline), _summary(filtered)
        report = {'weeks': weeks, 'baseline': b, 'filtered': f, 'quantile_method': 'linear-v1',
                  'median_excess_improvement': f['median_excess'] - b['median_excess'],
                  'baseline_hash': _cohort_hash(baseline)}
        regressions = []
        if report['median_excess_improvement'] <= 0:
            regressions.append('nonpositive_excess_improvement')
        for key in ('drawdown_median', 'drawdown_p90', 'invalidation_rate'):
            if f[key] > b[key] + 1e-12:
                regressions.append(key + '_worse')
        self._audit(db, e['id'], 'rolling_four_week_monitor', dict(report, regressions=regressions), now)
        if regressions:
            return self._rollback(db, 'rolling_four_mature_weeks:' + ','.join(regressions), now)
        return dict(e, blocks=[], monitor_report=report)

    def state(self):
        with self._db() as db:
            try:
                current = self._current_policy_state(db)
                _validate_policy(current['policy'])
                return {'protocol': PROTOCOL, 'policy': current['policy'], 'status': current['status'],
                        'experiments': list(self._experiments(db).values()),
                        'reports': self._read(db, 'rr_evolution_log'),
                        'reservations': [r['payload'] for r in self._read(db, 'rr_batches', kind='reservation')]}
            except (ValueError, KeyError, TypeError):
                return {'protocol': PROTOCOL, 'policy': _policy(), 'status': 'integrity_error',
                        'experiments': [], 'reports': [], 'blocks': ['evolution_history_integrity_failure']}
