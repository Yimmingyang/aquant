"""Research-only weekly reports, background queue, and authenticated routes."""
import argparse
import json
import os
import statistics
import threading
import time
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from aquant.cn_repair_review_store import ReviewStore, canonical, checked_week, decode_cursor, digest, dt, encode_cursor, now, week_for
from aquant.cn_repair_review_data import ExistingData, readonly
from aquant.cn_repair_review_metrics import evaluate_observation


def grouped_events(events, week):
    groups = defaultdict(list)
    for e in events:
        groups[e['opportunity_id']].append(e)
    output=[]
    for opportunity, records in groups.items():
        current=[e for e in records if e['week']==week]
        if not current:continue
        # A replay must never win over a contemporaneous event in statistics.
        live=[e for e in records if e['source_class']=='live_recommendation']
        population=live or records
        qualified=[e for e in population if e['kind']=='qualified']
        first=min(qualified or population,key=lambda e:(e['known_at'],e['id']))
        chosen=dict(first)
        chosen['kind']='qualified' if qualified else 'technical_watch'
        chosen['occurrence_dates']=sorted({dt(r['known_at']).date().isoformat() if r['source_class']=='live_recommendation' else r['signal_date'] for r in current})
        chosen['signal_dates']=sorted({r['signal_date'] for r in current})
        chosen['followup_evidence']=[dict(f,post_selection=True) for r in records if r['id']!=first['id'] and r['known_at']>=first['known_at'] for f in r.get('evidence_refs',[]) if f.get('positive') is False]
        chosen['occurrence_ids']=[r['id'] for r in current]
        chosen['original_record_count']=len({r.get('original_record_id') or r['id'] for r in current})
        chosen['revision_count']=len(current)
        chosen['new_opportunity']=bool(live and first['week']==week and qualified)
        chosen['continuation']=bool(live and first['week']<week and qualified)
        chosen['latest_state']=max(current,key=lambda e:(e['known_at'],e['id']))['kind']
        output.append(chosen)
    return sorted(output,key=lambda e:(e['known_at'],e['symbol'],e['id']))


def summary_sections(items):
    complete=[r for r in items if r['kind']=='qualified' and r['observation']['windows']['20']['status']=='complete']
    reliable=[r for r in complete if r['source_class']=='live_recommendation']
    def section(title,text,rows=(),window='20'):
        return dict(title=title,text=text,event_ids=[r['id'] for r in rows],window=window,evidence_refs=[r['id'] for r in rows])
    sections=[section('当周选了什么',f"留存{len(items)}组日期/机会记录；研究合格{sum(r['kind']=='qualified' for r in items)}组。正式可靠且20日完整{len(reliable)}组；历史覆盖快照不充当当时真实推荐。",items[:5])]
    if not complete:
        sections.append(section('原预期后来怎样','尚无完整20日观察结果，不能给趋势有效、准确率提升或收益改善结论。5/10日结果只用于对应窗口，不择优代替20日。'))
    else:
        ranked=sorted(complete,key=lambda r:r['observation']['windows']['20'].get('excess_return') if r['observation']['windows']['20'].get('excess_return') is not None else -999)
        good=ranked[-3:];bad=ranked[:3]
        sections += [section('相对较强案例','按固定D20沪深300超额排序；这是观察价格表现，不能等同可实现成交收益。',good),section('较弱案例与反例','相同D20口径的较弱案例全部保留；触发原失效后反弹的仍保留失效状态。',bad)]
    # Finite, predeclared diagnostic group, no outcome-driven threshold search.
    groups=[]
    for label,predicate in [('20日相对强度≥2%',lambda x:x>=.02),('20日相对强度<2%',lambda x:x<.02)]:
        rows=[r for r in reliable if isinstance((r.get('features') or {}).get('relative_strength_20'),(int,float)) and predicate(r['features']['relative_strength_20'])]
        values=[r['observation']['windows']['20'].get('excess_return') for r in rows]
        values=[v for v in values if v is not None]
        groups.append(dict(definition=label,count=len(rows),weeks=len({r['week'] for r in rows}),median_excess=statistics.median(values) if values else None,supporting_ids=[r['id'] for r in rows if (r['observation']['windows']['20'].get('excess_return') or 0)>0][:3],counterexample_ids=[r['id'] for r in rows if (r['observation']['windows']['20'].get('excess_return') or 0)<=0][:3],missing_fraction=sum(not isinstance((r.get('features') or {}).get('relative_strength_20'),(int,float)) for r in reliable)/len(reliable) if reliable else None))
    sections.append(section('下一步准备验证什么','只对已冻结特征提出有限单条件收紧实验；先积累至少8个成熟可靠研究周，再登记未来验证与影子区间。不同组的差异是相关观察，不是因果解释。',reliable[:3]))
    return sections,groups


