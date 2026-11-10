"""One entry-only gateway shared by discovery, workbench and execution.

No exit calls this module. Default disabled policy preserves the native object.
"""
import json
import math
import os
from pathlib import Path
from aquant.cn_repair_review_store import default_path, now


def load_policy(signal_date, known_at):
    from aquant.cn_repair_evolution import EvolutionStore
    return EvolutionStore(default_path()).bind_batch(signal_date,known_at)


def apply_entry_policy(raw, signal_date, known_at, context=None):
    if raw.get('manager_id','trend_repair')!='trend_repair' or str(raw.get('action','')).upper() in ('SELL','EXIT'):
        return raw
    if raw.get('status',raw.get('action'))!='entry':
        return raw
    if (context or {}).get('run_mode')=='historical_replay':
        return raw
    try:
        policy=load_policy(signal_date,known_at)
        if policy.get('integrity_error'):
            raise ValueError('entry_policy_integrity_error')
        if not policy.get('enabled'):
            return raw
        from aquant.cn_repair_evolution import filter_entry
        result=filter_entry(raw,policy)
        result=dict(result,baseline_qualified=True,baseline_version=raw.get('strategy_version'),baseline_contract=raw.get('contract'))
        result['strategy_version']=policy['version']
        if result.get('contract'):
            result['contract']=dict(result['contract'],strategy_version=policy['version'],baseline_version=raw.get('strategy_version'),entry_policy_hash=policy['hash'])
        return result
    except Exception as exc:
        try:
            from aquant.cn_repair_review_store import ReviewStore
            ReviewStore().health('entry_policy_unavailable',dict(error=type(exc).__name__,signal_date=signal_date))
        except Exception:
            pass
        result=dict(raw,status='watch',baseline_qualified=True,baseline_version=raw.get('strategy_version'),entry_policy=dict(allowed=False,error=type(exc).__name__))
        if 'action' in result:result['action']='watch'
        result['reasons']=list(raw.get('reasons') or [])+['周复盘规则暂不可核验，暂停本次新增入选；已有持仓继续按原合同退出']
        return result


def signal_factor(symbol,signal_date,reference,path=None):
    """Contract coordinates must match raw close at its ORIGINAL denominator."""
    import sqlite3
    from contextlib import closing
    dbpath=Path(path or Path(os.getenv('AQUANT_DB_PATH','data/aquant.db')).parent/'cn-repair-discovery.sqlite3')
    if not dbpath.exists() or reference is None:return None
    try:
        with closing(sqlite3.connect('file:'+str(dbpath.resolve())+'?mode=ro',uri=True,timeout=2)) as db:
            row=db.execute('SELECT d.close,f.factor FROM daily d JOIN factors f ON f.symbol=d.symbol AND f.day=d.day WHERE d.symbol=? AND d.day=?',(symbol,signal_date)).fetchone()
        if row and all(math.isfinite(float(v)) and float(v)>0 for v in row) and abs(float(row[0])/float(reference)-1)<.005:
            return float(row[1])
    except (sqlite3.Error,ValueError,TypeError):pass
    return None


def signal_opportunity(frame,symbol,known_at):
    from aquant.cn_repair_events import anchor_from_frame,opportunity_key
    anchor=anchor_from_frame(frame,known_at)
    import sqlite3
    from contextlib import closing
    path=Path(os.getenv('AQUANT_DB_PATH','data/aquant.db')).parent/'cn-repair-discovery.sqlite3'
    if path.exists():
        try:
            with closing(sqlite3.connect('file:'+str(path.resolve())+'?mode=ro',uri=True,timeout=2)) as db:
                row=db.execute("SELECT e.anchor FROM rr_source_episodes e WHERE e.symbol=? AND e.ended=0 AND e.base_version NOT LIKE '%:nonlive:%' AND EXISTS(SELECT 1 FROM rr_source_events f WHERE json_extract(f.payload,'$.opportunity_id')=e.opportunity_id AND json_extract(f.payload,'$.known_at')<=?) ORDER BY e.rowid DESC LIMIT 1",(symbol,known_at)).fetchone()
            if row:anchor=json.loads(row[0])
        except (sqlite3.Error,ValueError,TypeError):pass
    return opportunity_key(symbol,'underlying-repair-structure',anchor) if anchor else None


def duplicate_opportunity(db,account,candidate):
    if candidate.get('manager')!='trend_repair' or candidate.get('side','BUY')!='BUY':return False
    key=(candidate.get('contract') or {}).get('opportunity_id')
    for row in db.execute("SELECT version,contract,status FROM fm_orders WHERE account_id=? AND manager='trend_repair' AND side='BUY' AND symbol=? AND status IN ('reserved','filled')",(account,candidate['symbol'])):
        version,raw,status=row[0],row[1],row[2]
        if version==candidate['version']:continue
        old=json.loads(raw)
        if status=='reserved' or (key and old.get('opportunity_id')==key):return True
    # Old contracts predate the opportunity field: while their owned lot is
    # open, a version switch cannot synthesize a fresh purchase authorization.
    for row in db.execute("SELECT contract FROM fm_lots WHERE account_id=? AND manager='trend_repair' AND symbol=? AND remaining>0",(account,candidate['symbol'])):
        old=json.loads(row[0])
        if old.get('strategy_version')!=candidate['version']:return True
    return False
