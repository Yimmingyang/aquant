"""Transactional recommendation capture. Failure never changes a scan decision."""
import json
import sqlite3
from aquant.cn_repair_review_store import canonical, digest, dt, now, week_for


def initialize(db):
    db.executescript('''
CREATE TABLE IF NOT EXISTS rr_source_events(id TEXT PRIMARY KEY,payload TEXT NOT NULL,fingerprint TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rr_source_outbox(event_id TEXT PRIMARY KEY,delivered_at TEXT);
CREATE TABLE IF NOT EXISTS rr_source_episodes(symbol TEXT NOT NULL,base_version TEXT NOT NULL,opportunity_id TEXT NOT NULL,anchor TEXT NOT NULL,contract TEXT NOT NULL,ended INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(symbol,base_version));
CREATE TABLE IF NOT EXISTS rr_source_gaps(id INTEGER PRIMARY KEY,day TEXT,symbol TEXT,created_at TEXT,reason TEXT);
CREATE TRIGGER IF NOT EXISTS rr_source_immutable_update BEFORE UPDATE ON rr_source_events BEGIN SELECT RAISE(ABORT,'immutable source event'); END;
CREATE TRIGGER IF NOT EXISTS rr_source_immutable_delete BEFORE DELETE ON rr_source_events BEGIN SELECT RAISE(ABORT,'immutable source event'); END;
''')


def anchor_from_frame(frame, known_at):
    """Use dates of the exact native peak/trough calculation, never array IDs."""
    from aquant.cn_repair_strategy import _bars
    bars = _bars(frame, dt(known_at))[-70:]
    if len(bars) < 70:
        return None
    peak = max(range(20, 67), key=lambda i: bars[i]['high'])
    trough = min(range(peak + 1, 69), key=lambda i: bars[i]['low'])
    return dict(peak_date=str(bars[peak]['date']), trough_date=str(bars[trough]['date']))


def opportunity_key(symbol, base_version, anchor):
    return 'repair-op:' + digest([symbol, base_version, anchor])