def cohort_from_reports(store):
    result={}
    for entry in store.reports():
        r=store.report(entry['week'],entry['id'])
        for item in r.get('items',[]):
            if item['source_class']!='live_recommendation' or item['kind']!='qualified':continue
            if item['opportunity_id'] in result:continue
            obs=item['observation'];w=obs['windows']['20']
            result[item['opportunity_id']]=dict(opportunity_id=item['opportunity_id'],symbol=item['symbol'],industry=item.get('industry'),week=item['week'],known_at=item['known_at'],outcome_known_at=r['cutoff'] if w['status']=='complete' else None,source_class=item['source_class'],strategy_version=item.get('baseline_version') or item.get('strategy_version'),features=item.get('features') or {},observation=obs)
    return list(result.values())


def related_trades(event,trades,cutoff):
    eligible=[t for t in trades if t.get('date','9999')<=cutoff[:10] and t.get('symbol')==event['symbol'] and (not t.get('filled_at') or dt(t['filled_at']+'+00:00' if len(t['filled_at'])==19 and 'T' in t['filled_at'] else t['filled_at'])<=dt(cutoff))]
    keys={event['opportunity_id'],event.get('underlying_opportunity_id')}-{None}
    buys=[t for t in eligible if str(t.get('side','')).upper()=='BUY' and ((t.get('opportunity_id') and t['opportunity_id'] in keys) or (event.get('execution_decision_id') and t.get('decision_id')==event['execution_decision_id']))]
    lots={str(t.get('lot_id') or t['id']) for t in buys}
    linked=list(buys)
    for t in eligible:
        if str(t.get('side','')).upper()!='SELL':continue
        allocations=t.get('allocations') or []
        if allocations and all(str(lot) in lots for lot,_ in allocations):linked.append(t)
    return sorted(linked,key=lambda t:(t.get('date',''),str(t['id'])))


