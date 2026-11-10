"""Offline integration primitives. NOT connected to any runner or live account.

Authoritative mutation is supplied by the existing core, on this same connection.
This adapter never writes authoritative cash, positions, orders or fills.
"""
from dataclasses import dataclass
from datetime import datetime
import json
from aquant.cn_manager_ownership import Ledger, OwnershipError, MANAGERS, minor

def deployable_envelope(cash, equity, retained_gross, reserve=1_000_000):
    """Integer fen; reserve >= 10k yuan; legacy is never assigned to managers.

    Return initialize(authorized, reserve, absolute_gross_cap) inputs. Retained
    exposure is deducted BEFORE equal division; unallocated public cash stays public.
    """
    if any(type(v) is not int or v < 0 for v in (cash, equity, retained_gross, reserve)):
        raise OwnershipError('nonnegative integer fen required')
    if reserve < 1_000_000 or cash < reserve:
        raise OwnershipError('minimum public reserve unavailable')
    gross_cap = equity * 40 // 100
    free = min(cash-reserve, max(0, gross_cap-retained_gross))
    return free+reserve, reserve, gross_cap


@dataclass(frozen=True)
class Demand:
    manager: str
    decision: str
    symbol: str
    lots: int
    lot_risk: int


def fair_lots(demands, gross_room):
    """Canonical manager round-robin, one board lot per turn.

    Manager order is fixed, independent of caller order. Multiple decisions cannot
    multiply a manager's turns. This is ONLY gross allocation; batch sector/name/
    cash/drawdown guards must still accept the complete proposed reservation set.
    """
    if type(gross_room) is not int or gross_room < 0:
        raise OwnershipError('invalid gross room')
    groups = {m: [] for m in MANAGERS}
    result = {}
    for d in demands:
        key = (d.manager, d.decision, d.symbol)
        if d.manager not in groups or not d.decision or key in result or type(d.lots) is not int or d.lots < 0 or type(d.lot_risk) is not int or d.lot_risk <= 0:
            raise OwnershipError('invalid/duplicate demand')
        groups[d.manager].append(d)
        result[key] = 0
    for group in groups.values():
        group.sort(key=lambda d: (d.decision, d.symbol))
    indices = {m: 0 for m in MANAGERS}
    while True:
        progress = False
        for manager in MANAGERS:
            group = groups[manager]
            for offset in range(len(group)):
                i = (indices[manager]+offset) % len(group)
                d = group[i]
                key = (manager, d.decision, d.symbol)
                if result[key] < d.lots and d.lot_risk <= gross_room:
                    result[key] += 1
                    gross_room -= d.lot_risk
                    indices[manager] = (i+1) % len(group)
                    progress = True
                    break
        if not progress:
            return result


def check_quote(now, observed, price, signal_price):
    if now.tzinfo is None or observed.tzinfo is None:
        raise OwnershipError('timezone-aware quote required')
    age = (now-observed).total_seconds()
    from math import isfinite
    if not 0 <= age <= 90 or not all(isfinite(v) and v > 0 for v in (price, signal_price)):
        raise OwnershipError('stale/future/invalid quote')
    if price > signal_price * 1.03:
        raise OwnershipError('chase exceeds 3 percent')


