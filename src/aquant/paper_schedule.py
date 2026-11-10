"""Server-side opening trigger; reuse the existing paper router and ledger."""
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import wraps
from pathlib import Path
import hashlib,json,os,sys

CN=ZoneInfo('Asia/Shanghai')

def enabled(name):
    return os.getenv(name,'false').lower() in {'true','1','yes'}

def serialized_paper_run(function):
    """Serialize timer and resident-worker paths for the same paper account."""
    @wraps(function)
    def locked(*args,**kwargs):
        import fcntl
        name=kwargs.get('account_name_override') or os.getenv('AQUANT_PAPER_ACCOUNT','system-paper-v1')
        folder=Path(os.getenv('AQUANT_PAPER_LOCK_DIR','data/paper-run-locks'))
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/(hashlib.sha256(name.encode()).hexdigest()+'.lock')).open('a') as handle:
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return {'status':'in_progress','mode':'paper_only'}
            try:return function(*args,**kwargs)
            finally:fcntl.flock(handle,fcntl.LOCK_UN)
    return locked

def run_scheduled(now=None,calendar_fetcher=None,run_account=None):
    current=(now or datetime.now(CN)).astimezone(CN)
    result={'date':current.date().isoformat(),'checked_at':current.isoformat(),'mode':'paper_only'}
    if not (9,31)<=(current.hour,current.minute)<(10,0):
        return {**result,'status':'outside_opening_window'}
    if calendar_fetcher is None:
        from aquant.data.providers import ThsFinancialApiProvider
        calendar_fetcher=ThsFinancialApiProvider(timeout=10).trading_days
    try:days=set(calendar_fetcher())
    except Exception:return {**result,'status':'calendar_unavailable'}
    if current.date() not in days:return {**result,'status':'non_trading_day'}
    if not enabled('AQUANT_PAPER_ENABLED'):return {**result,'status':'disabled'}
    if run_account is None:
        from aquant.research.worker import run_paper_trading_if_due
        run_account=run_paper_trading_if_due
    names=[os.getenv('AQUANT_PAPER_ACCOUNT','system-paper-router-v2')]
    if enabled('AQUANT_PAPER_TARGET_ENABLED'):names.append('system-paper-target-scenario-2026q3')
    accounts=[]
    for name in dict.fromkeys(names):
        try:
            value=run_account(now=current,account_name_override=name) or {}
            opening=value.get('opening_execution') or {}
            accounts.append({'account':name,'status':value.get('status','unavailable'),
                             'opening_status':opening.get('status'),
                             'filled':opening.get('filled',0),'rejected':opening.get('rejected',0)})
        except Exception as error:
            accounts.append({'account':name,'status':'failed','error_type':type(error).__name__})
    failures={'failed','opening_execution_failed','trading_calendar_unavailable','dynamic_universe_unavailable'}
    status='failed' if any(x['status'] in failures or x['opening_status'] in failures for x in accounts) else 'completed'
    return {**result,'status':status,'accounts':accounts}

if __name__=='__main__':
    result=run_scheduled()
    print(json.dumps(result,ensure_ascii=False))
    sys.exit(1 if result['status'] in {'failed','calendar_unavailable'} else 0)