def create_report(store,adapter,week,cutoff,progress=None,evolution=None):
    all_events=store.events(cutoff);selected=grouped_events(all_events,week)
    calendar=adapter.calendar(cutoff);benchmark=adapter.rows('000300.SH',cutoff)
    benchmark_id=store.save_input(dict(kind='benchmark',rows=benchmark));calendar_id=store.save_input(dict(kind='calendar',proof=calendar))
    items=[];inputs=[];trades=adapter.trades()
    for index,event in enumerate(selected):
        if progress:progress(index,len(selected))
        rows=adapter.rows(event['symbol'],cutoff)
        if progress:progress(index,len(selected))
        calculation_event=dict(event,evidence_refs=list(event.get('evidence_refs') or [])+event.get('followup_evidence',[]))
        observation=evaluate_observation(calculation_event,rows,benchmark,calendar,cutoff)
        stock_id=store.save_input(dict(kind='stock',symbol=event['symbol'],rows=rows))
        observation_id=store.save_observation(event['id'],dict(observation,inputs=dict(stock_snapshot_id=stock_id,benchmark_snapshot_id=benchmark_id,calendar_snapshot_id=calendar_id)))
        symbol_trades=related_trades(event,trades,cutoff)
        item=dict(event,observation=observation,observation_id=observation_id,actually_traded=any(str(t.get('side','')).upper()=='BUY' for t in symbol_trades),trade_count=len(symbol_trades),linked_trades=symbol_trades,trade_attribution='已按原机会与经理批次关联' if symbol_trades else '没有可靠机会或决策关联，不按同股历史成交推断')
        items.append(item);inputs.append([event['id'],digest(event),observation_id])
        if progress:progress(index+1,len(selected))
    end=(dt(week+'T00:00:00+08:00')+timedelta(days=7)).date().isoformat()
    week_trades=[t for t in trades if week<=t['date']<end]
    qualified=[e for e in items if e['kind']=='qualified']
    counts=dict(new_opportunities=sum(r['new_opportunity'] for r in items),continuations=sum(r['continuation'] for r in items),original_records=sum(r['original_record_count'] for r in items),legacy_records=sum(r['source_class']!='live_recommendation' for r in items),research_qualified=len(qualified),technical_watch=sum(r['kind']=='technical_watch' for r in items),unique_symbols=len({r['symbol'] for r in items}),actual_trades=len(week_trades))
    for n in ('5','10','20'):counts['mature_'+n]=sum(r['observation']['windows'][n]['status']=='complete' for r in qualified)
    counts['missing_data']=sum(bool(r['observation'].get('gaps')) or any(v['status']=='insufficient_data' for v in r['observation']['windows'].values()) for r in items)
    sections,diagnostics=summary_sections(items)
    gaps=sorted({gap for r in items for gap in r.get('gaps',[])})
    if not calendar.get('complete'):gaps.append('交易日历不可用，观察不计为成功或失败')
    if not benchmark:gaps.append('沪深300同期完整行情缺失，超额暂不可计算')
    if not counts['mature_20']:gaps.append('当前没有完整20日观察样本，生产规则不会因此升级')
    actual_dates=sorted({e['signal_date'] for e in selected})
    current=dt(now());ongoing=week_for(current.isoformat())==week and (current.weekday()<5 or current.weekday()==5 and current.hour<10)
    generated=dict(week=week,cutoff=cutoff,ongoing=ongoing,status='partial' if counts['missing_data'] or not calendar.get('complete') else 'in_progress' if ongoing else 'published',summary=dict(counts=counts,sections=sections,generation_method='结构化数据与固定诊断规则；未调用额外模型',statistical_scope='正式可靠机会与旧快照分别展示；股票和同周样本相关，不视为独立实验',trading_dates=actual_dates),items=items,diagnostics=diagnostics,experiments=[],gaps=gaps,trades=week_trades,calendar_fingerprint=digest(calendar),strategy_versions=sorted({r.get('strategy_version') or 'unrecorded' for r in items}),input_hash=digest([inputs,calendar,trades]),data_mode='frozen_events_and_post_selection_observation',same_theme_status='尚无可核验的历史同题材成分与收益，不用同行业替代',shared_five_day_notice='原共享研究五日预期使用原收盘参考；本报告D1开盘观察独立计算，不混合成功率。')
    if evolution:
        generated['experiments']=evolution.state().get('experiments',[])
    return store.save_report(generated)


def report_page(store,week,report_id=None,date=None,kind='qualified',cursor='',limit=100,strategy_version=None):
    if kind not in ('qualified','technical_watch','traded'):raise ValueError('记录类别无效')
    if not 1<=int(limit)<=100:raise ValueError('每页最多100条')
    if date and (week_for(date)!=week or len(date)!=10):raise ValueError('日期必须属于所选周')
    report=store.report(week,report_id)
    if not report:
        return dict(week=week,status='not_generated',summary=dict(counts={}),items=[],total=0,next_cursor=None,gaps=['尚未生成该周报告，请启动后台生成'],versions=store.reports(week))
    rows=[r for r in report['items'] if (r['kind']==kind if kind!='traded' else r['actually_traded']) and (not date or date in r.get('occurrence_dates',[])) and (not strategy_version or r.get('strategy_version')==strategy_version)]
    start=decode_cursor(cursor,report['report_id']);limit=int(limit)
    if start>len(rows):raise ValueError('分页位置超出报告记录')
    page=dict(report,items=rows[start:start+limit],total=len(rows),next_cursor=encode_cursor(report['report_id'],start+limit) if start+limit<len(rows) else None,versions=[dict(x,report_id=x['id'],label=x['cutoff']) for x in store.reports(week)])
    # Selected list counts are explicit; frozen report summary always full report.
    page['filtered_count']=len(rows);page['summary']['scope']='整份报告的全量概览；下方列表按日期、版本和类别筛选'
    return page


