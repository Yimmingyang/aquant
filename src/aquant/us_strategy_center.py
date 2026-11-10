"""Read-only US research rules. No orders, model calls, portfolio writes or backtests.

Scores are disclosed condition pass fractions, never estimated win probabilities.
Daily bars end before today's NY session. Intraday rules require completed, fresh,
contiguous source bars; exact OR15 additionally requires verified bar boundaries.
"""
from __future__ import annotations
import math
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY = ZoneInfo('America/New_York')
SPECS = [
 ('supply_bottleneck','供给瓶颈与盈利传导','基本面研究','event',['E1','E2','I','V'],'瓶颈→供需→议价权→利润→估值，逐项提供带日期的证据','瓶颈解除、利润传导失败或估值不再支持'),
 ('trend_momentum','趋势动量与 MACD','趋势','1D',['EMA20','EMA50','MACD12/26/9','RSI14'],'收盘>EMA20>EMA50，DIF>DEA且DIF>0','收盘跌破EMA50或趋势失效'),
 ('opening_range','开盘区间突破 OR15','日内','1m',['OR15','volume'],'已完成09:30–09:45区间，随后突破区间上沿','跌回区间或盘口/覆盖失效'),
 ('vwap_pullback','VWAP 回踩与失守','日内','1m',['sample VWAP','ATR14'],'前根收盘≤采样VWAP，本根收盘重新站上采样VWAP','跌回VWAP下方；不足全日覆盖不声称全天VWAP'),
 ('boll_squeeze','布林挤压与突破','波动','1D',['BOLL20/2σ','volume ratio'],'前一根带宽<10%，本根突破前一根上轨且量比≥1.2','突破失败或跌回中轨'),
 ('support_reversion','支撑与均值回归观察','逆势观察','1D',['RSI14 Wilder','ATR14','prior low20'],'RSI<35且接近前20根支撑位，需价格止跌确认','跌破支撑；RSI超买不直接做空'),
 ('relative_strength','相对 QQQ / SMH 强弱','相对强弱','1D',['20-session aligned returns'],'相同交易日区间收益同时跑赢QQQ与SMH','相对收益转负或基准日期不匹配'),
]
THEMES={'QQQ':'基准','SMH':'基准','NVDA':'半导体','AMD':'半导体','AVGO':'半导体','TSM':'半导体','MU':'存储','SNDK':'存储','WDC':'存储','STX':'存储','MRVL':'光通信','COHR':'光通信','LITE':'光通信','RKLB':'航天','ASTS':'航天','COIN':'加密相关权益','MSTR':'加密相关权益','PLTR':'AI','META':'AI','MSFT':'AI','SOXL':'半导体','SOXS':'半导体','RKLZ':'航天','SNDQ':'存储'}
LEVERAGED={'SOXL','SOXS','RKLZ','SNDQ'}

def us_strategy_catalog():
    return {'market':'us','paperOnly':True,'strategies':[{'id':k,'name':n,'family':f,'timeframe':t,'indicators':i,'entry_rules':[e],'exit_rules':[x],'execution_support':'research_signal','evidence_scope':'真实价格规则研究；证据标签仅为输入声明，不等于来源核验','sources':['existing US paper policy','personal-investment-research methodology' if k=='supply_bottleneck' else 'explicit deterministic US technical rules']} for k,n,f,t,i,e,x in SPECS],
      'targets':[{'symbol':s,'theme':t,'leveraged':s in LEVERAGED,'risk_note':'现有配置研究池；杠杆/反向产品单独核验，不据此自动下单' if s in LEVERAGED else '现有配置研究池，不是买入推荐'} for s,t in THEMES.items()],
      'skill':{'capabilities':['供给瓶颈与价值链研究框架','证据/推断/待验证区分','盈利传导与反证条件','与真实技术信号并列研究'], 'limitations':['技能包是研究方法，不自带行情、新闻抓取、模型训练或交易执行','UZI与Nautilus未接入本模块','技术信号未自动写入Runner或纸面账户'], 'automatic_external_research':False}}

