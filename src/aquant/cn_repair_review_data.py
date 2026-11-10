"""Read existing sources; only background jobs may refresh their shared cache."""
import hashlib
import json
import os
import sqlite3
import zlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from aquant.cn_repair_review_store import canonical, digest, dt, now, week_for


@contextmanager
def readonly(path):
    db = sqlite3.connect('file:' + str(Path(path).resolve()) + '?mode=ro', uri=True, timeout=8)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


class ExistingData:
    def __init__(self, main=None, discovery=None, cache=None, allow_network=False):
        self.main = Path(main or os.getenv('AQUANT_DB_PATH', 'data/aquant.db'))
        self.discovery = Path(discovery or self.main.parent / 'cn-repair-discovery.sqlite3')
        self.cache = Path(cache or os.getenv('AQUANT_CN_LAB_DB', str(self.main.parent / 'cn_lab.db')))
        self.allow_network = allow_network
        self._rows = {}; self._calendar = {}; self._trades = None

    def calendar(self, cutoff):
        if cutoff in self._calendar:
            return self._calendar[cutoff]
        end = dt(cutoff)
        found = None
        if self.cache.exists():
            with readonly(self.cache) as db:
                for offset in range(8):
                    day = (end.date() - timedelta(days=offset)).isoformat()
                    key = 'ths:' + hashlib.sha256(json.dumps(['/api/a-share/calendar/trading-days', {}, day], sort_keys=True).encode()).hexdigest()
                    row = db.execute('SELECT body,fetched FROM cache WHERE key=?', (key,)).fetchone()
                    if row and row['fetched'] <= end.timestamp():
                        raw = json.loads(zlib.decompress(row['body']))
                        days = sorted({datetime.strptime(str(x['date']), '%Y%m%d').date().isoformat() for x in raw.get('item', []) if x.get('date')})
                        found = dict(days=[d for d in days if d < end.date().isoformat() or (d == end.date().isoformat() and (end.hour, end.minute) >= (15, 20))], known_at=datetime.fromtimestamp(row['fetched'], timezone.utc).isoformat(), complete=True, source='existing_shared_THS_trading_calendar')
                        break
        if not found and self.allow_network:
            from aquant.cn_lab.shared import CachedTHS
            days = [str(x)[:10] for x in CachedTHS(timeout=8).trading_days()]
            found = dict(days=[d for d in days if d <= end.date().isoformat()], known_at=now(), complete=True, source='existing_shared_THS_trading_calendar')
        self._calendar[cutoff] = found or dict(days=[], known_at=cutoff, complete=False, source='calendar_unavailable')
        return self._calendar[cutoff]

    def rows(self, symbol, cutoff):
        key = (symbol, cutoff)
        if key in self._rows:
            return self._rows[key]
        result = []
        if self.discovery.exists():
            with readonly(self.discovery) as db:
                result = [dict(r) for r in db.execute('SELECT d.day AS date,d.open,d.high,d.low,d.close,f.factor FROM daily d LEFT JOIN factors f ON f.symbol=d.symbol AND f.day=d.day WHERE d.symbol=? AND d.day<=? ORDER BY d.day', (symbol, cutoff[:10]))]
        if symbol == '000300.SH' and not result:
            from aquant.data.providers import ThsFinancialApiProvider, normalize_ths_financial_api_daily_bars, timestamp_ms
            calendar_days=self.calendar(cutoff).get('days',[])
            if not calendar_days:return []
            day = calendar_days[-1]; start = (dt(day + 'T00:00:00+08:00').date() - timedelta(days=400)).isoformat()
            # Reuse precisely the existing request identity, never a new source.
            provider = ThsFinancialApiProvider()
            params = dict(thscode=symbol, interval='1d', start=timestamp_ms(start), end=timestamp_ms(day), adjust=provider.adjust)
            key_cache = 'ths:' + hashlib.sha256(json.dumps(['/api/a-share/prices/historical', params], sort_keys=True).encode()).hexdigest()
            raw = None
            if self.cache.exists():
                with readonly(self.cache) as db:
                    r = db.execute('SELECT body FROM cache WHERE key=?', (key_cache,)).fetchone()
                    if r:
                        raw = json.loads(zlib.decompress(r['body']))
            if raw:
                frame = normalize_ths_financial_api_daily_bars(raw.get('item', []), requested_symbol=symbol, adjustment=provider.adjust)
            elif self.allow_network:
                from aquant.cn_lab.shared import CachedTHS
                frame = CachedTHS(timeout=8).daily_bars(symbol, start, day)
            else:
                frame = None
            if frame is not None:
                result = [dict(date=str(r['trade_date'])[:10], **{k:float(r[k]) for k in ('open','high','low','close')}, factor=1.0, factor_verified=True, source='verified_index_000300_THScache') for r in frame.to_dict('records')]
        self._rows[key] = result
        return result

    def trades(self, symbol=None):
        if self._trades is None:
            self._trades = []
            if self.main.exists():
                with readonly(self.main) as db:
                    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if {'fm_fills', 'paper_fills', 'paper_orders', 'fm_lots'} <= tables:
                        account=db.execute('SELECT id FROM paper_accounts WHERE name=?',(os.getenv('AQUANT_PAPER_DISPLAY_ACCOUNT','').strip() or 'system-paper-target-scenario-2026q3',)).fetchone()
                        if not account:return []
                        rows = db.execute("SELECT f.*,p.trade_date,p.price,o.filled_at,o.signal_date,fo.contract AS frozen_contract FROM fm_fills f JOIN paper_fills p ON p.id=f.fill_id JOIN paper_orders o ON o.id=f.order_id JOIN fm_orders fo ON fo.order_id=f.order_id AND fo.account_id=f.account_id WHERE f.manager='trend_repair' AND f.account_id=? AND o.account_id=f.account_id ORDER BY p.trade_date,f.fill_id",(account[0],))
                        for r in rows:
                            filled_at=r['filled_at']
                            if filled_at:
                                parsed=datetime.fromisoformat(filled_at.replace('Z','+00:00'));filled_at=(parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed).isoformat()
                            item = dict(id=r['fill_id'], symbol=r['symbol'], date=r['trade_date'], filled_at=filled_at, signal_date=r['signal_date'], side=r['side'], price=r['price'], quantity=r['quantity'], fee=r['fees']/100, version=r['version'], opportunity_id=json.loads(r['frozen_contract']).get('opportunity_id'), decision_id=r['decision'], lot_id=r['fill_id'] if r['side'] == 'BUY' else None, allocations=json.loads(r['allocations']), net_pnl=None, pnl_status='开仓不计已实现收益' if r['side']=='BUY' else '批次成本不足，未推算收益')
                            if r['side'] == 'SELL':
                                cost = 0; valid = True
                                for lot_id, quantity in item['allocations']:
                                    lot = db.execute('SELECT unit_cost FROM fm_lots WHERE fill_id=? AND manager=?', (lot_id, 'trend_repair')).fetchone()
                                    if not lot: valid=False; break
                                    cost += lot[0] * quantity
                                if valid and sum(q for _,q in item['allocations']) == r['quantity']:
                                    item.update(net_pnl=(r['notional']-r['fees']-cost)/100,pnl_status='按原经理批次含成本计算')
                            self._trades.append(item)
        return [dict(x) for x in self._trades if symbol is None or x['symbol'] == symbol]

    def snapshot(self,symbols,requested_cutoff):
        calendar=self.calendar(requested_cutoff)
        rows={symbol:self.rows(symbol,requested_cutoff) for symbol in set(symbols)|{'000300.SH'}}
        trades=self.trades()
        captured=now()
        class FrozenInputs:
            cutoff=captured
            def calendar(self,cutoff):return calendar
            def rows(self,symbol,cutoff):return rows.get(symbol,[])
            def trades(self,symbol=None):return [dict(t) for t in trades if symbol is None or t['symbol']==symbol]
        return FrozenInputs()

    def import_history(self, store):
        """Import explicitly non-prospective snapshots, never infer first qualified."""
        count = 0
        if self.discovery.exists():
            with readonly(self.discovery) as db:
                for row in db.execute('SELECT day,symbol,payload FROM repair_results ORDER BY day,symbol'):
                    p = json.loads(row['payload'])
                    if p.get('run_mode')=='live':continue
                    if not (p.get('technical_match') or p.get('qualified')):
                        continue
                    known = p.get('evidence_checked_at') or p.get('checked_at')
                    if not known:
                        continue
                    e = dict(id='legacy-scan:'+digest([row['day'],row['symbol'],p]),opportunity_id='legacy-date:'+digest([row['day'],row['symbol']]),symbol=row['symbol'],name=p.get('name') or row['symbol'],industry=p.get('industry'),known_at=known,signal_date=row['day'],week=week_for(row['day']),source_class='legacy_scan_snapshot',source='independent_scan',kind='qualified' if p.get('qualified') else 'technical_watch',strategy_version=p.get('strategy_version') or 'unrecorded',features=p.get('features') or {},contract=p.get('contract') or p.get('trigger') or {},reason=p.get('reason'),evidence_refs=p.get('evidence') or [],production_allowed=bool(p.get('production_eligible')),anchor=None,original_record_id='scan:'+row['day']+':'+row['symbol'],gaps=['留存的最新扫描复核结果，不能证明当时首次已合格；不进入正式晋级分母'])
                    store.append_event(e);count+=1
        if self.main.exists():
            with readonly(self.main) as db:
                for row in db.execute("SELECT id,payload FROM research_decisions WHERE manager_id='trend_repair' ORDER BY as_of,id"):
                    p = json.loads(row['payload'])
                    if p.get('run_mode')=='live':continue
                    if not (p.get('shape_matched') or p.get('action')=='entry'):
                        continue
                    known=p.get('recorded_at')
                    if not known:continue
                    source_class='historical_replay' if p.get('run_mode')=='historical_replay' else 'legacy_research'
                    e=dict(id='legacy-research:'+row['id'],opportunity_id='legacy-date:'+digest([p['as_of'],p['symbol']]),symbol=p['symbol'],name=p.get('name') or p['symbol'],industry=p.get('industry'),known_at=known,signal_date=p['as_of'],week=week_for(p['as_of']),source_class=source_class,source='research',kind='qualified' if p.get('action')=='entry' else 'technical_watch',strategy_version=p.get('strategy_version'),features=p.get('features') or {},contract=p.get('contract') or p.get('trigger') or {},reason='；'.join(p.get('reasons') or []),evidence_refs=p.get('evidence') or [],production_allowed=False,anchor=None,source_run_id=p.get('run_id'),original_record_id=p['id'],gaps=['旧研究任务缺少可靠实时模式证明；保留原始记录，不推定当时推荐'])
                    store.append_event(e);count+=1
        return count