def detail(store,event_id,report_id):
    with store.connect() as db:row=db.execute('SELECT payload FROM rr_reports WHERE id=?',(report_id,)).fetchone()
    if not row:raise ValueError('复盘报告不存在')
    report=json.loads(row[0]);item=next((r for r in report['items'] if r['id']==event_id),None)
    if not item:
        linked=next((r for r in report.get('case_links',[]) if r.get('event_id')==event_id and r.get('report_id')!=report_id),None)
        if linked:return detail(store,event_id,linked['report_id'])
        raise ValueError('股票记录不属于当前报告')
    return dict(event={k:v for k,v in item.items() if k not in ('observation',)},observation=item['observation'],trades=item.get('linked_trades',[]),limitations=item.get('gaps',[])+['观察涨跌幅不是账户收益；同题材历史基准尚未核验'])


def sync_sources(store,adapter):
    from aquant.cn_repair_events import flush_outbox
    count=adapter.import_history(store)
    for path in (adapter.discovery,adapter.main):
        if not path.exists():continue
        import sqlite3
        db=sqlite3.connect(str(path),timeout=5)
        try:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='rr_source_outbox'").fetchone():count+=flush_outbox(db,store)
        finally:db.close()
    return count


def advance_evolution(evolution,cohort,stamp,artifact_dir,heartbeat=None):
    from aquant.cn_repair_evolution import study_readiness
    if heartbeat:heartbeat('proposal')
    proposal=evolution.propose(week_for(stamp),cohort,stamp)
    # Only fully elapsed study weeks may be frozen; keep every event from a
    # week together, including risk/data gaps so difficult cases are not dropped.
    byweek=defaultdict(list)
    for r in cohort:byweek[r['week']].append(r)
    mature=[]
    for week,records in byweek.items():
        if all((r.get('observation',{}).get('windows',{}).get('20',{}).get('endpoint') or '9999')<stamp[:10] and r.get('observation',{}).get('windows',{}).get('20',{}).get('status')!='not_due' for r in records):mature.extend(records)
    state=evolution.state()
    for e in state.get('experiments',[]):
        if heartbeat:heartbeat('experiment:'+e['id'])
        stage=e['status']
        if stage=='proposed':evolution.freeze(e['id'],mature,stamp)
        elif stage in ('frozen','shadow'):
            key='validation' if stage=='frozen' else 'shadow'
            records=[r for r in cohort if r['week'] in e.get(key+'_weeks',[])]
            evolution.validate(e['id'],records,stamp,stage=key)
        elif stage=='shadow_passed':
            from aquant.cn_repair_compatibility import run_compatibility
            path=Path(artifact_dir)/('compatibility-'+e['id']+'.json')
            try:
                run_compatibility(e['id'],e['policy']['hash'],path,progress=(lambda name:heartbeat(name)) if heartbeat else None)
                if heartbeat:heartbeat('record_compatibility')
                evolution.record_compatibility(e['id'],path,now())
                if heartbeat:heartbeat('activate')
                evolution.activate(e['id'],now())
            except InterruptedError:raise
            except Exception as exc:
                ReviewStore(evolution.path if hasattr(evolution,'path') else None).health('evolution_compatibility_failed',dict(experiment=e['id'],error=type(exc).__name__,message=str(exc)[:200]))
        elif stage=='active':
            records=[r for r in cohort if r['known_at']>e['activated_at']]
            evolution.validate(e['id'],records,stamp,stage='monitor')
    return dict(proposal=proposal,readiness=study_readiness(cohort,stamp),state=evolution.state())