def _symbol(value):
    s=str(value).strip().upper()
    if s.startswith('US.'): s=s[3:]
    if not re.fullmatch(r'[A-Z][A-Z0-9-]{0,10}(?:\.[A-Z]{1,2})?',s) or s.endswith(('.SZ','.SH','.BJ')):
        raise ValueError('仅支持美股代码，例如 NVDA 或 US.NVDA')
    return s

def normalize_us_symbol(value):
    """Public validator; validates syntax/market, not exchange listing existence."""
    return _symbol(value)

def _num(v):
    if isinstance(v,bool): return None
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError): return None

def _time(v):
    t=datetime.fromisoformat(str(v).replace('Z','+00:00'))
    return t.replace(tzinfo=NY) if t.tzinfo is None else t

def _rows(raw):
    if raw is None: return []
    return raw.to_dict('records') if hasattr(raw,'to_dict') else list(raw)

def _daily(raw,now):
    out={}; excluded=0; invalid=0
    for r in _rows(raw):
        try:
            # Daily provider dates are session labels, not UTC instants.
            d=_time(r.get('trade_date',r.get('date',r.get('time_key')))).date()
            if d>=now.astimezone(NY).date(): excluded+=1; continue
            b={k:_num(r.get(k)) for k in ['open','high','low','close','volume']}
            if any(v is None for v in b.values()) or min(b['open'],b['low'],b['close'])<=0 or b['volume']<0 or not b['low']<=min(b['open'],b['close'])<=max(b['open'],b['close'])<=b['high']: invalid+=1; continue
            if d.isoformat() in out: invalid+=1; continue
            out[d.isoformat()]={'date':d.isoformat(),**b}
        except (ValueError,TypeError,AttributeError): invalid+=1
    return [out[k] for k in sorted(out)],excluded,invalid

def _ema(values,n):
    out=[]; e=None
    for v in values:
        e=v if e is None else e+(2/(n+1))*(v-e)
        out.append(e)
    return out

def _wilder(values,n):
    if len(values)<n:return None
    avg=sum(values[:n])/n
    for v in values[n:]:avg=(avg*(n-1)+v)/n
    return avg

def _technicals(b):
    result={k:None for k in ['close','ema20','ema50','rsi14','atr14','macd_dif','macd_dea','macd_hist','boll_mid','boll_upper','boll_lower','boll_bandwidth','volume_ratio','support20','resistance20','vwap','relative_20d_QQQ','relative_20d_SMH']}
    result.update(rsi_method='Wilder14',macd_method='EMA12-EMA26; DEA=EMA9(DIF); histogram=2*(DIF-DEA)',macd_cross=None)
    if not b:return result
    c=[r['close'] for r in b]; result['close']=c[-1]
    if len(c)>=20:
        mid=sum(c[-20:])/20; sd=math.sqrt(sum((x-mid)**2 for x in c[-20:])/20)
        result.update(ema20=_ema(c,20)[-1],boll_mid=mid,boll_upper=mid+2*sd,boll_lower=mid-2*sd,boll_bandwidth=4*sd/mid)
    if len(c)>=50:result['ema50']=_ema(c,50)[-1]
    if len(c)>=15:
        delta=[c[i]-c[i-1] for i in range(1,len(c))]
        gain=_wilder([max(x,0) for x in delta],14); loss=_wilder([max(-x,0) for x in delta],14)
        rsi=50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
        tr=[max(b[i]['high']-b[i]['low'],abs(b[i]['high']-c[i-1]),abs(b[i]['low']-c[i-1])) for i in range(1,len(c))]
        result.update(rsi14=rsi,atr14=_wilder(tr,14))
    if len(c)>=60:
        dif=[x-y for x,y in zip(_ema(c,12),_ema(c,26))]; dea=_ema(dif,9)
        result.update(macd_dif=dif[-1],macd_dea=dea[-1],macd_hist=2*(dif[-1]-dea[-1]),macd_cross='bullish' if dif[-2]<=dea[-2] and dif[-1]>dea[-1] else 'bearish' if dif[-2]>=dea[-2] and dif[-1]<dea[-1] else 'none')
    if len(b)>=21:
        avg=sum(r['volume'] for r in b[-21:-1])/20
        result.update(volume_ratio=b[-1]['volume']/avg if avg>0 else None,support20=min(r['low'] for r in b[-21:-1]),resistance20=max(r['high'] for r in b[-21:-1]))
    return result

