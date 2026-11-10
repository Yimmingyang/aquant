"""Append-only research records and a recoverable, single-worker report queue.

This database has no accounts, orders, or trading permissions.
"""
import base64
import hashlib
import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

CN = timezone(timedelta(hours=8))
PROTOCOL = 'repair-observation-d1-open-v1'


def now():
    return datetime.now(CN).isoformat()


def dt(value):
    v = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return v.replace(tzinfo=CN) if v.tzinfo is None else v.astimezone(CN)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False, default=str)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def week_for(value):
    day = dt(str(value) + 'T00:00:00+08:00' if len(str(value)) == 10 else value).date()
    return (day - timedelta(days=day.weekday())).isoformat()


def checked_week(value):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(value)) or week_for(value) != value:
        raise ValueError('周必须是有效的周一日期')
    if value > now()[:10]:
        raise ValueError('不能查询未来周')
    return value


def default_path():
    return Path(os.getenv('AQUANT_REPAIR_REVIEW_DB') or Path(os.getenv('AQUANT_DB_PATH', 'data/aquant.db')).parent / 'cn-repair-review.sqlite3')


class ReviewStore:
    def __init__(self, path=None):
        self.path = Path(path or default_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS rr_events(id TEXT PRIMARY KEY,opportunity_id TEXT NOT NULL,symbol TEXT NOT NULL,known_at TEXT NOT NULL,week TEXT NOT NULL,source_class TEXT NOT NULL,kind TEXT NOT NULL,signal_date TEXT,payload TEXT NOT NULL,fingerprint TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rr_events_week ON rr_events(week,known_at,id);
CREATE INDEX IF NOT EXISTS rr_events_opportunity ON rr_events(opportunity_id,known_at);
CREATE TABLE IF NOT EXISTS rr_inputs(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rr_observations(id TEXT PRIMARY KEY,event_id TEXT NOT NULL,cutoff TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rr_reports(id TEXT PRIMARY KEY,week TEXT NOT NULL,cutoff TEXT NOT NULL,input_hash TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rr_reports_week ON rr_reports(week,cutoff,created_at);
CREATE TABLE IF NOT EXISTS rr_jobs(id TEXT PRIMARY KEY,identity TEXT UNIQUE NOT NULL,week TEXT NOT NULL,status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,lease_until TEXT,owner TEXT,payload TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rr_health(id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,code TEXT NOT NULL,payload TEXT NOT NULL);
''')
            for table in ('rr_events', 'rr_observations', 'rr_reports', 'rr_inputs'):
                for action in ('UPDATE', 'DELETE'):
                    db.execute('CREATE TRIGGER IF NOT EXISTS immutable_' + table + '_' + action + ' BEFORE ' + action + ' ON ' + table + " BEGIN SELECT RAISE(ABORT,'immutable research record'); END")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=8)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def health(self, code, payload):
        with self.connect() as db:
            db.execute('INSERT INTO rr_health(created_at,code,payload) VALUES(?,?,?)', (now(), code, canonical(payload)))

    def append_event(self, event):
        value = dict(event)
        value.setdefault('week', week_for(value['known_at'] if value['source_class'] == 'live_recommendation' else value['signal_date']))
        encoded = canonical(value)
        with self.connect() as db:
            old = db.execute('SELECT payload FROM rr_events WHERE id=?', (value['id'],)).fetchone()
            if old:
                if old[0] != encoded:
                    raise ValueError('event_id_content_collision')
                return value['id']
            db.execute('INSERT INTO rr_events VALUES(?,?,?,?,?,?,?,?,?,?)', (value['id'], value['opportunity_id'], value['symbol'], value['known_at'], value['week'], value['source_class'], value['kind'], value['signal_date'], encoded, digest(value)))
        return value['id']

    def events(self, cutoff=None):
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM rr_events' + (' WHERE known_at<=?' if cutoff else '') + ' ORDER BY known_at,id', (cutoff,) if cutoff else ()).fetchall()
        return [json.loads(r[0]) for r in rows]

    def event(self, ident):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM rr_events WHERE id=?', (ident,)).fetchone()
        if not row:
            raise ValueError('推荐记录不存在')
        return json.loads(row[0])

    def save_input(self,value):
        ident='rr-input:'+digest(value)
        with self.connect() as db:db.execute('INSERT OR IGNORE INTO rr_inputs VALUES(?,?)',(ident,canonical(value)))
        return ident

    def save_observation(self, event_id, observation):
        ident = 'rr-observation:' + digest([event_id, observation])
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO rr_observations VALUES(?,?,?,?)', (ident, event_id, observation['cutoff'], canonical(observation)))
        return ident

    def save_report(self, report):
        ident = 'rr-report:' + digest([report['week'], report['cutoff'], report['input_hash'], PROTOCOL])
        value = dict(report, report_id=ident, protocol=PROTOCOL)
        with self.connect() as db:
            old = db.execute('SELECT payload FROM rr_reports WHERE id=?', (ident,)).fetchone()
            if old:
                return json.loads(old[0])
            db.execute('INSERT INTO rr_reports VALUES(?,?,?,?,?,?)', (ident, value['week'], value['cutoff'], value['input_hash'], canonical(value), now()))
        return value

    def report(self, week, report_id=None):
        checked_week(week)
        with self.connect() as db:
            if report_id:
                row = db.execute('SELECT payload FROM rr_reports WHERE id=? AND week=?', (report_id, week)).fetchone()
            else:
                row = db.execute('SELECT payload FROM rr_reports WHERE week=? ORDER BY cutoff DESC,created_at DESC LIMIT 1', (week,)).fetchone()
        return json.loads(row[0]) if row else None

    def reports(self, week=None):
        with self.connect() as db:
            rows = db.execute('SELECT id,week,cutoff,created_at FROM rr_reports' + (' WHERE week=?' if week else '') + ' ORDER BY week DESC,cutoff DESC,created_at DESC', (week,) if week else ()).fetchall()
        return [dict(r) for r in rows]

    def enqueue(self, week, cutoff, input_hash='', rule_version='baseline'):
        checked_week(week)
        identity = digest([week, cutoff, input_hash, PROTOCOL, rule_version])
        ident = 'rr-job:' + identity
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            active=db.execute("SELECT payload FROM rr_jobs WHERE week=? AND status IN ('queued','running','retry') ORDER BY updated_at DESC LIMIT 1",(week,)).fetchone()
            if active:return json.loads(active[0])
            old = db.execute('SELECT payload,status,id FROM rr_jobs WHERE identity=?', (identity,)).fetchone()
            retry_of=None
            if old:
                if old[1] not in ('failed','cancelled'):return json.loads(old[0])
                retry_of=old[2];identity=digest([identity,'retry',retry_of,now()]);ident='rr-job:'+identity
            body = dict(retry_of=retry_of,id=ident, week=week, cutoff=cutoff, status='queued', attempts=0, input_hash=input_hash, rule_version=rule_version, created_at=now())
            db.execute('INSERT INTO rr_jobs(id,identity,week,status,payload,updated_at) VALUES(?,?,?,?,?,?)', (ident, identity, week, 'queued', canonical(body), now()))
        return body

    def job(self, ident):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM rr_jobs WHERE id=?', (ident,)).fetchone()
        if not row:
            raise ValueError('报告任务不存在')
        return json.loads(row[0])

    def claim(self, owner=None):
        owner = owner or uuid.uuid4().hex
        stamp = now()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            active = db.execute("SELECT id FROM rr_jobs WHERE status IN ('running','cancelled') AND owner IS NOT NULL AND lease_until>?", (stamp,)).fetchone()
            if active:
                return None
            row = db.execute("SELECT * FROM rr_jobs WHERE status IN ('queued','retry') OR (status='running' AND lease_until<=?) ORDER BY updated_at,id LIMIT 1", (stamp,)).fetchone()
            if not row:
                return None
            body = json.loads(row['payload'])
            if row['attempts'] >= 3:
                body.update(status='failed', error='已达到首次执行加两次重试上限')
                db.execute('UPDATE rr_jobs SET status=?,payload=?,updated_at=? WHERE id=?', ('failed', canonical(body), stamp, row['id']))
                return None
            body.update(status='running', attempts=row['attempts'] + 1, owner=owner)
            db.execute('UPDATE rr_jobs SET status=?,attempts=?,lease_until=?,owner=?,payload=?,updated_at=? WHERE id=?', ('running', body['attempts'], (dt(stamp) + timedelta(minutes=2)).isoformat(), owner, canonical(body), stamp, row['id']))
            return body

    def update_job(self, ident, owner, **fields):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM rr_jobs WHERE id=?', (ident,)).fetchone()
            if not row or row['owner'] != owner:
                raise ValueError('report_job_lease_lost')
            body = json.loads(row['payload'])
            if row['status']=='running' and (not row['lease_until'] or row['lease_until']<=now()):
                raise ValueError('report_job_lease_expired')
            if row['status'] == 'cancelled':
                db.execute('UPDATE rr_jobs SET lease_until=?,owner=NULL WHERE id=?',(now(),ident))
                return body
            body.update(fields)
            db.execute('UPDATE rr_jobs SET status=?,payload=?,lease_until=?,updated_at=? WHERE id=?', (body['status'], canonical(body), (dt(now()) + timedelta(minutes=2)).isoformat(), now(), ident))
        return body

    def cancel(self, ident):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload,status FROM rr_jobs WHERE id=?', (ident,)).fetchone()
            if not row:
                raise ValueError('报告任务不存在')
            body = json.loads(row[0])
            if row[1] not in ('completed', 'partial', 'failed'):
                body['status'] = 'cancelled'
                db.execute('UPDATE rr_jobs SET status=?,payload=?,updated_at=? WHERE id=?', ('cancelled', canonical(body), now(), ident))
        return body


def encode_cursor(report_id, position):
    return base64.urlsafe_b64encode(canonical([report_id, position]).encode()).decode().rstrip('=')


def decode_cursor(cursor, report_id):
    if not cursor:
        return 0
    try:
        if len(cursor) > 400:
            raise ValueError()
        value = json.loads(base64.urlsafe_b64decode(cursor + '=' * (-len(cursor) % 4)))
        if value[0] != report_id or not isinstance(value[1], int) or value[1] < 0:
            raise ValueError()
        return value[1]
    except Exception:
        raise ValueError('分页游标无效或不属于当前报告') from None