class TransactionAdapter:
    """Testable hook protocol; caller MUST BEGIN IMMEDIATE, rollback on ANY error.

    preflight precedes all original core fill validation/mutation. Core must use
    returned aggregate availability and must preserve existing aggregate contracts.
    postflight follows INSERT fill + order filled, before commit, same connection.
    """
    def __init__(self, db):
        self.db, self.ledger = db, Ledger(db)

    def plan(self, account, manager, version, decision, symbol, side, quantity,
             signal_date, requested_price, contract, cash_minor, risk_minor, selected_lots=None):
        """Only called AFTER external full-batch market/risk/quote validation.

        Requires explicit offline migration. Creates the ORIGINAL authoritative
        order and projection reservation atomically; no alternative order ledger.
        """
        self.ledger._tx()
        if side not in ('BUY','SELL') or manager not in MANAGERS or not decision or not version:
            raise OwnershipError('invalid intent')
        if quantity <= 0 or type(quantity) is not int or (side == 'BUY' and quantity % 100):
            raise OwnershipError('invalid board lot')
        from aquant.cn_manager_capacity import entry_pause_reason
        if side=='BUY' and entry_pause_reason(account):raise OwnershipError(entry_pause_reason(account))
        if manager == 'trend_repair' and side == 'BUY' and not contract.get('verified_operating_evidence'):
            raise OwnershipError('repair remains watch-only without verified operating evidence')
        existing = self.db.execute('SELECT id,quantity,requested_price,signal_date FROM paper_orders WHERE account_id=? AND manager_id=? AND strategy_version=? AND decision_id=? AND side=? AND symbol=?', (account,manager,version,decision,side.lower(),symbol)).fetchone()
        if existing:
            if tuple(existing)[1:] != (quantity,requested_price,signal_date):
                raise OwnershipError('conflicting intent replay')
            from aquant.cn_exit_batches import bind,selection
            if selected_lots is not None:
                if selection(self.db,existing[0]) is None:raise OwnershipError('native intent cannot acquire batch selection')
                bind(self.db,existing[0],selected_lots,signal_date)
            elif selection(self.db,existing[0]):raise OwnershipError('explicit batch replay required')
            return existing[0]
        cur=self.db.execute('''INSERT INTO paper_orders(account_id,manager_id,decision_id,symbol,side,quantity,signal_date,requested_price,strategy_version,reason,stop_loss_price,take_profit_price,strategy_name)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(account,manager,decision,symbol,side.lower(),quantity,signal_date,requested_price,version,(contract.get('entry_reason') or '所属经理完整日线独立入场') if side=='BUY' else '所属经理按原批次冻结止损、止盈或趋势合同退出',contract.get('stop'),contract.get('take'),manager))
        self.ledger.reserve(cur.lastrowid,manager,version,decision,cash_minor,risk_minor,contract)
        if selected_lots is not None:
            from aquant.cn_exit_batches import bind,MARKER
            bind(self.db,cur.lastrowid,selected_lots,signal_date)
            self.db.execute("UPDATE paper_orders SET reason=reason||? WHERE id=?",(' · '+MARKER,cur.lastrowid))
        return cur.lastrowid

    def cancel(self, order_id):
        self.ledger._tx()
        r=self.ledger.reservation(order_id)
        if r is None:
            raise OwnershipError('cannot cancel unmanaged legacy intent')
        self.ledger.cancel(order_id)
        self.db.execute("UPDATE paper_orders SET status='cancelled' WHERE id=? AND status IN ('planned','pending')", (order_id,))

    def preflight(self, order_id, trade_date):
        self.ledger._tx()
        r = self.ledger.reservation(order_id)
        if r is None or r['status'] != 'reserved':
            raise OwnershipError('missing manager reservation')
        self.ledger._validate_order(order_id, r, ('planned', 'pending'))
        report = self.ledger.reconcile(r['account_id'])
        if not report['consistent']:
            raise OwnershipError('reconciliation failed: '+str(report['errors']))
        if r['side'] == 'SELL':
            self.ledger.validate_sell(order_id, trade_date)
            from aquant.cn_exit_batches import validate
            explicit = validate(self.db,order_id,trade_date)
            remaining = r['quantity']
            for qty, frozen in ([] if explicit else self.db.execute('SELECT remaining,contract FROM fm_lots WHERE account_id=? AND manager=? AND symbol=? AND bought<? AND remaining>0 ORDER BY bought,fill_id', (r['account_id'],r['manager'],r['symbol'],trade_date))):
                if frozen != r['contract']:
                    raise OwnershipError('sell contract differs from own frozen FIFO lot; split exits required')
                remaining -= min(remaining,qty)
                if not remaining:
                    break
        base = json.loads(self.db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?', (r['account_id'],)).fetchone()[0])
        legacy = next((p for p in base['positions'] if p['symbol'] == r['symbol']), None)
        # Original release_t_plus_one can no longer release the whole aggregate.
        legacy_available = 0
        if legacy:
            opened = legacy.get('opened_trade_date')
            if not opened:
                raise OwnershipError('legacy T+1 evidence missing')
            legacy_available = self.ledger.legacy_available(r['account_id'],r['symbol'],trade_date)
        owned_available = sum(self.ledger.available_quantity(r['account_id'], m, r['symbol'], trade_date) for m in MANAGERS)
        position = self.db.execute('SELECT * FROM paper_positions WHERE account_id=? AND symbol=?', (r['account_id'], r['symbol'])).fetchone()
        if position:
            columns = [c[1] for c in self.db.execute('PRAGMA table_info(paper_positions)')]
            position = dict(zip(columns, position))
        contracts = {k: position[k] for k in ('opened_trade_date','stop_loss_price','take_profit_price','strategy_name') if position and k in position}
        return dict(identity=r, day=trade_date, available=legacy_available+owned_available, old_contracts=contracts)

    def postflight(self, token, fill_id):
        self.ledger._tx()
        r = token['identity']
        fill = self.db.execute('SELECT order_id,trade_date FROM paper_fills WHERE id=?', (fill_id,)).fetchone()
        # fill's order must be the immutable reserved order, not a same-symbol peer.
        oid = self.db.execute('SELECT order_id FROM fm_orders WHERE account_id=? AND manager=? AND version=? AND decision=? AND side=? AND symbol=?', tuple(r[k] for k in ('account_id','manager','version','decision','side','symbol'))).fetchone()[0]
        if fill is None or tuple(fill) != (oid, token['day']):
            raise OwnershipError('fill identity/date mismatch')
        self.ledger.apply_fill(fill_id)
        from aquant.cn_profit_execution import record_profit_fill
        record_profit_fill(self.db,fill_id,tokenidentity=r)
        if r['side']=='BUY':
            from aquant.cn_exit_state import initialize_fill
            initialize_fill(self.db,fill_id)
        row = self.db.execute('SELECT * FROM paper_positions WHERE account_id=? AND symbol=?', (r['account_id'], r['symbol'])).fetchone()
        if row:
            cols = [c[1] for c in self.db.execute('PRAGMA table_info(paper_positions)')]
            p = dict(zip(cols, row))
            expected = token['available'] - (r['quantity'] if r['side'] == 'SELL' else 0)
            if p.get('available_quantity') != expected:
                raise OwnershipError('core aggregate T+1 projection incorrect')
            if any(p.get(k) != v for k,v in token['old_contracts'].items()):
                raise OwnershipError('core overwrote existing position contract')
        if not self.ledger.reconcile(r['account_id'])['consistent']:
            raise OwnershipError('post-fill reconciliation failed')