def _minutes(raw,now,boundary):
    out=[]; gaps=[]
    for r in _rows(raw):
        try:
            t=_time(r.get('date',r.get('time_key'))).astimezone(NY)
            if t.date()!=now.astimezone(NY).date() or not '09:30'<=t.strftime('%H:%M')<'16:00' or t>now-timedelta(minutes=1):continue
            vals={k:_num(r.get(k)) for k in ['open','high','low','close','volume','turnover']}
            if any(v is None or v<0 for v in vals.values()) or min(vals['open'],vals['close'],vals['low'])<=0 or not vals['low']<=min(vals['open'],vals['close'])<=max(vals['open'],vals['close'])<=vals['high']:gaps.append('invalid_minute_values');continue
            if vals['volume']>0 and vals['turnover']<=0:gaps.append('minute_turnover_unavailable');continue
            out.append({'date':t.isoformat(),**vals})
        except (ValueError,TypeError,AttributeError):gaps.append('invalid_minute_schema')
    out.sort(key=lambda x:x['date'])
    if len(out)<20:gaps.append('insufficient_completed_minute_bars')
    if out:
        times=[_time(r['date']) for r in out]
        if any(t.second or t.microsecond for t in times):gaps.append('minute_labels_not_aligned')
        if times[0].strftime('%H:%M') not in ('09:30','09:31'):gaps.append('incomplete_session_coverage')
        if (now-times[-1]).total_seconds()>120:gaps.append('stale_completed_minute_bars')
        if any((times[i]-times[i-1]).total_seconds()!=60 for i in range(1,len(times))):gaps.append('minute_gaps_or_duplicates')
        if sum(r['volume'] for r in out)<=0:gaps.append('zero_minute_volume')
    return out,list(dict.fromkeys(gaps))

