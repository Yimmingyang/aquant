"""Pinned, deterministic, paper-only skill adapter. No network or broker calls."""
from collections import defaultdict, deque
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3

import pandas as pd

from .vendor.stockaskill_momentum import MomentumFactor
from .vendor.stockaskill_low_vol import LowVolFactor
from .vendor.stockaskill_allocator import signal_weighted
from .vendor.ww_signals import compute_sma, compute_rsi, compute_atr, compute_bollinger, corrected_macd
from .vendor.ww_screener import _score_rsi, _score_ma_signal, _score_volume_ratio
from .vendor.ww_sentiment import score_trend
from .vendor.ww_review import analyze_trades, attribution_by_period

MANIFEST = json.loads(Path(__file__).with_name('sources.json').read_text(encoding='utf-8'))
for _name, _digest in MANIFEST['modules'].items():
    if hashlib.sha256(Path(__file__).with_name('vendor').joinpath(_name).read_bytes()).hexdigest() != _digest:
        raise ValueError('Vendored module integrity mismatch: '+_name)
ADAPTER_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
UNAVAILABLE = {key: 'No verified point-in-time input; excluded from decision' for key in ('value','quality','growth','size','fund_flow')}
RESEARCH_STRATEGIES = {'GitHub 动量因子':'momentum','GitHub 低波动因子':'low_vol','GitHub 量价技术评分':'technical','GitHub Skills 技术融合':'combined'}


def research_catalog():
    descriptions = {'momentum':'剔除最近一个月的六个月动量，结合 MA5/10/20/60 排列；至少 127 根完整日线。',
                    'low_vol':'最近 250 根日线的正向收益波动与最大单日下跌；低波动偏好不等于买入触发。',
                    'technical':'RSI、均线排列及前 20 日成交量基准的独立技术评分；包含修正的 EMA MACD 展示。',
                    'combined':'动量 50%、技术 30%、低波动 20%；不可用项排除并披露，自动纸面链仍要求原策略进场条件。'}
    return [{'name':name,'type':'A股 GitHub 技术研究','market':'cn','description':descriptions[key],
             'signals':['固定版本来源','逐项输入与评分','研究调用不下单']} for name,key in RESEARCH_STRATEGIES.items()]


def research_result(symbol, name, frame, cutoff, data_source):
    a=assess({symbol:frame},cutoff);r=a['candidates'][0]; key=RESEARCH_STRATEGIES[name]
    score=r['score'] if key=='combined' and r['eligible'] else r['components'].get(key)
    available=score is not None
    action='数据不足' if not available else '偏强观察' if score>=65 else '偏弱观察' if score<40 else '继续观察'
    f=r['features'];steps=[{'label':'已完成日线与数据校验','passed':r['eligible'],'value':len(frame),'rule':'OHLCV 完整、截止日一致、无重复日期；动量至少127根'}]
    for component,value in r['components'].items():
        steps.append({'label':{'momentum':'动量因子','technical':'量价技术','low_vol':'低波动因子'}[component], 'passed':bool(value>=65),'value':round(float(value),2),'rule':'0–100 相对规则分，65 为偏强观察阈值；不是收益概率'})
    if f:
        steps.extend([{'label':'均线结构','passed':f['ma_signal']=='bullish','value':f['ma_signal'],'rule':'MA5 > MA20 > MA60'},
                      {'label':'量能确认','passed':f['volume_ratio']>=1.2,'value':round(f['volume_ratio'],3),'rule':'当日量 / 前20日均量 ≥ 1.2'},
                      {'label':'MACD 动能','passed':f['macd_hist']>0,'value':round(f['macd_hist'],6),'rule':'EMA(12,26,9) 柱线 > 0；展示项，不另加权'}])
    dates=pd.to_datetime(frame.trade_date,errors='coerce');known=frame.loc[dates.dt.date<=pd.Timestamp(cutoff).date()].copy()
    known=known.sort_values('trade_date').tail(90)
    chart=[{'date':str(pd.Timestamp(x.trade_date).date()),'close':float(x.close)} for x in known.itertuples() if math.isfinite(float(x.close))]
    return {'symbol':symbol,'strategy':name,'action':action,'reason': '；'.join(r['reasons']), 'score':score,'score_available':available,
            'data_as_of':str(cutoff),'data_source':data_source,'engine':'deterministic_rules','mode':'research_only',
            'logic_steps':steps,'components':r['components'],'features':f,'unavailable':r['unavailable'],'sources':a['sources'],
            'input_hash':a['input_hash'],'adapter_hash':a['adapter_hash'],'price_chart':chart,'target_weight_cap':r['target_weight'],
            'combination_weights':{'momentum':.5,'technical':.3,'low_vol':.2},'overlap_notice':'融合策略已含各子因子；同时选择会重复计权，分数为规则判断而非预测胜率'}