def finalize_evolution_report(store,report,progression):
    state=progression['state'];experiments=[];case_links=[];refs={}
    for old in store.reports():
        if old['cutoff']>report['cutoff']:continue
        snapshot=store.report(old['week'],old['id'])
        for item in snapshot.get('items',[]):refs.setdefault(item['opportunity_id'],dict(event_id=item['id'],report_id=old['id'],week=old['week']))
    for e in state.get('experiments',[]):
        related=[a for a in state.get('reports',[]) if a.get('subject')==e['id']]
        last=related[-1].get('payload',{}) if related else {}
        links=[refs[x] for x in e.get('evidence_ids',[]) if x in refs][:8]
        case_links.extend(links)
        blocks=last.get('blocks',[])
        text=dict(原新过滤差异=e.get('policy'),原生对照版本=e.get('previous_policy'),研究区间及数量=e.get('study_report'),验证周=e.get('validation_weeks'),验证结果=e.get('validation_report'),影子周=e.get('shadow_weeks'),影子结果=e.get('shadow_report'),激活时间=e.get('activated_at'),生效日线边界=e.get('effective_after_signal_date'),回滚时间=e.get('rolled_back_at'),回滚原因=e.get('rollback_reason'),候选覆盖代价=e.get('expected_cost'),限制=e.get('limitations'),全部尝试=related)
        experiments.append(dict(e,blockers=blocks,case_event_ids=[r['event_id'] for r in links],report=json.dumps(text,ensure_ascii=False,indent=2)))
    revised=dict(report,experiments=experiments,case_links=case_links,evolution_readiness=progression['readiness'],revision_reason='补齐实际实验推进状态；不改变本报告观察截止和价格口径')
    revised['input_hash']=digest([report['input_hash'],experiments,case_links,progression['readiness']])
    return store.save_report(revised)


def run_one(store=None,adapter=None):
    store=store or ReviewStore();adapter=adapter or ExistingData(allow_network=True)
    job=store.claim()
    if not job:return None
    started=time.monotonic()
    try:
        def checkpoint(**fields):
            if store.job(job['id'])['status']=='cancelled':raise InterruptedError('用户取消；已保存结果仍保留')
            result=store.update_job(job['id'],job['owner'],**fields)
            if result['status']=='cancelled':raise InterruptedError('用户取消；已保存结果仍保留')
        checkpoint()
        sync_sources(store,adapter)
        checkpoint()
        def progress(done,total):checkpoint(processed=done,total=total)
        from aquant.cn_repair_evolution import EvolutionStore
        evolution=EvolutionStore(store.path)
        source=adapter
        if hasattr(adapter,'snapshot'):
            selected=grouped_events(store.events(now()),job['week'])
            source=adapter.snapshot([e['symbol'] for e in selected],job['cutoff'])
            checkpoint(requested_cutoff=job['cutoff'],cutoff=source.cutoff)
        checkpoint()
        report=create_report(store,source,job['week'],getattr(source,'cutoff',job['cutoff']),progress,evolution)
        checkpoint()
        cohort=cohort_from_reports(store)
        proposal=advance_evolution(evolution,cohort,now(),store.path.parent/'repair-upgrade-artifacts',lambda name:checkpoint(compatibility_suite=name))
        checkpoint()
        refreshed=finalize_evolution_report(store,report,proposal)
        report=refreshed
        store.update_job(job['id'],job['owner'],status='partial' if report['status']=='partial' else 'completed',report_id=report['report_id'],elapsed_ms=round((time.monotonic()-started)*1000,2),event_count=len(report['items']),evolution=proposal)
    except InterruptedError:
        store.update_job(job['id'],job['owner'],status='cancelled')
    except Exception as exc:
        store.health('weekly_report_failed',dict(job_id=job['id'],error=type(exc).__name__,message=str(exc)[:300]))
        store.update_job(job['id'],job['owner'],status='retry' if job['attempts']<3 else 'failed',error=type(exc).__name__+':'+str(exc)[:300],elapsed_ms=round((time.monotonic()-started)*1000,2))
    return store.job(job['id'])


_worker_lock=threading.Lock()
def start_worker():
    def work():
        if not _worker_lock.acquire(False):return
        try:
            for _ in range(3):
                if run_one() is None:break
        finally:_worker_lock.release()
    threading.Thread(target=work,daemon=True,name='repair-weekly-research').start()