def analyze_us_symbol(symbol,daily_rows,*,minute_rows=None,benchmark_rows=None,research_evidence=None,now=None,source='Futu OpenD',stale=False,minute_boundary='unverified',expected_daily_session=None):
    symbol=_symbol(symbol); now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:raise ValueError('now 必须包含时区')
    bars,excluded,invalid=_daily(daily_rows,now); ind=_technicals(bars)
    daily_gaps=[]
    expected=(now.astimezone(NY)-timedelta(days=1)).date()
    while expected.weekday()>=5:expected-=timedelta(days=1)
    if expected_daily_session is not None:
        expected=datetime.fromisoformat(str(expected_daily_session)).date()
        if expected>=now.astimezone(NY).date():raise ValueError('expected_daily_session 必须早于纽约当前日')
    if bars and bars[-1]['date']!=expected.isoformat():daily_gaps.append('latest_completed_daily_session_missing')
    if len(bars)<60:daily_gaps.append('insufficient_daily_warmup_60')
    if invalid:daily_gaps.append('invalid_or_duplicate_daily_rows')
    if expected_daily_session is None and bars and (now.astimezone(NY).date()-datetime.fromisoformat(bars[-1]['date']).date()).days>4:daily_gaps.append('stale_daily_series')
    if stale:daily_gaps.append('source_cached_stale')
    minutes,minute_gaps=_minutes(minute_rows,now,minute_boundary)
    if stale:minute_gaps.append('source_cached_stale')
    if not minute_gaps:
        ind['vwap']=sum(r['turnover'] for r in minutes)/sum(r['volume'] for r in minutes)
    for bm in ['QQQ','SMH']:
        bb,_,bad=_daily((benchmark_rows or {}).get(bm),now)
        index={r['date']:r for r in bb}
        if len(bars)>=21 and not bad and all(r['date'] in index for r in bars[-21:]):
            start,end=bars[-21],bars[-1]
            ind['relative_20d_'+bm]=(end['close']/start['close']-1)-(index[end['date']]['close']/index[start['date']]['close']-1)
    signals=[]
    def add(key,conditions,gaps,invalidation,watch=False):
        name=next(s[1] for s in SPECS if s[0]==key)
        missing=list(dict.fromkeys(gaps)); passed=sum(bool(c['passed']) for c in conditions)
        status='unavailable' if missing else 'triggered' if conditions and passed==len(conditions) else 'watch' if watch or passed else 'inactive'
        signals.append({'id':key,'name':name,'status':status,'reason':'数据/证据不足，不能判断' if missing else f'公开规则通过 {passed}/{len(conditions)}；仅研究信号', 'conditions':conditions,'invalidation':invalidation,'observed':{c['label']:c['value'] for c in conditions},'asof':bars[-1]['date'] if key not in ('vwap_pullback','opening_range') and bars else minutes[-1]['date'] if minutes else None,'data_gaps':missing,'score':None if missing or not conditions else round(passed/len(conditions)*100,2),'score_kind':'rule_pass_fraction_not_probability','execution_support':'research_signal'})
    def cond(label,value,threshold,passed):return {'label':label,'value':value,'threshold':threshold,'passed':bool(passed)}
    # Evidence importer tags do not establish authenticity or validate investment claims.
    add('supply_bottleneck',[],['dated_source_evidence_and_profit_bridge_required'],'瓶颈解除或盈利传导证据被推翻')
    evidence=[]
    for e in (research_evidence or [])[:50]:
        if isinstance(e,dict) and e.get('label') in ('E1','E2','I','V'):
            evidence.append({k:e.get(k) for k in ('label','title','url','published_at','claim')})
    signals[-1]['evidence']={'items':evidence,'verification':'importer_declared_not_verified','count':len(evidence)}
    ready=not daily_gaps
    add('trend_momentum',[cond('收盘>EMA20>EMA50',ind['close'],'close>EMA20>EMA50',ready and ind['close']>ind['ema20']>ind['ema50']),cond('DIF>DEA且DIF>0',ind['macd_dif'],'DIF>DEA and DIF>0',ready and ind['macd_dif']>ind['macd_dea'] and ind['macd_dif']>0)],daily_gaps,'跌破EMA50；金叉仅在真实跨越时标注')
    or_gaps=list(minute_gaps)
    if minute_boundary not in ('start','end'):or_gaps.append('minute_boundary_unverified')
    opening=[r for r in minutes if ('09:30'<=_time(r['date']).strftime('%H:%M')<'09:45' if minute_boundary=='start' else '09:30'<_time(r['date']).strftime('%H:%M')<='09:45')]
    later=[r for r in minutes if _time(r['date']).strftime('%H:%M')>('09:44' if minute_boundary=='start' else '09:45')]
    if len(opening)!=15 or not later:or_gaps.append('complete_OR15_and_post_range_bar_required')
    upper=max((r['high'] for r in opening),default=None)
    add('opening_range',[cond('突破OR15上沿',later[-1]['close'] if later else None,upper,bool(later and upper and later[-1]['close']>upper))],or_gaps,'跌回开盘区间；源数据覆盖或盘口失效')
    v=ind['vwap']
    previous_volume=sum(r['volume'] for r in minutes[:-1])
    previous_vwap=sum(r['turnover'] for r in minutes[:-1])/previous_volume if v is not None and previous_volume>0 else None
    add('vwap_pullback',[cond('收盘重新站上采样VWAP',minutes[-1]['close'] if minutes else None,v,previous_vwap is not None and minutes[-2]['close']<=previous_vwap and minutes[-1]['close']>v)],minute_gaps,'跌回采样VWAP；该值不是完整全天VWAP')
    previous=_technicals(bars[:-1]); close=ind['close']
    add('boll_squeeze',[cond('前根带宽<10%',previous['boll_bandwidth'],0.1,ready and previous['boll_bandwidth'] is not None and previous['boll_bandwidth']<0.1),cond('突破前根上轨',close,previous['boll_upper'],ready and close>previous['boll_upper']),cond('量比≥1.2',ind['volume_ratio'],1.2,ready and ind['volume_ratio'] is not None and ind['volume_ratio']>=1.2)],daily_gaps+(['volume_baseline_unavailable'] if ind['volume_ratio'] is None else []),'跌回BOLL中轨或突破失败')
    near=ready and ind['support20'] is not None and abs(close-ind['support20'])<=ind['atr14']
    add('support_reversion',[cond('RSI<35',ind['rsi14'],35,ready and ind['rsi14']<35),cond('距前20根支撑≤ATR',close,ind['support20'],near),cond('本根收盘高于前根',close,bars[-2]['close'] if len(bars)>1 else None,ready and close>bars[-2]['close'])],daily_gaps,'跌破支撑；等待价格止跌确认，不自动做空',watch=near)
    rel_gaps=list(daily_gaps)
    if any(ind['relative_20d_'+b] is None for b in ['QQQ','SMH']):rel_gaps.append('date_aligned_QQQ_SMH_21_bars_required')
    add('relative_strength',[cond('20日跑赢'+b,ind['relative_20d_'+b],0,ind['relative_20d_'+b] is not None and ind['relative_20d_'+b]>0) for b in ['QQQ','SMH']],rel_gaps,'相对收益转负；共同区间或基准数据失效')
    def clean(v):
        if isinstance(v,float):return round(v,8) if math.isfinite(v) else None
        if isinstance(v,dict):return {k:clean(x) for k,x in v.items()}
        if isinstance(v,list):return [clean(x) for x in v]
        return v
    return clean({'symbol':symbol,'market':'us','paperOnly':True,'asof':now.isoformat(),'source':source,'execution_support':'research_signal','data_status':{'daily_bars':len(bars),'daily_input_bars':len(_rows(daily_rows)),'expected_daily_session':expected.isoformat(),'calendar_verification':'caller_declared_XNYS_session' if expected_daily_session else 'weekday_fallback_holidays_unverified','daily_asof':bars[-1]['date'] if bars else None,'excluded_current_or_future':excluded,'invalid_rows':invalid,'minute_input_bars':len(_rows(minute_rows)),'minute_bars':len(minutes),'minute_boundary':minute_boundary,'vwap_scope':'available_completed_minute_samples' if v is not None else 'unavailable','stale':bool(stale)},'indicators':ind,'signals':signals,'chart':bars[-90:],'data_gaps':list(dict.fromkeys(daily_gaps+minute_gaps)),'notice':'规则研究不调用模型、不下单；历史日线与分钟研究均不代替新鲜可执行盘口'})

