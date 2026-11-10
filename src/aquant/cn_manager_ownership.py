"""Ownership projections for the existing paper ledger; amounts are integer fen.
All mutations require a caller-owned transaction. Never commits or edits paper_*.
"""
from decimal import Decimal, ROUND_HALF_UP
import json
from datetime import date

MANAGERS = ('trend_momentum', 'breakout', 'volume_trend', 'trend_repair')


def minor(value):
    return int((Decimal(str(value)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


class OwnershipError(ValueError):
    pass


class Ledger:
    def __init__(self, db):
        self.db = db

    def _tx(self):
        if not self.db.in_transaction:
            raise OwnershipError('caller must BEGIN IMMEDIATE before mutation')

    def schema(self):
        self._tx()
        statements = [
            "CREATE TABLE IF NOT EXISTS fm_baseline(account_id INTEGER PRIMARY KEY, inventory TEXT NOT NULL, cash TEXT NOT NULL)",
            '''CREATE TABLE IF NOT EXISTS fm_allocation (
                account_id INTEGER PRIMARY KEY, authorized INTEGER NOT NULL,
                reserve INTEGER NOT NULL, gross_cap INTEGER NOT NULL, share INTEGER NOT NULL,
                remainder INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)''',
            '''CREATE TABLE IF NOT EXISTS fm_cash (
                account_id INTEGER NOT NULL, manager TEXT NOT NULL, cash INTEGER NOT NULL,
                PRIMARY KEY(account_id,manager))''',
            '''CREATE TABLE IF NOT EXISTS fm_orders (
                order_id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL, manager TEXT NOT NULL,
                version TEXT NOT NULL, decision TEXT NOT NULL, side TEXT NOT NULL,
                symbol TEXT NOT NULL, quantity INTEGER NOT NULL, reserved INTEGER NOT NULL,
                risk INTEGER NOT NULL, status TEXT NOT NULL, contract TEXT NOT NULL,
                UNIQUE(account_id,manager,version,decision,side,symbol))''',
            '''CREATE TABLE IF NOT EXISTS fm_lots (
                fill_id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL, manager TEXT NOT NULL,
                symbol TEXT NOT NULL, bought TEXT NOT NULL, quantity INTEGER NOT NULL,
                remaining INTEGER NOT NULL, unit_cost REAL NOT NULL, contract TEXT NOT NULL)''',
            '''CREATE TABLE IF NOT EXISTS fm_fills (
                fill_id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL UNIQUE,
                account_id INTEGER NOT NULL, manager TEXT NOT NULL, version TEXT NOT NULL,
                decision TEXT NOT NULL, side TEXT NOT NULL, symbol TEXT NOT NULL,
                quantity INTEGER NOT NULL, notional INTEGER NOT NULL, fees INTEGER NOT NULL,
                allocations TEXT NOT NULL)'''
        ]
        for statement in statements:
            self.db.execute(statement)

    def initialize(self, account_id, authorized_capital_minor, reserve_minor, gross_cap_minor):
        """Authorized cash envelope includes reserve. Caller establishes available budget
        after retained holdings and total 40% policy. Never pass total equity implicitly.
        gross_cap_minor is the absolute account gross cap including legacy exposure.
        """
        self._tx()
        args = (authorized_capital_minor, reserve_minor, gross_cap_minor)
        if any(type(x) is not int or x < 0 for x in args) or reserve_minor > authorized_capital_minor:
            raise OwnershipError('invalid explicit allocation')
        old = self.db.execute('SELECT authorized,reserve,gross_cap FROM fm_allocation WHERE account_id=?', (account_id,)).fetchone()
        if old:
            if tuple(old) != args:
                raise OwnershipError('allocation is immutable; no daily resplit')
            return
        cash = self.db.execute('SELECT cash FROM paper_accounts WHERE id=?', (account_id,)).fetchone()
        if not cash or authorized_capital_minor > minor(cash[0]):
            raise OwnershipError('allocation exceeds authoritative cash')
        inventory = self.migration_inventory(account_id)
        self.db.execute('INSERT INTO fm_baseline VALUES(?,?,?)',(account_id,json.dumps(inventory,sort_keys=True),str(cash[0])))
        share, remainder = divmod(authorized_capital_minor - reserve_minor, 4)
        self.db.execute('INSERT INTO fm_allocation(account_id,authorized,reserve,gross_cap,share,remainder) VALUES(?,?,?,?,?,?)', (account_id,*args,share,remainder))
        self.db.executemany('INSERT INTO fm_cash VALUES(?,?,?)', [(account_id,m,share) for m in MANAGERS])

    def available_cash(self, account, manager):
        row = self.db.execute('SELECT cash FROM fm_cash WHERE account_id=? AND manager=?',(account,manager)).fetchone()
        if row is None:
            raise OwnershipError('unknown manager/account')
        held = self.db.execute("SELECT coalesce(sum(reserved),0) FROM fm_orders WHERE account_id=? AND manager=? AND status='reserved'",(account,manager)).fetchone()[0]
        return row[0] - held

    def shared_available_cash(self, account):
        cash=minor(self.db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0])
        held=self.db.execute("SELECT coalesce(sum(reserved),0) FROM fm_orders WHERE account_id=? AND side='BUY' AND status='reserved'",(account,)).fetchone()[0]
        return cash-held

    def treasury_schema(self):
        self._tx()
        self.db.execute('CREATE TABLE IF NOT EXISTS fm_treasury_transfers(transfer_id TEXT PRIMARY KEY,account_id INTEGER NOT NULL,source TEXT NOT NULL,destination TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>0),reason TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        for action in ('UPDATE','DELETE'):
            self.db.execute(f"CREATE TRIGGER IF NOT EXISTS fm_treasury_no_{action.lower()} BEFORE {action} ON fm_treasury_transfers BEGIN SELECT RAISE(ABORT,'immutable treasury transfer'); END")
        self.db.execute('CREATE TABLE IF NOT EXISTS fm_shared_rotation(account_id INTEGER PRIMARY KEY,next_manager INTEGER NOT NULL)')

    def transfer_cash(self, account, source, destination, amount, transfer_id, reason):
        self.treasury_schema()
        if source not in ('public',*MANAGERS) or destination not in ('public',*MANAGERS) or source==destination or type(amount) is not int or amount<=0 or not transfer_id or not reason:
            raise OwnershipError('invalid_treasury_transfer')
        args=(transfer_id,account,source,destination,amount,reason)
        old=self.db.execute('SELECT transfer_id,account_id,source,destination,amount,reason FROM fm_treasury_transfers WHERE transfer_id=?',(transfer_id,)).fetchone()
        if old:
            if tuple(old)!=args:raise OwnershipError('conflicting_treasury_replay')
            return
        public=minor(self.db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0])-self.db.execute('SELECT coalesce(sum(cash),0) FROM fm_cash WHERE account_id=?',(account,)).fetchone()[0]
        available=public if source=='public' else self.available_cash(account,source)
        if available<amount:raise OwnershipError('treasury_source_insufficient')
        if source!='public':self.db.execute('UPDATE fm_cash SET cash=cash-? WHERE account_id=? AND manager=?',(amount,account,source))
        if destination!='public':self.db.execute('UPDATE fm_cash SET cash=cash+? WHERE account_id=? AND manager=?',(amount,account,destination))
        self.db.execute('INSERT INTO fm_treasury_transfers(transfer_id,account_id,source,destination,amount,reason) VALUES(?,?,?,?,?,?)',args)

    def recall_idle_cash(self, account, key, managers=MANAGERS):
        for manager in managers:
            available=self.available_cash(account,manager)
            if available>0:self.transfer_cash(account,manager,'public',available,f'{account}:{key}:recall:{manager}','recall_unreserved_cash')

    def fund_reservation(self, account, manager, amount, order_id):
        if amount>self.shared_available_cash(account):raise OwnershipError('shared_cash_insufficient')
        if not self.reconcile(account)['consistent']:raise OwnershipError('treasury_ledger_inconsistent')
        self.recall_idle_cash(account,f'order:{order_id}')
        self.transfer_cash(account,'public',manager,amount,f'{account}:order:{order_id}:fund','fee_inclusive_buy_reservation')

    def reserve(self, order_id, manager, version, decision, cash_minor=0, risk_minor=0, contract=None):
        self._tx()
        if manager not in MANAGERS or not version or not decision or any(type(x) is not int or x < 0 for x in (cash_minor,risk_minor)):
            raise OwnershipError('invalid identity/reservation')
        order = self.db.execute('SELECT account_id,side,symbol,quantity,status FROM paper_orders WHERE id=?',(order_id,)).fetchone()
        if not order or order[4] not in ('planned','pending'):
            raise OwnershipError('order is not pending')
        account, side, symbol, quantity, _ = order
        side = side.upper()
        if side not in ('BUY','SELL') or quantity <= 0:
            raise OwnershipError('invalid order')
        contract_json = json.dumps(contract or {},sort_keys=True,separators=(',',':'))
        values = (order_id,account,manager,version,decision,side,symbol,quantity,cash_minor,risk_minor,'reserved',contract_json)
        old = self.db.execute('SELECT * FROM fm_orders WHERE order_id=?',(order_id,)).fetchone()
        if old:
            if tuple(old) != values:
                raise OwnershipError('conflicting replay or closed reservation')
            return
        if side == 'BUY':
            from aquant.cn_manager_capacity import entry_pause_reason
            if entry_pause_reason(account):raise OwnershipError(entry_pause_reason(account))
            if cash_minor <= 0 or risk_minor <= 0 or cash_minor < risk_minor:
                raise OwnershipError('buy reservation must include notional and fees')
            from aquant.cn_manager_capacity import shared_enabled
            shared=shared_enabled(account)
            if not shared and cash_minor > self.available_cash(account,manager):
                raise OwnershipError('manager has insufficient own cash')
            cap = self.db.execute('SELECT gross_cap FROM fm_allocation WHERE account_id=?',(account,)).fetchone()[0]
            # Authoritative market exposure includes legacy/unassigned holdings.
            exposure = minor(self.db.execute('SELECT coalesce(sum(quantity*last_price),0) FROM paper_positions WHERE account_id=?',(account,)).fetchone()[0])
            held = self.db.execute("SELECT coalesce(sum(risk),0) FROM fm_orders WHERE account_id=? AND status='reserved'",(account,)).fetchone()[0]
            if not shared and exposure + held + risk_minor > cap:
                raise OwnershipError('account gross exposure cap')
            total_held = self.db.execute("SELECT coalesce(sum(reserved),0) FROM fm_orders WHERE account_id=? AND status='reserved'",(account,)).fetchone()[0]
            total_cash = minor(self.db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0])
            reserve = self.db.execute('SELECT reserve FROM fm_allocation WHERE account_id=?',(account,)).fetchone()[0]
            if total_cash - total_held - cash_minor < (0 if shared else reserve):
                raise OwnershipError('shared_cash_insufficient' if shared else 'account cash reserve')
        elif cash_minor or risk_minor:
            raise OwnershipError('sell cannot reserve buy cash/risk')
        if side=='SELL' and self.db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_exit_selection'").fetchone():
            if self.db.execute("SELECT 1 FROM fm_exit_selection e JOIN fm_orders o ON o.order_id=e.order_id WHERE o.account_id=? AND o.manager=? AND o.symbol=? AND o.side='SELL' AND o.status='reserved' AND o.order_id!=?",(account,manager,symbol,order_id)).fetchone():raise OwnershipError('explicit own batch already reserved')
        self._validate_order(order_id,dict(account_id=account,side=side,symbol=symbol,quantity=quantity,manager=manager,version=version,decision=decision),('planned','pending'))
        if side=='BUY' and shared:self.fund_reservation(account,manager,cash_minor,order_id)
        self.db.execute('INSERT INTO fm_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',values)

    def cancel(self, order_id):
        self._tx()
        if self.db.execute('SELECT 1 FROM fm_fills WHERE order_id=?',(order_id,)).fetchone():
            raise OwnershipError('filled order cannot be cancelled')
        changed=self.db.execute("UPDATE fm_orders SET status='cancelled',reserved=0,risk=0 WHERE order_id=? AND status='reserved'",(order_id,)).rowcount
        from aquant.cn_manager_capacity import shared_enabled
        row=self.reservation(order_id)
        if changed and row and row['manager'] in MANAGERS and shared_enabled(row['account_id']):self.recall_idle_cash(row['account_id'],f'cancel:{order_id}',(row['manager'],))

    def available_quantity(self, account, manager, symbol, trade_date):
        date.fromisoformat(trade_date)
        return self.db.execute('SELECT coalesce(sum(remaining),0) FROM fm_lots WHERE account_id=? AND manager=? AND symbol=? AND bought<?',(account,manager,symbol,trade_date)).fetchone()[0]

    def apply_fill(self, fill_id):
        """Call after authoritative fill INSERT, before its transaction commits.
        Caller must rollback entire transaction on any error. Single full fill per
        existing order is required. Duplicate fill is a no-op after restart.
        """
        self._tx()

        fill = self.db.execute('SELECT order_id,trade_date,quantity,notional,commission,stamp_duty FROM paper_fills WHERE id=?',(fill_id,)).fetchone()
        if fill is None:
            raise OwnershipError('authoritative fill missing')
        oid, day, quantity, notional, commission, stamp = fill
        date.fromisoformat(day)
        row = self.db.execute('SELECT account_id,manager,version,decision,side,symbol,quantity,reserved,status,contract FROM fm_orders WHERE order_id=?',(oid,)).fetchone()
        already = self.db.execute('SELECT 1 FROM fm_fills WHERE fill_id=?',(fill_id,)).fetchone()
        if row is None or row[8] != ('filled' if already else 'reserved') or row[6] != quantity:
            raise OwnershipError('missing reservation or unsupported partial fill')
        account, manager, version, decision, side, symbol, _, reserved, _, contract = row
        if manager == 'legacy' and (side!='SELL' or json.loads(contract)!=self.legacy_contract(account,symbol)):
            raise OwnershipError('legacy fill frozen contract mismatch')
        identity = self.reservation(oid)
        self._validate_order(oid, identity, ('filled',))
        if already:
            if not self.reconcile(account)['consistent']:
                raise OwnershipError('duplicate replay detected inconsistent ledger')
            return False
        baseline = self.db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(account,)).fetchone()
        if baseline is None or fill_id in {f['id'] for f in json.loads(baseline[0])['fills']}:
            raise OwnershipError('historical fills cannot acquire new-manager ownership')
        amount, fees = minor(notional), minor(commission) + minor(stamp)
        risk = self.db.execute('SELECT risk FROM fm_orders WHERE order_id=?',(oid,)).fetchone()[0]
        if amount <= 0 or fees < 0:
            raise OwnershipError('invalid fill economics')
        allocations = []
        if side == 'BUY':
            if amount > risk or amount + fees > reserved:
                raise OwnershipError('fill exceeds fee-inclusive reservation')
            delta = -amount-fees
        else:
            if quantity > (self.legacy_available(account,symbol,day) if manager == 'legacy' else self.available_quantity(account,manager,symbol,day)):
                raise OwnershipError('sell exceeds own T+1 lots')
            from aquant.cn_exit_batches import validate
            explicit = validate(self.db,oid,day) if manager != 'legacy' else None
            left = quantity if manager != 'legacy' else 0
            if explicit:allocations=explicit;left=0
            for lot, remaining in ([] if manager == 'legacy' or explicit else self.db.execute('SELECT fill_id,remaining FROM fm_lots WHERE account_id=? AND manager=? AND symbol=? AND bought<? AND remaining>0 ORDER BY bought,fill_id',(account,manager,symbol,day)).fetchall()):
                used = min(left,remaining)
                allocations.append([lot,used])
                left -= used
                if not left:
                    break
            delta = amount-fees
        # All validation above precedes mutation; caller still owns atomic rollback.
        if side == 'BUY':
            self.db.execute('INSERT INTO fm_lots VALUES(?,?,?,?,?,?,?,?,?)',(fill_id,account,manager,symbol,day,quantity,quantity,(amount+fees)/quantity,contract))
        for lot, used in allocations:
            self.db.execute('UPDATE fm_lots SET remaining=remaining-? WHERE fill_id=?',(used,lot))
        if manager != 'legacy':
            self.db.execute('UPDATE fm_cash SET cash=cash+? WHERE account_id=? AND manager=?',(delta,account,manager))
        self.db.execute('INSERT INTO fm_fills VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(fill_id,oid,account,manager,version,decision,side,symbol,quantity,amount,fees,json.dumps(allocations)))
        self.db.execute("UPDATE fm_orders SET status='filled',reserved=0,risk=0 WHERE order_id=?",(oid,))
        from aquant.cn_manager_capacity import shared_enabled
        if manager in MANAGERS and shared_enabled(account):self.recall_idle_cash(account,f'fill:{fill_id}',(manager,))
        return True

    def reconcile(self, account):
        """Exact baseline plus known post-switch flows; unknown flows fail closed."""
        base = self.db.execute('SELECT inventory,cash FROM fm_baseline WHERE account_id=?',(account,)).fetchone()
        if base is None:
            return {'consistent':False, 'errors':['missing immutable baseline']}
        inventory, initial_cash = json.loads(base[0]), Decimal(base[1])
        current = self.migration_inventory(account)
        baseline_fills = {f['id']:f for f in inventory['fills']}
        fills = {f['id']:f for f in current['fills']}
        orders = {o['id']:o for o in current['orders']}
        errors=[]
        for fid, old in baseline_fills.items():
            if fills.get(fid) != old:
                errors.append('historical fill changed: '+str(fid))
        for old in inventory['orders']:
            now=orders.get(old['id'])
            if now is None or any(now[k]!=old[k] for k in ('account_id','side','symbol','quantity')):
                errors.append('historical order identity changed: '+str(old['id']))
        columns=('fill_id','order_id','account_id','manager','version','decision','side','symbol','quantity','notional','fees','allocations')
        projected=[dict(zip(columns,r)) for r in self.db.execute('SELECT * FROM fm_fills WHERE account_id=?',(account,))]
        projected_ids={f['fill_id'] for f in projected}
        unknown=set(fills)-set(baseline_fills)-projected_ids
        if unknown:
            errors.append('unknown post-initialization fills: '+str(sorted(unknown)))
        if projected_ids & set(baseline_fills):
            errors.append('historical fills incorrectly projected')
        share=self.db.execute('SELECT share FROM fm_allocation WHERE account_id=?',(account,)).fetchone()[0]
        expected_managers={m:share for m in MANAGERS}
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='fm_treasury_transfers'").fetchone():
            for source,destination,amount in self.db.execute('SELECT source,destination,amount FROM fm_treasury_transfers WHERE account_id=?',(account,)):
                if source in expected_managers:expected_managers[source]-=amount
                if destination in expected_managers:expected_managers[destination]+=amount
        expected_positions={p['symbol']:p['quantity'] for p in inventory['positions']}
        expected_lots={}
        expected_cash=initial_cash
        rounded_delta=0
        for p in projected:
            f=fills.get(p['fill_id'])
            o=orders.get(p['order_id'])
            if f is None or o is None:
                errors.append('projected fill/order missing')
                continue
            try:
                self._validate_order(p['order_id'],p,('filled',))
            except OwnershipError:
                errors.append('projected order mutated')
            amount=minor(f['notional']); fees=minor(f['commission'])+minor(f['stamp_duty'])
            if (f['order_id'],f['quantity'],amount,fees)!=(p['order_id'],p['quantity'],p['notional'],p['fees']):
                errors.append('projected fill economics mutated')
            if p['manager']=='legacy' and (p['side']!='SELL' or json.loads(self.reservation(p['order_id'])['contract'])!=self.legacy_contract(account,p['symbol'])):
                errors.append('legacy frozen contract mismatch')
            raw_amount=Decimal(str(f['notional']))
            raw_fees=Decimal(str(f['commission']))+Decimal(str(f['stamp_duty']))
            sign=1 if p['side']=='BUY' else -1
            delta=-sign*amount-fees
            expected_cash+=-sign*raw_amount-raw_fees
            rounded_delta+=delta
            if p['manager'] != 'legacy':
                expected_managers[p['manager']]+=delta
            expected_positions[p['symbol']]=expected_positions.get(p['symbol'],0)+sign*p['quantity']
            reservation=self.reservation(p['order_id'])
            if reservation is None or any(reservation[k]!=p[k] for k in ('account_id','manager','version','decision','side','symbol','quantity')) or reservation['status']!='filled':
                errors.append('ownership identity mismatch')
            if sign==1:
                expected_lots[p['fill_id']]=p['quantity']
                lot=self.db.execute('SELECT account_id,manager,symbol,bought,quantity,unit_cost,contract FROM fm_lots WHERE fill_id=?',(p['fill_id'],)).fetchone()
                expected=(account,p['manager'],p['symbol'],f['trade_date'],p['quantity'],(amount+fees)/p['quantity'],reservation['contract'] if reservation else None)
                if lot is None or tuple(lot)!=expected:
                    errors.append('buy lot identity/cost/contract mismatch')
        for p in projected:
            if p['side']=='SELL' and p['manager'] != 'legacy':
                from aquant.cn_exit_batches import reconcile_selection
                try:errors.extend(reconcile_selection(self.db,p))
                except OwnershipError as exc:errors.append(str(exc))
                allocations=json.loads(p['allocations'])
                if sum(q for _,q in allocations)!=p['quantity']:
                    errors.append('sell allocation quantity mismatch')
                for lot,qty in allocations:
                    source=next((b for b in projected if b['fill_id']==lot and b['side']=='BUY'),None)
                    if source is None or source['manager']!=p['manager'] or source['symbol']!=p['symbol'] or fills[lot]['trade_date']>=fills[p['fill_id']]['trade_date']:
                        errors.append('sell allocation ownership/T+1 mismatch')
                    if lot not in expected_lots or qty<=0:
                        errors.append('invalid sell allocation lot')
                    expected_lots[lot]=expected_lots.get(lot,0)-qty
        actual_lots=dict(self.db.execute('SELECT fill_id,remaining FROM fm_lots WHERE account_id=?',(account,)))
        if actual_lots!=expected_lots or any(q<0 for q in expected_lots.values()):
            errors.append('lot remaining set mismatch')
        actual_positions={p['symbol']:p['quantity'] for p in current['positions'] if p['quantity']}
        if actual_positions!={s:q for s,q in expected_positions.items() if q}:
            errors.append('authoritative position quantity mismatch')
        cash=Decimal(str(self.db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0]))
        if abs(cash-expected_cash)>Decimal('0.0000001'):
            errors.append('authoritative cash flow mismatch')
        managers=dict(self.db.execute('SELECT manager,cash FROM fm_cash WHERE account_id=?',(account,)))
        if managers!=expected_managers:
            errors.append('manager cash flow mismatch')
        owned=dict(self.db.execute('SELECT symbol,sum(remaining) FROM fm_lots WHERE account_id=? GROUP BY symbol',(account,)))
        legacy={s:actual_positions.get(s,0)-owned.get(s,0) for s in actual_positions.keys()|owned.keys()}
        owned_fees=sum(p['fees'] for p in projected if p['manager']!='legacy')
        legacy_fees=sum(minor(f['commission'])+minor(f['stamp_duty']) for f in baseline_fills.values())+sum(p['fees'] for p in projected if p['manager']=='legacy')
        # Explain subfen projection quantization; never absorb unexplained flows.
        rounding=expected_cash-initial_cash-Decimal(rounded_delta)/100
        return dict(consistent=not errors,errors=errors,owned_quantities=owned,legacy_quantities=legacy,manager_cash=managers,public_legacy_cash=minor(cash)-sum(managers.values()),owned_fees=owned_fees,legacy_fees=legacy_fees,rounding_residual_yuan=str(rounding),floating_residual_yuan=str(cash-expected_cash))

    def _validate_order(self, order_id, ownership, statuses):
        row=self.db.execute('SELECT account_id,side,symbol,quantity,status FROM paper_orders WHERE id=?',(order_id,)).fetchone()
        if row is None or (row[0],str(row[1]).upper(),row[2],row[3])!=(ownership['account_id'],ownership['side'],ownership['symbol'],ownership['quantity']) or row[4] not in statuses:
            raise OwnershipError('authoritative order identity/status changed')
        columns={r[1] for r in self.db.execute('PRAGMA table_info(paper_orders)')}
        if {'manager_id','decision_id','strategy_version'}.issubset(columns) and ownership['manager']!='legacy':
            tags=self.db.execute('SELECT manager_id,decision_id,strategy_version FROM paper_orders WHERE id=?',(order_id,)).fetchone()
            if tuple(tags)!=(ownership['manager'],ownership['decision'],ownership['version']):
                raise OwnershipError('authoritative manager/version/decision identity changed')


    def reservation(self, order_id):
        row = self.db.execute('SELECT account_id,manager,version,decision,side,symbol,quantity,reserved,risk,status,contract FROM fm_orders WHERE order_id=?',(order_id,)).fetchone()
        if row is None:
            return None
        return dict(zip(('account_id','manager','version','decision','side','symbol','quantity','cash_minor','risk_minor','status','contract'),row))

    def validate_sell(self, order_id, trade_date):
        """Preflight inside BEGIN IMMEDIATE before core sell changes any rows."""
        self._tx()
        row = self.reservation(order_id)
        if row is None or row['status'] != 'reserved' or row['side'] != 'SELL':
            raise OwnershipError('missing sell ownership reservation')
        self._validate_order(order_id,row,('planned','pending'))
        available = self.legacy_available(row['account_id'],row['symbol'],trade_date) if row['manager']=='legacy' else self.available_quantity(row['account_id'],row['manager'],row['symbol'],trade_date)
        held = self.db.execute("SELECT coalesce(sum(quantity),0) FROM fm_orders WHERE account_id=? AND manager=? AND symbol=? AND side='SELL' AND status='reserved' AND order_id!=?", (row['account_id'],row['manager'],row['symbol'],order_id)).fetchone()[0]
        if row['quantity'] + held > available:
            raise OwnershipError('sell exceeds own T+1 lots')
        return row

    def migration_inventory(self, account):
        """Read-only historical provenance inventory. Unproved lots stay legacy.
        A strategy_name on an aggregate position is not proof of individual lots.
        Order metadata is returned as evidence, never synthesized into ownership.
        No historical cash, fees, fills or positions are rewritten.
        """
        def records(sql):
            cursor=self.db.execute(sql,(account,))
            names=[column[0] for column in cursor.description]
            return [dict(zip(names,row)) for row in cursor.fetchall()]
        return dict(account_id=account,positions=records('SELECT * FROM paper_positions WHERE account_id=?'),orders=records('SELECT * FROM paper_orders WHERE account_id=?'),fills=records('SELECT f.* FROM paper_fills f JOIN paper_orders o ON f.order_id=o.id WHERE o.account_id=?'),ownership_policy='unproven remains legacy; historical labels are provenance only')


    def initialize_remaining(self, account, reserve_minor=1_000_000, gross_cap_minor=None):
        """Cutover once, after quotes refresh and old pending quarantine, all in one tx."""
        self._tx()
        old=self.db.execute('SELECT authorized,reserve,gross_cap FROM fm_allocation WHERE account_id=?',(account,)).fetchone()
        if old:
            return tuple(old)
        cash=minor(self.db.execute('SELECT cash FROM paper_accounts WHERE id=?',(account,)).fetchone()[0])
        gross=minor(self.db.execute('SELECT coalesce(sum(quantity*last_price),0) FROM paper_positions WHERE account_id=?',(account,)).fetchone()[0])
        if type(reserve_minor) is not int or reserve_minor < 1_000_000 or cash < reserve_minor:
            raise OwnershipError('minimum public reserve unavailable')
        cap=(cash+gross)*40//100 if gross_cap_minor is None else gross_cap_minor
        if type(cap) is not int or cap < 0 or cap > (cash+gross)*40//100:
            raise OwnershipError('gross cap exceeds 40 percent')
        pending=self.db.execute("SELECT count(*) FROM paper_orders WHERE account_id=? AND status IN ('planned','pending')",(account,)).fetchone()[0]
        if pending:
            raise OwnershipError('quarantine old pending before allocation')
        authorized=reserve_minor+min(cash-reserve_minor,max(0,cap-gross))
        self.initialize(account,authorized,reserve_minor,cap)
        return authorized,reserve_minor,cap

    def legacy_contract(self, account, symbol):
        base=self.db.execute('SELECT inventory FROM fm_baseline WHERE account_id=?',(account,)).fetchone()
        if not base:
            raise OwnershipError('missing baseline')
        for position in json.loads(base[0])['positions']:
            if position['symbol']==symbol:
                return dict(position)
        raise OwnershipError('no frozen legacy position')

    def legacy_available(self, account, symbol, trade_date):
        date.fromisoformat(trade_date)
        p=self.legacy_contract(account,symbol)
        original=p['quantity'] if p.get('opened_trade_date','9999-12-31') < trade_date else p.get('available_quantity',0)
        sold=self.db.execute("SELECT coalesce(sum(quantity),0) FROM fm_fills WHERE account_id=? AND manager='legacy' AND symbol=?",(account,symbol)).fetchone()[0]
        return max(0,original-sold)

    def reserve_legacy_exit(self, order_id, contract):
        """Only explicit frozen-contract legacy sells. No manager receives proceeds."""
        self._tx()
        order=self.db.execute('SELECT account_id,side,symbol,quantity,status FROM paper_orders WHERE id=?',(order_id,)).fetchone()
        if not order or order[1].upper()!='SELL' or order[4] not in ('planned','pending') or order[3]<=0:
            raise OwnershipError('legacy exit must be a pending sell')
        account,_,symbol,quantity,_=order
        frozen=self.legacy_contract(account,symbol)
        if contract != frozen:
            raise OwnershipError('legacy exit contract differs from immutable baseline')
        encoded=json.dumps(contract,sort_keys=True,separators=(',',':'))
        values=(order_id,account,'legacy','frozen-legacy',str(order_id),'SELL',symbol,quantity,0,0,'reserved',encoded)
        old=self.db.execute('SELECT * FROM fm_orders WHERE order_id=?',(order_id,)).fetchone()
        if old:
            if tuple(old)!=values:
                raise OwnershipError('legacy exit replay conflicts')
            return
        self.db.execute('INSERT INTO fm_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',values)