def request(method,path,body=None,query=None):
    store=ReviewStore();query=query or {};body=body or {}
    arg=lambda k: (query.get(k) or [''])[0]
    suffix=path.rsplit('/',1)[-1]
    if method=='GET' and suffix=='weeks':
        reports=store.reports();by={}
        for r in reports:
            if r['week'] in by:continue
            snapshot=store.report(r['week'],r['id'])
            by[r['week']]=dict(week=r['week'],label=r['week']+' 至 '+(dt(r['week']+'T00:00:00+08:00')+timedelta(days=6)).date().isoformat(),report_id=r['id'],cutoff=r['cutoff'],status='in_progress' if snapshot.get('ongoing') else snapshot.get('status','published'))
        with store.connect() as db:
            for r in db.execute('SELECT DISTINCT week FROM rr_events ORDER BY week DESC'):by.setdefault(r[0],dict(week=r[0],label=r[0],status='not_generated'))
        current=week_for(now());by.setdefault(current,dict(week=current,label=current,status='in_progress'))
        return dict(items=sorted(by.values(),key=lambda r:r['week'],reverse=True),current_week=current)
    if method=='GET' and suffix=='report':
        return report_page(store,checked_week(arg('week')),arg('report_id') or None,arg('date') or None,arg('kind') or 'qualified',arg('cursor'),int(arg('limit') or 100),arg('strategy_version') or None)
    if method=='GET' and suffix=='detail':return detail(store,arg('event_id'),arg('report_id'))
    if method=='GET' and suffix=='jobs':return store.job(arg('id'))
    if method=='POST' and path.endswith('/jobs/cancel'):return store.cancel(str(body.get('id') or ''))
    if method=='POST' and suffix=='jobs':
        week=checked_week(str(body.get('week') or week_for(now())))
        # A minute-stable observation cutoff makes repeated clicks idempotent;
        # all data fingerprints additionally determine immutable report identity.
        cutoff=dt(now()).replace(second=0,microsecond=0).isoformat()
        pending=store.enqueue(week,cutoff);start_worker();return pending
    if method=='GET' and suffix=='evolution':
        from aquant.cn_repair_evolution import EvolutionStore
        state=EvolutionStore(store.path).state()
        from aquant.cn_repair_evolution import study_readiness
        state['readiness']=study_readiness(cohort_from_reports(store),now());state['version']=(state.get('policy') or {}).get('version')
        labels={'study_requires_8_mature_weeks':'至少需要8个有可靠事件且20日结果完整的研究周','each_group_requires_20_opportunities':'原规则与候选规则各需至少20个完整机会','each_group_requires_3_historical_industries':'原规则与候选规则各需覆盖至少3个当时已核验行业'}
        state['gaps']=[labels.get(x,x) for x in state['readiness']['blocks']];state['gaps'].insert(0,'当前成熟可靠研究周：'+str(state['readiness']['mature_week_count'])+'；尚不具备生产升级证据' if not state['readiness']['ready'] else '研究积累门槛已满足；仍须未来验证、影子和执行兼容核验');return state
    raise ValueError('未知复盘接口')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--scheduled',action='store_true');parser.add_argument('--run-queue',action='store_true');args=parser.parse_args()
    store=ReviewStore();adapter=ExistingData(allow_network=True)
    sync_sources(store,adapter)
    if args.scheduled:
        cutoff=now();weeks={week_for(cutoff)}|{r['week'] for r in store.events()}
        for week in sorted(weeks):store.enqueue(week,cutoff)
    outcomes=[]
    for _ in range(3 if args.run_queue else 100):
        result=run_one(store,adapter)
        if result is None:break
        outcomes.append(dict(id=result['id'],week=result['week'],status=result['status']))
    state=dict(checked_at=now(),tasks=outcomes,failed=any(x['status']=='failed' for x in outcomes),economic_writes=False)
    status=store.path.parent/'cn-repair-weekly-status.json';temp=status.with_suffix('.tmp');temp.write_text(canonical(state));temp.replace(status)
    print(canonical(state))
    if state['failed']:raise SystemExit(1)


if __name__=='__main__':main()