def compare_us_symbols(analyses,strategy_ids=None):
    if not 1<=len(analyses)<=6:raise ValueError('请选择1–6只美股进行比较')
    ids=list(dict.fromkeys(strategy_ids or [s[0] for s in SPECS])); known={s[0] for s in SPECS}
    if not ids or any(k not in known for k in ids):raise ValueError('未知或非美股策略')
    items=[]
    for a in analyses:
        symbol=_symbol(a['symbol'])
        if a.get('market')!='us':raise ValueError('不能混入A股研究')
        selected=[s for s in a['signals'] if s['id'] in ids]
        available=[s for s in selected if s['status']!='unavailable' and s.get('score') is not None]
        items.append({'symbol':symbol,'asof':a.get('asof'),'signals':selected,'available_count':len(available),'unavailable_count':len(selected)-len(available),'score':round(sum(s['score'] for s in available)/len(available),2) if available else None,'score_kind':'equal_weight_rule_pass_fraction_not_probability','triggered':[s['id'] for s in selected if s['status']=='triggered'],'conflicts':['顺势与逆势研究条件并存，需单独确认'] if any(s['id']=='support_reversion' and s['status']=='triggered' for s in selected) and any(s['id']=='trend_momentum' and s['status']=='triggered' for s in selected) else []})
    return {'market':'us','paperOnly':True,'items':items,'strategy_ids':ids,'allocation':None,'notice':'研究比较，不修改自动纸面账户；相关技术因子有重叠，规则通过率不代表胜率或预期收益'}
