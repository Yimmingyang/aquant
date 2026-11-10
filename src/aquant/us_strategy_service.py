"""Read-only market-scoped orchestration; never touches either paper ledger."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
import copy,math,re,threading,time
from aquant.us_strategy_center import us_strategy_catalog,analyze_us_symbol,compare_us_symbols

NY=ZoneInfo('America/New_York')
def expected_session(now):
    try:
        import exchange_calendars as xc
        prior=(now.astimezone(NY).date()-timedelta(days=1)).isoformat()
        return xc.get_calendar('XNYS').date_to_session(prior,direction='previous').date().isoformat()
    except (ImportError,ValueError):return None
def is_regular_session(now):
    try:
        import exchange_calendars as xc
        calendar=xc.get_calendar('XNYS');day=now.astimezone(NY).date().isoformat()
        return (calendar.is_session(day)
                and calendar.session_open(day).to_pydatetime()<=now<calendar.session_close(day).to_pydatetime())
    except (ImportError,ValueError):return False
def us_symbol(value):
    value=str(value).strip().upper()
    if value.startswith('US.'):value=value[3:]
    if not re.fullmatch(r'[A-Z][A-Z0-9-]{0,10}(?:\.[A-Z]{1,2})?',value) or value.endswith(('.SZ','.SH','.HK','.BJ')):
        raise ValueError('请输入有效美股代码，例如 NVDA；美股页面不接受A股代码')
    return value

class USStrategyService:
    def __init__(self,daily_loader,minute_loader,clock=None):
        self.daily_loader=daily_loader;self.minute_loader=minute_loader
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.cache={};self.lock=threading.RLock();self.symbol_locks={}
    def _daily(self,symbol):
        day=self.clock().astimezone(NY).date().isoformat()
        key=(symbol,day)
        with self.lock:
            lock=self.symbol_locks.setdefault(symbol,threading.RLock())
        with lock:
            with self.lock:cached=self.cache.get(key)
            if cached and cached[0]>time.monotonic():return copy.deepcopy(cached[1])
            try:
                data=self.daily_loader(symbol)
                if not isinstance(data,dict) or data.get('isReal') is not True or not isinstance(data.get('bars'),list):raise ValueError()
                value={'rows':data['bars'],'source':data.get('dataSource','Futu OpenD'),'fetched_at':self.clock().isoformat()}
            except Exception:value={'rows':[],'source':'Futu OpenD','fetched_at':self.clock().isoformat()}
            with self.lock:
                if len(self.cache)>=128:self.cache.clear()
                self.cache[key]=(time.monotonic()+(300 if value['rows'] else 15),value)
            return copy.deepcopy(value)
    def analysis(self,symbol):
        symbol=us_symbol(symbol);now=self.clock()
        symbols=list(dict.fromkeys([symbol,'QQQ','SMH']))
        with ThreadPoolExecutor(max_workers=3) as pool:data=dict(zip(symbols,pool.map(self._daily,symbols)))
        daily=data[symbol];minute_rows=[];gaps=[]
        if not daily['rows']:gaps.append('daily_data_unavailable')
        if is_regular_session(now):
            try:
                minute=self.minute_loader(symbol)
                if minute.get('isReal') is not True or not isinstance(minute.get('bars'),list):raise ValueError()
                for raw in minute['bars'][-480:]:
                    row=dict(raw)
                    amount=raw.get('turnover',raw.get('amount'))
                    if isinstance(amount,(int,float)) and not isinstance(amount,bool) and math.isfinite(amount) and amount>0:row['turnover']=amount
                    minute_rows.append(row)
            except Exception:gaps.append('minute_data_unavailable')
        else:gaps.append('outside_regular_session_no_intraday_trigger')
        result=analyze_us_symbol(symbol,daily['rows'],minute_rows=minute_rows,benchmark_rows={s:data[s]['rows'] for s in ['QQQ','SMH']},now=now,source=daily['source'],stale=False,expected_daily_session=expected_session(now))
        result['request_meta']={'market':'us','generated_at':self.clock().isoformat(),'daily_fetched_at':daily['fetched_at'],'daily_cache_seconds':300,'intraday_cache_seconds':0,'data_gaps':gaps,'valuation_scope':'completed_daily_bars; current completed regular-session minutes only','source':daily['source']}
        return result
    def compare(self,symbols,strategy_ids=''):
        codes=list(dict.fromkeys(us_symbol(s) for s in str(symbols).split(',') if s.strip()))
        if not 1<=len(codes)<=6:raise ValueError('比较范围为1至6只美股')
        ids=list(dict.fromkeys(s.strip() for s in str(strategy_ids).split(',') if s.strip()))
        known={s['id'] for s in us_strategy_catalog()['strategies']}
        if set(ids)-known:raise ValueError('包含不属于美股策略中心的策略')
        with ThreadPoolExecutor(max_workers=3) as pool:analyses=list(pool.map(self.analysis,codes))
        return compare_us_symbols(analyses,strategy_ids=ids or None)
