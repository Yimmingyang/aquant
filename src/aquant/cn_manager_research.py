"""Persistent research only. All mutations are confined to research_* tables."""
import json
import sqlite3
import uuid
import math
from datetime import datetime, timezone, timedelta, time
from collections import Counter
from contextlib import contextmanager

CN = timezone(timedelta(hours=8))
MANAGERS = {'trend_momentum': 'A股趋势动量策略', 'breakout': '突破策略', 'volume_trend': '放量趋势策略', 'trend_repair': '趋势分歧修复'}

class ManagedConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:return super().__exit__(*args)
        finally:self.close()

def stamp():
    return datetime.now(CN).isoformat()

def dt(value):
    value = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return value.replace(tzinfo=CN) if value.tzinfo is None else value.astimezone(CN)

def dump(value):
    return json.dumps(value, ensure_ascii=False, default=str, allow_nan=False)

def records(frame):
    return frame.to_dict('records') if hasattr(frame, 'to_dict') else list(frame)

def complete_frame(frame, decision):
    rows = []
    for raw in records(frame):
        day = dt(raw.get('trade_date', raw.get('date'))).date()
        close = datetime.combine(day, time(15), CN)
        if close > decision or raw.get('complete', True) is not True:
            continue
        if dt(raw.get('available_at', close)) > decision:
            continue
        row = dict(raw)
        for key in ('close', 'high', 'low', 'volume'):
            if key in row and (not math.isfinite(float(row[key])) or float(row[key]) <= 0):
                raise ValueError('invalid_bar:' + key)
        row['trade_date'] = day.isoformat()
        rows.append(row)
    rows.sort(key=lambda r: r['trade_date'])
    if len({r['trade_date'] for r in rows}) != len(rows):
        raise ValueError('duplicate_daily_bar')
    if hasattr(frame, 'iloc'):
        return frame.__class__(rows, columns=frame.columns)
    return rows