def assess(frames, as_of, max_position=.1, max_exposure=.8, max_holdings=10):
    cutoff = pd.Timestamp(as_of).date()
    if not (0 <= max_position <= 1 and 0 <= max_exposure <= 1 and max_holdings >= 0):
        raise ValueError('Invalid authoritative risk limits')
    candidates, inputs = [], []
    for symbol, original in sorted(frames.items()):
        row = dict(symbol=symbol, eligible=False, score=0., target_weight=0., components={}, features={}, unavailable=dict(UNAVAILABLE), reasons=[])
        candidates.append(row)
        try:
            if original.attrs.get('skill_input_error'):
                raise ValueError(original.attrs['skill_input_error'])
            required = ['trade_date','open','high','low','close','volume']
            if any(c not in original for c in required):
                raise ValueError('missing OHLCV columns')
            f = original[required].copy().reset_index(drop=True)
            dates = pd.to_datetime(f.trade_date, errors='raise').dt.date
            f = f.loc[dates <= cutoff].copy()
            f['trade_date'] = dates.loc[f.index]
            f = f.sort_values('trade_date').tail(300)
            if f.empty or f.trade_date.iloc[-1] != cutoff or f.trade_date.duplicated().any():
                raise ValueError('stale, missing or duplicate dates')
            numbers = f[required[1:]].apply(pd.to_numeric, errors='raise')
            if not all(math.isfinite(float(v)) for v in numbers.to_numpy().flat):
                raise ValueError('non-finite OHLCV')
            if (numbers[['open','high','low','close']] <= 0).any().any() or (numbers.volume < 0).any():
                raise ValueError('invalid prices or volume')
            if ((numbers.high < numbers[['open','close','low']].max(axis=1)) | (numbers.low > numbers[['open','close','high']].min(axis=1))).any():
                raise ValueError('inconsistent OHLC')
            f[required[1:]] = numbers
            inputs.append({'symbol':symbol,'bars':[[str(d), *[float(v) for v in vals]] for d,*vals in f.itertuples(index=False,name=None)]})
            if len(f) < 127:
                raise ValueError('momentum needs 127 completed bars')
            p = f.close.tolist(); newest = f.iloc[::-1].to_dict('records')
            ma5,ma20,ma60 = [compute_sma(p,n) for n in (5,20,60)]
            rsi = compute_rsi(p); dif,dea,hist = corrected_macd(p)
            volume_base = float(f.volume.iloc[-21:-1].mean())
            if volume_base <= 0:
                raise ValueError('no observed volume baseline')
            vr = float(f.volume.iloc[-1])/volume_base
            ma_signal = 'bullish' if ma5 > ma20 > ma60 else 'bearish' if ma5 < ma20 < ma60 else 'neutral'
            technical = (_score_rsi(rsi)+_score_ma_signal(ma_signal)+_score_volume_ratio(vr))/3
            components = {'momentum':float(100*MomentumFactor().compute({},newest)),'technical':float(technical)}
            if len(f) >= 250:
                components['low_vol'] = float(100*LowVolFactor().compute({},newest))
            else:
                row['unavailable']['low_vol'] = 'Needs 250 completed bars'
            weights = {'momentum':.5,'technical':.3,'low_vol':.2}
            score = sum(weights[k]*v for k,v in components.items())/sum(weights[k] for k in components)
            row.update(eligible=True, score=round(score,6), components=components,
                       features={'rsi':rsi,'macd_hist':hist,'macd_dif':dif,'macd_dea':dea,'ma5':ma5,'ma20':ma20,'ma60':ma60,'ma_signal':ma_signal,'volume_ratio':vr,
                                 'atr':compute_atr(f.high.tolist(),f.low.tolist(),p),'bollinger':compute_bollinger(p), 'change_pct':100*(p[-1]/p[-2]-1),'above_ma20':p[-1]>ma20},
                       reasons=['Observed technical inputs only; native entry conditions and risk engine remain authoritative'])
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            row['reasons'] = [str(exc)]
    eligible = [r for r in candidates if r['eligible']]
    budget = max_exposure
    cohort = {'scope':'validated_selected_basket','count':len(eligible),'full_market_sentiment':False,'unavailable':['news','market-wide breadth','limit-up/down counts']}
    if eligible:
        changes = [r['features']['change_pct'] for r in eligible]
        trend_input = {'change_pct':sum(changes)/len(changes),'avg_change':sum(changes)/len(changes),'above_ma20':sum(r['features']['above_ma20'] for r in eligible)/len(eligible)}
        score,maximum,detail = score_trend(trend_input,trend_input)
        cohort.update(score=score,max_score=maximum,details=detail,inputs=trend_input)
        # Sampled basket only provides a conservative reduction, never a larger cap.
        if score < 8:
            budget *= .5
    selected = sorted(eligible,key=lambda r:(-r['score'],r['symbol']))[:int(max_holdings)]
    weights = signal_weighted([r['score'] for r in selected],min_weight=0,max_weight=1)
    for r,w in zip(selected,weights):
        r['target_weight'] = min(max_position,budget*w)
    digest = hashlib.sha256(json.dumps(inputs,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return {'as_of':str(cutoff),'engine':'deterministic_rules','adapter_version':MANIFEST['adapter_version'],'sources':MANIFEST['sources'],
            'module_hashes':MANIFEST['modules'],'adapter_hash':ADAPTER_HASH,'input_hash':digest,'candidates':candidates,'cohort_trend':cohort,'exposure_budget':budget,
            'risk_limits':{'max_position':max_position,'max_holdings':int(max_holdings)},
            'cash_weight':1-sum(r['target_weight'] for r in candidates),'financial_inputs_available':False}


def apply_to_signals(signals, frames, assessment, mode):
    if mode in ('off','shadow'):
        return signals
    if mode != 'active':
        raise ValueError('Unknown skill mode')
    rows = {r['symbol']:r for r in assessment['candidates']}
    result = []
    for symbol,frame,choice in signals:
        r = rows.get(symbol)
        if not r or not r['eligible']:
            continue
        c = dict(choice)
        c['score'] = round(.6*float(c['score'])+.4*r['score'],6)
        c['strategy_votes'] = list(c.get('strategy_votes',[]))+[
            {'strategy':'GitHub Skills 技术融合','score':r['score'],'source':MANIFEST['sources'],
             'reason':json.dumps(r['components'],ensure_ascii=False,sort_keys=True)}]
        c['reason'] = str(c['reason'])+'; github_skills='+MANIFEST['adapter_version']+'; cutoff='+assessment['as_of']+'; input_hash='+assessment['input_hash']
        result.append((symbol,frame,c))
    result.sort(key=lambda x:(-x[2]['score'],x[0]))
    result = result[:assessment['risk_limits']['max_holdings']]
    weights = signal_weighted([x[2]['score'] for x in result],min_weight=0,max_weight=1)
    for item,w in zip(result,weights):
        item[2]['skill_target_weight'] = min(assessment['risk_limits']['max_position'], assessment['exposure_budget']*w)
    return result


def record_assessment(path, account_id, as_of, mode, assessment):
    payload = json.dumps(assessment,ensure_ascii=False,allow_nan=False)
    with sqlite3.connect(path,timeout=30) as db:
        db.execute('CREATE TABLE IF NOT EXISTS github_skill_runs(id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL, as_of TEXT NOT NULL, mode TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL)')
        db.execute('INSERT INTO github_skill_runs(account_id,as_of,mode,created_at,payload) VALUES(?,?,?,?,?)',
                   (account_id,str(as_of),mode,datetime.now(timezone.utc).isoformat(),payload))


def closed_trade_review(path, account_id):
    inventory = defaultdict(deque); closed=[]; fees=0.; unmatched=0
    with sqlite3.connect(path,timeout=30) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute('SELECT o.symbol,o.side,o.strategy_name,f.id,f.trade_date,f.price,f.quantity,f.commission,f.stamp_duty FROM paper_orders o JOIN paper_fills f ON f.order_id=o.id WHERE o.account_id=? ORDER BY f.trade_date,f.id',(account_id,)).fetchall()
    for r in rows:
        qty=int(r['quantity']); fee=float(r['commission'])+float(r['stamp_duty']); fees+=fee
        if qty <= 0:continue
        if str(r['side']).lower()=='buy':
            inventory[r['symbol']].append([qty,float(r['price']),fee/qty,r['strategy_name']]);continue
        left=qty; pnl=0.; matched=0
        while left and inventory[r['symbol']]:
            lot=inventory[r['symbol']][0]; n=min(left,lot[0])
            pnl+=n*(float(r['price'])-lot[1]-lot[2]-fee/qty)
            left-=n;lot[0]-=n;matched+=n
            if not lot[0]:inventory[r['symbol']].popleft()
        unmatched+=left
        if matched and not left:
            d=date.fromisoformat(r['trade_date']);closed.append({'stock':r['symbol'],'direction':'sell','pnl':pnl,'year':d.year,'quarter':(d.month-1)//3+1,'year_month':d.strftime('%Y-%m'),'quantity':matched})
    return {'summary':analyze_trades(closed),'monthly':attribution_by_period(closed),'fees':round(fees,2),'unmatched_sell_quantity':unmatched,
            'scope':'closed FIFO sell episodes, net actual ledger fees','training_engine':'deterministic_rules; no LLM training claimed'}


def skill_status(path, account_id, mode):
    latest=None
    with sqlite3.connect(path,timeout=30) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='github_skill_runs'").fetchone():
            row=db.execute('SELECT created_at,mode,payload FROM github_skill_runs WHERE account_id=? ORDER BY id DESC LIMIT 1',(account_id,)).fetchone()
            if row:latest={'created_at':row[0],'mode':row[1],'assessment':json.loads(row[2])}
    return {'mode':mode,'engine':'deterministic_rules','sources':MANIFEST['sources'],'latest':latest,'review':closed_trade_review(path,account_id)}