def freeze_result(db, day, symbol, payload, actual_now=None, source='independent_scan', failpoint=None):
    """Caller has written its scan row in this SAME transaction.

    Savepoint isolates only added capture work. Source database failures itself
    are not masked: a caller unable to commit its scan still receives that error.
    """
    stamp = actual_now or now()
    db.execute('SAVEPOINT rr_freeze')
    try:
        if failpoint == 'serialization':
            raise ValueError('fixture serialization failure')
        version = payload.get('baseline_version') or payload.get('strategy_version') or 'unrecorded'
        time_error=False
        try:
            if str(day)>dt(stamp).date().isoformat():time_error=True
            for field in ('checked_at','evidence_checked_at'):
                if payload.get(field) and dt(payload[field])>dt(stamp):time_error=True
            for e in list(payload.get('evidence') or [])+list(payload.get('operating_evidence') or []):
                available=e.get('available_at') or e.get('verified_at')
                if not available or dt(available)>dt(stamp):time_error=True
            for value in (payload.get('anchor') or payload.get('structural_anchor') or {}).values():
                if str(value)>str(day):time_error=True
        except (ValueError,TypeError):time_error=True
        episode_version=version if payload.get('run_mode')=='live' and not time_error else version+':nonlive:'+source+':'+str(day)
        anchor = payload.get('anchor') or payload.get('structural_anchor')
        raw_qualified = bool(payload.get('baseline_qualified', payload.get('qualified'))) or payload.get('action', payload.get('status')) == 'entry'
        matched = raw_qualified or bool(payload.get('technical_match') or payload.get('shape_matched'))
        previous = db.execute('SELECT opportunity_id,anchor,contract,ended FROM rr_source_episodes WHERE symbol=? AND base_version=?', (symbol, episode_version)).fetchone()
        ended = bool(previous and previous[3])
        if previous and not ended:
            contract = json.loads(previous[2]); close = (payload.get('quote') or {}).get('latestClose')
            reasons = canonical(payload.get('reasons', []))
            firstrow=db.execute("SELECT payload FROM rr_source_events WHERE json_extract(payload,'$.opportunity_id')=? ORDER BY rowid LIMIT 1",(previous[0],)).fetchone()
            firstfactor=json.loads(firstrow[0]).get('anchor_factor') if firstrow else None
            comparable=not(firstfactor is not None and payload.get('anchor_factor') is not None and float(firstfactor)!=float(payload['anchor_factor']) and contract.get('corporate_action_policy') not in ('raw_unchanged','raw_price'))
            negative=any(e.get('kind')=='operating' and e.get('positive') is False and e.get('available_at') and dt(e['available_at'])<=dt(stamp) for e in payload.get('operating_evidence',payload.get('evidence',[]))) or payload.get('adverse_operating_evidence') is True

            observed={str(b.get('date') or b.get('trade_date'))[:10] for b in payload.get('bars',[]) if b.get('complete',True) is True}
            observed.add(str(day))
            elapsed=sum(contract.get('entry_date','9999')<d<=str(day) for d in observed)
            expired=bool(contract.get('max_holding_sessions') and elapsed>=contract['max_holding_sessions'])
            if (comparable and close is not None and contract.get('invalidation_price') and float(close) < float(contract['invalidation_price'])) or negative or 'adverse_operating_evidence' in reasons or expired:
                ended = True
                db.execute('UPDATE rr_source_episodes SET ended=1 WHERE symbol=? AND base_version=?', (symbol, episode_version))
        if previous and ended:
            oldrow=db.execute("SELECT payload FROM rr_source_events WHERE json_extract(payload,'$.opportunity_id')=? ORDER BY rowid DESC LIMIT 1",(previous[0],)).fetchone()
            if oldrow:
                oldevent=json.loads(oldrow[0]);oldid='repair-invalidated:'+digest([previous[0],day])
                if not db.execute('SELECT 1 FROM rr_source_events WHERE id=?',(oldid,)).fetchone():
                    oldevent.update(id=oldid,known_at=stamp,signal_date=str(day),week=week_for(stamp),kind='invalidated',reason='原结构触发失效或原合同到期；保留原机会及合同',contract=json.loads(previous[2]))
                    posterior=[]
                    for fact in payload.get('operating_evidence',payload.get('evidence',[])):
                        if fact.get('kind')=='operating' and fact.get('positive') is False and fact.get('available_at') and dt(fact['available_at'])<=dt(stamp):
                            posterior.append(dict(fact,source_available_at=fact['available_at'],available_at=stamp,first_seen_at=stamp))
                    oldevent['evidence_refs']=list(oldevent.get('evidence_refs') or [])+posterior
                    oldevent['evidence_fingerprint']=digest(oldevent['evidence_refs'])
                    db.execute('INSERT INTO rr_source_events VALUES(?,?,?)',(oldid,canonical(oldevent),digest(oldevent)))
                    db.execute('INSERT INTO rr_source_outbox VALUES(?,NULL)',(oldid,))
        if not matched and not ended:
            db.execute('RELEASE rr_freeze')
            return None
        if previous and not ended and raw_qualified and not json.loads(previous[2]):
            first_contract = payload.get('contract') or payload.get('trigger') or {}
            if first_contract:
                db.execute('UPDATE rr_source_episodes SET contract=? WHERE symbol=? AND base_version=?', (canonical(first_contract),symbol,episode_version))
        if previous and (not ended or not anchor or canonical(anchor) == previous[1]):
            opportunity = previous[0]; anchor = json.loads(previous[1])
        elif anchor:
            opportunity = opportunity_key(symbol, episode_version, anchor)
            contract = payload.get('contract') or payload.get('trigger') or {}
            db.execute('INSERT OR REPLACE INTO rr_source_episodes VALUES(?,?,?,?,?,?)', (symbol, episode_version, opportunity, canonical(anchor), canonical(contract), 0))
            ended = False
        else:
            opportunity = 'unproven-op:' + digest([source, day, symbol, version])
        evidence = payload.get('evidence') or []
        source_class = 'historical_replay' if payload.get('run_mode') == 'historical_replay' else 'live_recommendation'
        gaps = []
        if time_error:source_class='invalid_time';gaps.append('时间或所需证据可用性异常，不影响原实时机会')
        if payload.get('run_mode') not in ('live', 'historical_replay'):
            source_class = 'legacy_research' if source == 'research' else 'legacy_scan_snapshot'
            gaps.append('没有实时产生模式证明，不纳入严格前瞻统计')
        if not anchor:
            gaps.append('缺少可核对结构锚点')
            if source_class == 'live_recommendation':
                source_class = 'capture_gap'
        if dt(stamp).date().isoformat() < str(day):
            source_class = 'invalid_time'; gaps.append('行情日期晚于实际记录时间')
        for field in ('checked_at','evidence_checked_at'):
            if payload.get(field) and dt(payload[field])>dt(stamp):
                source_class='invalid_time';gaps.append('原核验时间晚于实际冻结时点')
        for e in evidence:
            available = e.get('available_at') or e.get('verified_at')
            if not available or dt(available) > dt(stamp):
                source_class = 'invalid_time'; gaps.append('所需证据可用时间缺失或晚于推荐，不能倒填')
        if source_class=='live_recommendation' and raw_qualified:
            contract=payload.get('contract') or payload.get('trigger') or {}
            if not all(isinstance(contract.get(k),(int,float)) and float(contract[k])>0 for k in ('entry_reference','invalidation_price','target_price')) or not any(e.get('kind')=='operating' and e.get('positive') is True and e.get('source') and e.get('detail') for e in evidence):
                source_class='capture_gap';gaps.append('缺少完整原合同或已核验正向经营事实，不能计为可靠合格')
        if db.execute('SELECT 1 FROM rr_source_gaps WHERE day=? AND symbol=?', (day, symbol)).fetchone():
            gaps.append('此前事件冻结失败；本条使用实际恢复获知时间')
            if source_class == 'live_recommendation':
                source_class = 'capture_gap'
        kind = 'invalidated' if ended else 'qualified' if raw_qualified else 'technical_watch'
        material = digest([payload.get('evidence'), payload.get('contract') or payload.get('trigger'), payload.get('production_eligible'), payload.get('entry_policy')])
        ident = 'repair-event:' + digest([source, opportunity, str(day), kind, material])
        old = db.execute('SELECT payload FROM rr_source_events WHERE id=?', (ident,)).fetchone()
        if old:
            db.execute('RELEASE rr_freeze')
            return json.loads(old[0])
        event = dict(id=ident, opportunity_id=opportunity, symbol=symbol, name=payload.get('name') or symbol, industry=payload.get('industry'), known_at=stamp,
                     signal_date=str(day), source=source, source_class=source_class, kind=kind, anchor=anchor, strategy_version=payload.get('strategy_version') or version,
                     baseline_version=version, features=payload.get('features') or payload.get('metrics') or {}, contract=payload.get('contract') or payload.get('trigger') or {},
                     evidence_refs=evidence, reason=payload.get('reason') or '；'.join(payload.get('reasons') or []), raw_status=payload.get('status') or payload.get('action'),
                     production_allowed=bool(payload.get('production_eligible')), original_record_id=payload.get('id'), source_run_id=payload.get('run_id'),
                     actual_created_at=stamp, last_review_at=payload.get('evidence_checked_at') or payload.get('checked_at'), run_mode=payload.get('run_mode'), gaps=gaps,
                     baseline_qualified=raw_qualified, filtered_qualified=bool(payload.get('qualified', raw_qualified)), entry_policy=payload.get('entry_policy'),
                     feature_fingerprint=digest(payload.get('features') or payload.get('metrics') or {}), evidence_fingerprint=digest(evidence),
                     bars_fingerprint=digest(payload.get('bars') or []), anchor_factor=payload.get('anchor_factor'))
        event['underlying_opportunity_id']=opportunity_key(symbol,'underlying-repair-structure',anchor) if anchor else None
        event['week'] = week_for(stamp if source_class == 'live_recommendation' else day)
        if failpoint == 'event':
            raise RuntimeError('fixture event failure')
        db.execute('INSERT INTO rr_source_events VALUES(?,?,?)', (ident, canonical(event), digest(event)))
        if failpoint == 'outbox':
            raise RuntimeError('fixture outbox failure')
        db.execute('INSERT INTO rr_source_outbox VALUES(?,NULL)', (ident,))
        db.execute('RELEASE rr_freeze')
        return event
    except Exception as exc:
        db.execute('ROLLBACK TO rr_freeze'); db.execute('RELEASE rr_freeze')
        logged=True
        try:db.execute('INSERT INTO rr_source_gaps(day,symbol,created_at,reason) VALUES(?,?,?,?)', (day, symbol, stamp, type(exc).__name__))
        except sqlite3.Error:
            logged=False
            import logging
            logging.getLogger(__name__).error('repair_event_capture_gap_and_health_write_failed symbol=%s day=%s error=%s',symbol,day,type(exc).__name__)
        return dict(status='capture_gap', error=type(exc).__name__,health_persisted=logged)


def flush_outbox(db, sink, limit=500, failpoint=None):
    rows = db.execute('SELECT e.id,e.payload,e.fingerprint FROM rr_source_events e JOIN rr_source_outbox o ON o.event_id=e.id WHERE o.delivered_at IS NULL ORDER BY e.id LIMIT ?', (limit,)).fetchall()
    delivered = 0
    for ident, raw, fingerprint in rows:
        event = json.loads(raw)
        if digest(event) != fingerprint:
            raise ValueError('source_event_fingerprint_mismatch')
        sink.append_event(event)
        if failpoint == 'after_sink_commit':
            raise RuntimeError('fixture crashed before source ACK')
        with db:
            db.execute('UPDATE rr_source_outbox SET delivered_at=? WHERE event_id=? AND delivered_at IS NULL', (now(), ident))
        delivered += 1
    return delivered
