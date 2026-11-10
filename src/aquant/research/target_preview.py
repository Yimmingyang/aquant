"""Observed intraday universe with completed-bar factors; never plans orders."""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import json
from aquant.paper_trading import PaperTradingStore,PaperTradingService
from aquant.data.providers import ThsFinancialApiProvider
from aquant.github_skills.adapter import assess,apply_to_signals,record_assessment
from aquant.research.worker import _dynamic_universe,_fetch


def run_preview():
    now=datetime.now(ZoneInfo('Asia/Shanghai'))
    store=PaperTradingStore();account=store.account('system-paper-target-scenario-2026q3')
    if account is None:raise RuntimeError('Selected paper account missing')
    provider=ThsFinancialApiProvider(timeout=20)
    days=[d for d in provider.trading_days() if d<now.date()]
    if not days:raise RuntimeError('Completed trading session unavailable')
    cutoff=days[-1]
    forced=set(store.positions(account.id))
    universe=_dynamic_universe(provider,target_date=now.date(),current=now,forced_symbols=forced)
    rows=[r for r in universe.rows if r.get('selected')]
    service=PaperTradingService(store,account_name=account.name)
    frames,failures=service._load_frames([r['symbol'] for r in rows],cutoff,_fetch)
    assessment=assess(frames,cutoff,service.config.max_position_pct,service.config.max_total_exposure,service.config.max_holdings)
    eligible={r['symbol'] for r in rows if r.get('eligible')}
    signals=[]
    for symbol,frame in frames.items():
        if symbol in eligible and symbol not in forced:
            choice=service._select_strategy(frame)
            if choice:signals.append((symbol,frame,choice))
    adapted=apply_to_signals(signals,frames,assessment,'active')
    assessment.update(phase='intraday_preview',captured_at=now.isoformat(),universe_as_of=str(now.date()),
                      metadata_source=universe.metadata_source,requested=len(rows),loaded=len(frames),failed=len(failures),
                      native_entry_allocations=[{'symbol':s,'score':c['score'],'strategy':c['strategy'],'target_weight':c['skill_target_weight']} for s,_,c in adapted],
                      orders_generated=False,execution_note='Preview only; current snapshot and completed-bar indicators; final signal after close, next available open fill')
    record_assessment(store.path,account.id,cutoff,'intraday_preview',assessment)
    # Current universe is observable at capture time; the closing pass refreshes it.
    payload=universe.payload();payload['rule_version']+='_intraday_preview';store.save_universe(account.id,payload)
    result={k:assessment[k] for k in ['phase','captured_at','as_of','requested','loaded','failed','native_entry_allocations','orders_generated']}
    Path('/tmp/target-preview-result.json').write_text(json.dumps(result,ensure_ascii=False))
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':run_preview()
