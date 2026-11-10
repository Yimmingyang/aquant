"""Offline, transactional schema upgrade; authoritative financial values are preserved."""
import re
import json
from .cn_manager_ownership import OwnershipError


def migrate_orders(db):
    if db.in_transaction:
        raise OwnershipError('offline migration requires fresh exclusive connection')
    enabled=db.execute('PRAGMA foreign_keys').fetchone()[0]
    db.execute('PRAGMA foreign_keys=OFF')
    try:
        db.execute('BEGIN EXCLUSIVE')
        if list(db.execute('PRAGMA foreign_key_check')):
            raise OwnershipError('preexisting foreign-key violation')
        cols=[r[1] for r in db.execute('PRAGMA table_info(paper_orders)')]
        if 'manager_id' in cols or 'decision_id' in cols:
            if not {'manager_id','decision_id'}.issubset(cols):
                raise OwnershipError('partial migration')
            indexes={r[1] for r in db.execute('PRAGMA index_list(paper_orders)')}
            if not {'fm_legacy_order_key','fm_manager_order_key'}.issubset(indexes):
                raise OwnershipError('incomplete ownership indexes')
            db.rollback()
            return False
        row=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='paper_orders'").fetchone()
        if not row:
            raise OwnershipError('missing authoritative orders table')
        sql=row[0]
        # Accept only the known production constraint. Unknown schemas fail closed.
        pattern=r'unique\s*\(\s*account_id\s*,\s*symbol\s*,\s*side\s*,\s*signal_date\s*,\s*strategy_version\s*\)'
        replacement,n=re.subn(pattern,'manager_id TEXT, decision_id TEXT',sql,flags=re.I)
        if n!=1 or 'AUTOINCREMENT' not in sql.upper():
            raise OwnershipError('unknown production order schema')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_orders_migration'").fetchone():
            raise OwnershipError('migration staging collision')
        replacement,n=re.subn(r'create\s+table\s+(?:if\s+not\s+exists\s+)?["`\[]?paper_orders["`\]]?', 'CREATE TABLE fm_orders_migration',replacement,count=1,flags=re.I)
        if n!=1:
            raise OwnershipError('unknown table declaration')
        extra=list(db.execute("SELECT name,sql FROM sqlite_master WHERE tbl_name='paper_orders' AND type IN ('index','trigger') AND sql IS NOT NULL ORDER BY name"))
        before=[tuple(r) for r in db.execute('SELECT * FROM paper_orders ORDER BY id')]
        sequence=db.execute("SELECT seq FROM sqlite_sequence WHERE name='paper_orders'").fetchone()
        db.execute(replacement)
        names=','.join('"'+c.replace('"','""')+'"' for c in cols)
        db.execute(f'INSERT INTO fm_orders_migration({names}) SELECT {names} FROM paper_orders')
        db.execute('DROP TABLE paper_orders')
        db.execute('ALTER TABLE fm_orders_migration RENAME TO paper_orders')
        for _,statement in extra:
            db.execute(statement)
        db.execute('CREATE UNIQUE INDEX fm_legacy_order_key ON paper_orders(account_id,symbol,side,signal_date,strategy_version) WHERE manager_id IS NULL')
        db.execute('CREATE UNIQUE INDEX fm_manager_order_key ON paper_orders(account_id,manager_id,strategy_version,decision_id,side,symbol) WHERE manager_id IS NOT NULL')
        db.execute("""CREATE TRIGGER fm_manager_identity_insert BEFORE INSERT ON paper_orders WHEN NEW.manager_id IS NOT NULL AND (NEW.manager_id NOT IN ('trend_momentum','breakout','volume_trend','trend_repair','legacy') OR NEW.decision_id IS NULL OR NEW.decision_id='') BEGIN SELECT RAISE(ABORT,'invalid manager identity'); END""")
        if sequence:
            db.execute("INSERT INTO sqlite_sequence(name,seq) SELECT 'paper_orders',? WHERE NOT EXISTS(SELECT 1 FROM sqlite_sequence WHERE name='paper_orders')",(sequence[0],))
            db.execute("UPDATE sqlite_sequence SET seq=max(seq,?) WHERE name='paper_orders'",(sequence[0],))
        after=[tuple(r) for r in db.execute(f'SELECT {names} FROM paper_orders ORDER BY id')]
        if after!=before or list(db.execute('PRAGMA foreign_key_check')):
            raise OwnershipError('migration conservation/FK check failed')
        for name,statement in extra:
            restored=db.execute('SELECT sql FROM sqlite_master WHERE name=?',(name,)).fetchone()
            if restored is None or restored[0]!=statement:
                raise OwnershipError('index/trigger changed')
        db.commit()
        return True
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute('PRAGMA foreign_keys='+str(enabled))


def quarantine_pending(db, account, reason='four-manager cutover: obsolete planner intent quarantined'):
    """Caller transaction; preserve old intent and record why execution was stopped."""
    if not db.in_transaction:
        raise OwnershipError('caller transaction required')
    if not reason.strip():
        raise OwnershipError('audit reason required')
    db.execute('CREATE TABLE IF NOT EXISTS fm_quarantine(order_id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL, prior_order TEXT NOT NULL, reason TEXT NOT NULL, quarantined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
    cursor=db.execute("SELECT * FROM paper_orders WHERE account_id=? AND status IN ('planned','pending') AND manager_id IS NULL",(account,))
    columns=[d[0] for d in cursor.description]
    rows=cursor.fetchall()
    for row in rows:
        order=dict(zip(columns,row))
        if db.execute('SELECT 1 FROM paper_fills WHERE order_id=?',(order['id'],)).fetchone():
            raise OwnershipError('pending order already has fill')
        db.execute('INSERT INTO fm_quarantine(order_id,account_id,prior_order,reason) VALUES(?,?,?,?)',(order['id'],account,json.dumps(order,sort_keys=True),reason))
        db.execute("UPDATE paper_orders SET status='cancelled', rejection_reason=? WHERE id=?",(reason,order['id']))
    return len(rows)