class ResearchWorkbench:
    def __init__(self, db_path, list_symbols, load_frame, load_benchmark, load_evidence, native_evaluator, repair_evaluator, load_calendar=None):
        self.db_path = str(db_path)
        self.list_symbols, self.load_frame = list_symbols, load_frame
        self.load_benchmark, self.load_evidence = load_benchmark, load_evidence
        self.native_evaluator, self.repair_evaluator = native_evaluator, repair_evaluator
        self.load_calendar=load_calendar
        with self.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS research_runs(id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS research_decisions(id TEXT PRIMARY KEY, run_id TEXT NOT NULL, manager_id TEXT NOT NULL, symbol TEXT NOT NULL, as_of TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(run_id,manager_id,symbol));
            CREATE TABLE IF NOT EXISTS research_progress(run_id TEXT NOT NULL, symbol TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(run_id,symbol));
            CREATE TABLE IF NOT EXISTS research_watchlist(manager_id TEXT NOT NULL, symbol TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(manager_id,symbol));
            CREATE TABLE IF NOT EXISTS research_notes(id TEXT PRIMARY KEY, manager_id TEXT NOT NULL, symbol TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS research_decisions_immutable_update BEFORE UPDATE ON research_decisions BEGIN SELECT RAISE(ABORT,'immutable decision'); END;
            CREATE TRIGGER IF NOT EXISTS research_decisions_immutable_delete BEFORE DELETE ON research_decisions BEGIN SELECT RAISE(ABORT,'immutable decision'); END;
            ''')
            from aquant.cn_repair_events import initialize
            initialize(db)
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=30, factory=ManagedConnection)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()
    def _save_run(self, result):
        result['updated_at'] = stamp()
        with self.connect() as db:
            db.execute('UPDATE research_runs SET updated_at=?,status=?,payload=? WHERE id=?', (result['updated_at'],result['status'],dump(result),result['id']))
    def status(self, run_id):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM research_runs WHERE id=?',(run_id,)).fetchone()
        return json.loads(row[0]) if row else None
    def run(self, decision_time=None, max_symbols=50, top_n=10, run_id=None, managers=None, manager_id=None, as_of=None, run_mode=None):
        requested_day=str(as_of) if as_of else None
        run_mode=run_mode or ('historical_replay' if as_of or decision_time else 'live')
        if run_mode not in ('live','historical_replay'):raise ValueError('研究模式无效')
        decision = dt((str(as_of)+'T15:00:00+08:00') if as_of else (decision_time or stamp()))
        managers = [manager_id] if manager_id else list(managers or MANAGERS)
        if not managers or any(m not in MANAGERS for m in managers):
            raise ValueError('unknown_manager')
        limit = min(50, max(1,int(max_symbols)))
        top_n = max(1,min(50,int(top_n)))
        run_id = run_id or str(uuid.uuid4())
        result = dict(id=run_id,created_at=stamp(),updated_at=stamp(),status='running',decision_time=decision.isoformat(),managers=managers,max_symbols=limit,top_n=top_n,scope=[],source='shared_dynamic_universe',cutoff=None,processed=0,errors=[],excluded=[],independent_execution_enabled=False)
        result.update(run_mode=run_mode,requested_as_of=requested_day,source_run_id=run_id)
        with self.connect() as db:
            inserted = db.execute('INSERT OR IGNORE INTO research_runs VALUES(?,?,?,?,?)',(run_id,result['created_at'],result['updated_at'],'running',dump(result))).rowcount
        if not inserted:
            return self.status(run_id)
        try:
            pool = [dict(x) if isinstance(x,dict) else {'symbol':str(x)} for x in self.list_symbols()]
            unique = {str(x['symbol']):x for x in pool}
            watches = {x['symbol'] for x in self.watchlist() if x['manager_id'] in managers}
            # Watch owners are evaluated first, all remaining scope follows adapter ordering.
            ordered = sorted(unique, key=lambda s: s not in watches)
            result['scope'] = ordered[:limit]
            result['eligible_count'] = len(unique)
            result['scope_limitation'] = 'bounded evaluated scope; industry comparison is not whole market'
            result['excluded'] = [{'symbol':s,'reason':'bounded_scope_limit'} for s in ordered[limit:]]
            try:benchmark = complete_frame(self.load_benchmark(),decision)
            except Exception:benchmark=[]
            brows = records(benchmark)
            if requested_day:
                cutoff=requested_day
            elif brows:
                cutoff = brows[-1]['trade_date']
            else:
                available=[]
                for symbol in result['scope']:
                    try:
                        available.extend(r['trade_date'] for r in records(complete_frame(self.load_frame(symbol),decision)))
                    except Exception:
                        pass
                cutoff=max(available) if available else decision.date().isoformat()
            result['cutoff'] = cutoff
            as_of = datetime.combine(dt(cutoff).date(),time(15),CN).isoformat()
            benchmark = complete_frame(benchmark,dt(as_of))
            self._save_run(result)
            shared_calendar=[]
            if self.load_calendar:
                try:shared_calendar=sorted(set(str(d)[:10] for d in self.load_calendar()))
                except Exception:pass
            for symbol in result['scope']:
                progress = dict(symbol=symbol,status='complete',errors=[])
                try:
                    frame = complete_frame(self.load_frame(symbol),dt(as_of))
                    rows = records(frame)
                    if not rows or rows[-1]['trade_date'] != cutoff:
                        raise ValueError('missing_daily_bar_at_cutoff')
                    evidence = [dict(e) for e in (self.load_evidence(symbol,as_of) or []) if e.get('available_at') and dt(e['available_at']) <= dt(as_of)]
                    shared_knowledge=stamp()
                    try:shared_evidence=self.load_evidence(symbol,shared_knowledge) or []
                    except Exception:shared_evidence=evidence
                    for manager in managers:
                        try:
                            raw = self.repair_evaluator(frame,benchmark,evidence,as_of,symbol=symbol) if manager == 'trend_repair' else self.native_evaluator(manager,frame,benchmark,unique[symbol],as_of)
                            raw = dict(raw or {'status':'reject','reasons':['native_signal_not_matched']})
                            action = str(raw.get('action',raw.get('status','reject')))
                            action = {'buy':'entry','buy_candidate':'entry','enter':'entry'}.get(action,action)
                            reasons = raw.get('reasons') or [raw.get('reason','')]
                            missing = len(rows)<70 or any('data_gap' in str(r) or 'required' in str(r) for r in reasons)
                            item = dict(raw,id=str(uuid.uuid4()),run_id=run_id,manager_id=manager,symbol=symbol,name=unique[symbol].get('name'),industry=unique[symbol].get('industry','unknown'),as_of=cutoff,decision_time=as_of,recorded_at=stamp(),action=action,phase='complete_daily_research',strategy_version=raw.get('strategy_version','native-existing-rules'),features=dict({'scope_return20':float(rows[-1]['close'])/float(rows[-21]['close'])-1 if len(rows)>=21 else None}, **raw.get('features',raw.get('metrics',{}))),reasons=reasons,trigger=raw.get('trigger',raw.get('contract')),invalidation=raw.get('invalidation',(raw.get('contract') or {}).get('invalidation_price')),evidence=evidence,missing_evidence=missing or (manager=='trend_repair' and not raw.get('evidence')),shape_matched=bool(manager=='trend_repair' and action!='reject' and len(rows)>=70 and raw.get('metrics',{}).get('prior_gain',0)>=.2 and .08<=raw.get('metrics',{}).get('adjustment',0)<=.35),bars=rows[-70:],provenance={'source':unique[symbol].get('source','shared_persisted_universe'),'bar_cutoff':cutoff,'metadata':unique[symbol]},independent_execution_enabled=False)
                            item.update(run_mode=run_mode,requested_as_of=requested_day,source_run_id=run_id,actual_created_at=item['recorded_at'])
                            if manager=='trend_repair':
                                from aquant.cn_repair_entry_policy import apply_entry_policy
                                raw_policy=apply_entry_policy(raw,cutoff,item['recorded_at'],dict(run_mode=run_mode))
                                if raw_policy is not raw:item.update(action=raw_policy.get('status',item['action']),strategy_version=raw_policy.get('strategy_version'),baseline_qualified=raw.get('status')=='entry',baseline_version=raw.get('strategy_version'),entry_policy=raw_policy.get('entry_policy'))
                            # Optional research-only attachment. Its failure cannot alter the native decision.
                            try:
                                from aquant.cn_shared_research import attachment_ref,calendar_proof
                                knowledge=shared_knowledge;anchor=max(str(item['as_of']),knowledge[:10])
                                context_input=dict(item,expected_sessions=[d for d in shared_calendar if d>anchor][:5],calendar_source='existing_shared_trading_days' if shared_calendar else 'not_recorded',calendar_evidence=calendar_proof(shared_calendar,knowledge) if shared_calendar else None)
                                item['shared_research_ref']=attachment_ref(self.db_path,context_input,shared_evidence,knowledge)
                            except Exception as exc:item['shared_research_ref']=dict(status='unavailable',error_type=type(exc).__name__,trade_authority=False)
                            with self.connect() as db:
                                db.execute('INSERT INTO research_decisions VALUES(?,?,?,?,?,?,?)',(item['id'],run_id,manager,symbol,cutoff,item['action'],dump(item)))
                                if manager=='trend_repair':
                                    from aquant.cn_repair_events import initialize,freeze_result,anchor_from_frame
                                    from aquant.cn_repair_entry_policy import signal_factor
                                    # Schema is initialized before transaction below, not while inserting a decision.
                                    event_item=dict(item,anchor_factor=signal_factor(symbol,cutoff,(raw.get('contract') or {}).get('entry_reference')),anchor=anchor_from_frame(frame,item['recorded_at']),qualified=item['action']=='entry',technical_match=item.get('shape_matched'),quote=dict(latestClose=float(rows[-1]['close'])))
                                    freeze_result(db,cutoff,symbol,event_item,item['recorded_at'],source='research')
                            if action == 'entry' or (item['shape_matched'] and action!='reject'):
                                self.observe(manager,symbol,'Automatic research observation',item['id'])
                        except Exception as exc:
                            progress['errors'].append({'manager_id':manager,'error':str(exc)})
                except Exception as exc:
                    progress['status']='excluded'
                    progress['errors'].append({'error':str(exc)})
                    result['excluded'].append({'symbol':symbol,'reason':str(exc)})
                with self.connect() as db:
                    db.execute('INSERT INTO research_progress VALUES(?,?,?)',(run_id,symbol,dump(progress)))
                result['processed']+=1
                result['errors'].extend([dict(e,symbol=symbol) for e in progress['errors']])
                self._save_run(result)
            result['status']='completed_with_errors' if result['errors'] else 'completed'
        except Exception as exc:
            result['status']='failed'
            result['errors'].append({'error':str(exc)})
        self._save_run(result)
        result['summary']=self.summary(run_id)
        self._save_run(result)
        return result
    def decisions(self,run_id=None,date=None,manager_id=None,symbol=None,action=None):
        clauses,params=[],[]
        for key,value in [('run_id',run_id),('as_of',date),('manager_id',manager_id),('symbol',symbol),('action',action)]:
            if value is not None:
                clauses.append(key+'=?'); params.append(value)
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM research_decisions'+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY as_of DESC,manager_id,symbol',params).fetchall()
        return [json.loads(x[0]) for x in rows]
    def observe(self,manager_id,symbol,note='',decision_id=None):
        if manager_id not in MANAGERS: raise ValueError('unknown_manager')
        now=stamp()
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO research_watchlist VALUES(?,?,?)',(manager_id,symbol,now))
            if note:
                db.execute('INSERT INTO research_notes VALUES(?,?,?,?,?)',(str(uuid.uuid4()),manager_id,symbol,now,dump({'note':note,'decision_id':decision_id})))
        return {'manager_id':manager_id,'symbol':symbol}
    def watchlist(self,manager_id=None):
        with self.connect() as db:
            rows=db.execute('SELECT * FROM research_watchlist'+(' WHERE manager_id=?' if manager_id else ''),[manager_id] if manager_id else []).fetchall()
            # Resolve display names from existing local data; do not rewrite research history.
            names={}
            symbols=list(dict.fromkeys(row['symbol'] for row in rows))
            if symbols:
                placeholders=','.join('?' for _ in symbols)
                has_universe=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_universe_rows'").fetchone()
                if has_universe:
                    for source in db.execute('SELECT symbol,name FROM paper_universe_rows WHERE symbol IN ('+placeholders+") AND name IS NOT NULL AND trim(name)<>'' AND name<>symbol ORDER BY trade_date DESC",symbols):
                        names.setdefault(source['symbol'],source['name'])
                for source in db.execute("SELECT symbol,json_extract(payload,'$.name') AS name FROM research_decisions WHERE symbol IN ("+placeholders+") AND json_extract(payload,'$.name') IS NOT NULL AND trim(json_extract(payload,'$.name'))<>'' ORDER BY as_of DESC,rowid DESC",symbols):
                    if source['name']!=source['symbol']:names.setdefault(source['symbol'],source['name'])
            output=[]
            for row in rows:
                item=dict(row,name=names.get(row['symbol']))
                item['notes']=[dict(json.loads(n['payload']),created_at=n['created_at']) for n in db.execute('SELECT * FROM research_notes WHERE manager_id=? AND symbol=? ORDER BY created_at,id',(row['manager_id'],row['symbol']))]
                output.append(item)
        return output
    def summary(self,run_id):
        rows=self.decisions(run_id=run_id)
        conflicts=[]
        for symbol in sorted({x['symbol'] for x in rows}):
            intents={x['manager_id']:x['action'] for x in rows if x['symbol']==symbol}
            if len(set(intents.values()))>1: conflicts.append({'symbol':symbol,'intents':intents})
        peers={}
        for industry in {x['industry'] for x in rows}:
            candidates={x['symbol']:x for x in rows if x['industry']==industry}
            peers[industry]={'evaluated_symbols':sorted(candidates),'scope':'evaluated bounded scope only','return20':{s:x.get('features',{}).get('scope_return20') for s,x in candidates.items()},'rank':{s:i+1 for i,s in enumerate(sorted(candidates,key=lambda s:candidates[s].get('features',{}).get('scope_return20') or -999,reverse=True))}}
        top_n=(self.status(run_id) or {}).get('top_n',10)
        ranked={m:sorted([x for x in rows if x['manager_id']==m and (x['action']=='entry' or (x['shape_matched'] and x['action']!='reject'))],key=lambda x:float(x.get('score',x.get('features',{}).get('score',0)) or 0),reverse=True)[:top_n] for m in MANAGERS}
        return {'counts':dict(Counter(x['action'] for x in rows)),'manager_counts':{m:dict(Counter(x['action'] for x in rows if x['manager_id']==m)) for m in MANAGERS},'conflicts':conflicts,'missing_evidence':sum(bool(x['missing_evidence']) for x in rows),'industry_peers':peers,'top_candidates':ranked,'orders_created':0}
    def cards(self,date=None):
        rows=self.decisions(date=date)
        if rows and date is None:
            rows=[r for r in rows if r['as_of']==max(x['as_of'] for x in rows)]
        latest={}
        for row in rows:
            key=(row['manager_id'],row['symbol'])
            if key not in latest or row['recorded_at']>latest[key]['recorded_at']:
                latest[key]=row
        rows=list(latest.values())
        return [dict(manager_id=m,name=name,independent_execution_enabled=False,capital=None,pnl=None,performance_status='independent_execution_not_enabled',counts=dict(Counter(x['action'] for x in rows if x['manager_id']==m))) for m,name in MANAGERS.items()]
    def actual_orders(self):
        # Ledger access is explicitly read-only, including on a database shared by execution.
        uri='file:'+self.db_path.replace('\\','/')+'?mode=ro'
        with self._readonly(uri) as db:
            db.row_factory=sqlite3.Row
            tables={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'paper_orders' not in tables: return []
            cols={x[1] for x in db.execute('PRAGMA table_info(paper_orders)')}
            if 'strategy_name' not in cols: return []
            return [dict(dict(row),attribution='legacy_aggregate',independent_manager_fill=False) for row in db.execute('SELECT * FROM paper_orders')]

    @contextmanager
    def _readonly(self, uri):
        db=sqlite3.connect(uri,uri=True)
        try:
            yield db
        finally:
            db.close()
