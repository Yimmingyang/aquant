"""Bounded public CN data readers. Vendor snapshots; no latency or Level2 SLA.

All source text is untrusted. Cache ownership belongs to the collector; suggested
TTL is metadata only and never replaces source_time or fetched_at.
"""
import json
import math
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

CN = timezone(timedelta(hours=8))
HOSTS = frozenset({'qt.gtimg.cn', 'push2.eastmoney.com', 'push2his.eastmoney.com', 'www.sse.com.cn',
                  'emweb.securities.eastmoney.com', 'www.cninfo.com.cn'})
INDEXES = frozenset({'000001.SH', '399001.SZ', '399006.SZ', '000300.SH'})
TIMEOUT = 6
MAX_BYTES = 1_000_000


def normalize_symbol(value):
    value = str(value).upper()
    if re.fullmatch(r'\d{6}', value):
        value += '.SH' if value.startswith(('6', '9')) else '.SZ' if value.startswith(('0', '3')) else '.BJ'
    if value in INDEXES:
        return value
    if re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH', value):
        return value
    if re.fullmatch(r'(?:00\d{4}|30\d{4})\.SZ', value):
        return value
    if re.fullmatch(r'(?:43\d{4}|83\d{4}|87\d{4}|92\d{4})\.BJ', value):
        return value
    raise ValueError('Expected a mainland stock symbol or supported explicit index symbol')


def _validate_url(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname not in HOSTS or p.username or p.password or p.port not in (None, 443):
        raise ValueError('Source URL outside allowlist')
    return url


class _Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl)
        if urlsplit(req.full_url).hostname != urlsplit(newurl).hostname:
            raise ValueError('Cross-host redirects prohibited')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _now():
    return datetime.now(timezone.utc)


def _get(url, *, text=False, encoding='utf-8'):
    _validate_url(url)
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.eastmoney.com/'})
    with build_opener(_Redirects()).open(req, timeout=TIMEOUT) as response:
        raw = response.read(MAX_BYTES + 1)
    fetched = _now().isoformat()
    if len(raw) > MAX_BYTES:
        raise ValueError('Source response exceeds size budget')
    decoded = raw.decode(encoding, errors='replace')
    return (decoded if text else json.loads(decoded)), fetched


def _number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _result(source, url, ttl, key='items'):
    return {'source': source, 'source_url': url, 'status': 'unavailable', key: [],
            'source_time': None, 'fetched_at': None, 'missing': [],
            'suggested_cache_ttl_seconds': ttl, 'latency_guarantee': None,
            'source_time_semantics': 'vendor_update_time', 'text_trusted': False}


def _failed(result, exc):
    # Exception strings can include credentials or upstream response bodies.
    result['fetched_at'] = _now().isoformat()
    result['missing'] = ['source_unavailable']
    result['error_type'] = type(exc).__name__
    return result


def _freshness(result, source_time):
    if not source_time:
        result['missing'].append('source_time')
        result['status'] = 'partial'
        return
    stamp = datetime.fromisoformat(source_time).astimezone(CN)
    now = _now().astimezone(CN)
    source_date = stamp.date()
    today = now.date()
    age = (now - stamp).total_seconds()
    result['source_age_seconds'] = round(age, 3)
    result['source_time'] = source_time
    result['trading_date'] = source_date.isoformat()
    result['calendar_verified'] = False
    minute = now.hour * 60 + now.minute
    in_session = today.weekday() < 5 and (570 <= minute <= 690 or 780 <= minute <= 900)
    result['session_state'] = 'scheduled_continuous_session_calendar_unverified' if in_session else 'paused_or_closed_snapshot'
    if age < -5:
        result['status'] = 'unavailable'
        result['missing'].append('future_source_time')
        return
    if source_date != today:
        result['status'] = 'stale'
        result['missing'].append('current_date_source_data')
        result['stale_reason'] = 'nontrading_weekend_snapshot' if today.weekday() >= 5 else 'source_date_differs_from_today_calendar_unverified'
    elif in_session and age > 180:
        result['status'] = 'stale'
        result['missing'].append('fresh_source_data')
        result['stale_reason'] = 'source_age_exceeds_180_seconds_during_scheduled_session'


def parse_tencent(text):
    items = []
    for exchange, code, body in re.findall(r'v_(sh|sz|bj)(\d{6})="([^"\n]*)"', text):
        fields = body.split('~')
        if len(fields) < 38:
            continue
        symbol = normalize_symbol(code + '.' + exchange.upper())
        try:
            stamp = datetime.strptime(fields[30], '%Y%m%d%H%M%S').replace(tzinfo=CN).isoformat()
        except ValueError:
            stamp = None
        index = symbol in INDEXES
        items.append({'symbol': symbol, 'name': fields[1], 'asset_type': 'index' if index else 'stock',
                      'last': _number(fields[3]), 'prev_close': _number(fields[4]),
                      'open': _number(fields[5]), 'high': _number(fields[33]), 'low': _number(fields[34]),
                      'pct_change': _number(fields[32]), 'change': _number(fields[31]),
                      'volume_raw': _number(fields[6]), 'volume_raw_unit': 'vendor_unspecified' if index else 'lot',
                      'volume_shares': None, 'amount_cny': None,
                      'price_unit': 'points' if index else 'CNY/share', 'source_time': stamp})
    return items


def fetch_quotes(symbols):
    symbols = list(symbols)
    if not 1 <= len(symbols) <= 60:
        raise ValueError('Quote batch must contain 1 to 60 symbols')
    symbols = list(dict.fromkeys(normalize_symbol(s) for s in symbols))
    codes = [s[-2:].lower() + s[:6] for s in symbols]
    url = 'https://qt.gtimg.cn/q=' + ','.join(codes)
    result = _result('tencent_public_quote', url, 15)
    try:
        text, result['fetched_at'] = _get(url, text=True, encoding='gb18030')
        result['items'] = [i for i in parse_tencent(text) if i['symbol'] in symbols]
        found = {i['symbol'] for i in result['items']}
        result['missing'] = [s for s in symbols if s not in found]
        result['status'] = 'ok' if len(found) == len(symbols) else 'partial' if found else 'unavailable'
        stamps = [i['source_time'] for i in result['items'] if i['source_time']]
        if found:
            _freshness(result, min(stamps) if stamps else None)
        for item in result['items']:
            item_state = {'status': 'ok', 'missing': []}
            _freshness(item_state, item['source_time'])
            item['freshness_status'] = item_state['status']
            item['source_age_seconds'] = item_state.get('source_age_seconds')
            if 'future_source_time' in item_state['missing']:
                result['status'] = 'unavailable'
                if 'future_source_time' not in result['missing']:
                    result['missing'].append('future_source_time')
        if any(i['source_time'] is None for i in result['items']):
            result['missing'].append('item_source_time')
            if result['status'] == 'ok': result['status'] = 'partial'
        return result
    except Exception as exc:
        return _failed(result, exc)


def parse_minutes(payload, now=None):
    now = (now or _now()).astimezone(CN)
    cutoff = now.replace(second=0, microsecond=0)
    rows = []
    for raw in (payload.get('data') or {}).get('trends', []):
        fields = raw.split(',')
        if len(fields) != 8:
            continue
        try:
            stamp = datetime.strptime(fields[0], '%Y-%m-%d %H:%M').replace(tzinfo=CN)
        except ValueError:
            continue
        # Conservative: never expose the current labelled minute or future data.
        # Historical rows are completed; vendor label is preserved without claiming
        # exchange bar-end semantics.
        if stamp >= cutoff:
            continue
        nums = [_number(f) for f in fields[1:]]
        if any(v is None for v in nums) or min(nums[:4]) <= 0 or nums[2] < max(nums[0], nums[1]) or nums[3] > min(nums[0], nums[1]):
            continue
        rows.append({'date': stamp.isoformat(), 'source_time': stamp.isoformat(),
                     'open': nums[0], 'close': nums[1], 'high': nums[2], 'low': nums[3],
                     'volume_raw': nums[4], 'volume_raw_unit': 'lot', 'volume_shares': nums[4] * 100,
                     'volume': nums[4] * 100, 'amount_cny': nums[5], 'average_price': nums[6],
                     'interval': '1m', 'is_closed': True, 'adjusted': False,
                     'bar_label_semantics': 'vendor_label_conservative_completion'})
    return sorted(rows, key=lambda x: x['date'])


def _secid(symbol):
    return ('1' if symbol.endswith('.SH') else '0' if symbol.endswith('.SZ') else '0') + '.' + symbol[:6]


def fetch_minutes(symbol):
    symbol = normalize_symbol(symbol)
    url = 'https://push2his.eastmoney.com/api/qt/stock/trends2/get?' + urlencode({
        'secid': _secid(symbol), 'fields1': 'f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11',
        'fields2': 'f51,f52,f53,f54,f55,f56,f57,f58', 'ndays': 1, 'iscr': 0})
    result = _result('eastmoney_public_minutes', url, 45, 'bars')
    result['symbol'] = symbol
    if symbol.endswith('.BJ'):
        result['missing'] = ['unsupported_market_mapping']
        return result
    try:
        payload, result['fetched_at'] = _get(url)
        result['bars'] = parse_minutes(payload)
        if symbol in INDEXES:
            # The probe verified stock lots only. Index volume units must not be
            # inferred from that mapping.
            for bar in result['bars']:
                bar['volume_raw_unit'] = 'vendor_unspecified'
                bar['volume_shares'] = None
                bar['volume'] = None
                bar['price_unit'] = 'points'
            result['missing'].append('index_volume_unit')
        result['status'] = 'ok' if result['bars'] else 'unavailable'
        if result['bars'] and result['missing']:
            result['status'] = 'partial'
        if result['bars']:
            _freshness(result, result['bars'][-1]['source_time'])
        else:
            result['missing'] = ['completed_minutes']
        return result
    except Exception as exc:
        return _failed(result, exc)


def fetch_sectors(limit=12):
    limit = max(1, min(30, int(limit)))
    url = 'https://push2.eastmoney.com/api/qt/clist/get?' + urlencode({
        'pn': 1, 'pz': limit, 'po': 1, 'np': 1, 'fltt': 2, 'invt': 2,
        'fid': 'f62', 'fs': 'm:90+t:2', 'fields': 'f12,f14,f2,f3,f62,f184'})
    result = _result('eastmoney_public_industry_estimates', url, 120)
    result['source_time_semantics'] = 'unavailable'
    try:
        payload, result['fetched_at'] = _get(url)
        diff = (payload.get('data') or {}).get('diff') or []
        if isinstance(diff, dict): diff = list(diff.values())
        result['items'] = [{'symbol': r.get('f12'), 'name': r.get('f14'), 'last': _number(r.get('f2')),
                            'pct_change': _number(r.get('f3')), 'main_net_amount_cny': _number(r.get('f62')),
                            'main_net_ratio_percent': _number(r.get('f184')), 'source_time': None,
                            'is_estimate': True, 'methodology': 'vendor_order_size_classification',
                            'classification': 'eastmoney_industry', 'methodology_url': 'https://data.eastmoney.com/zjlx/detail.html'}
                           for r in diff[:limit]]
        result['status'] = 'partial' if result['items'] else 'unavailable'
        result['missing'] = ['source_time']
        return result
    except Exception as exc:
        return _failed(result, exc)


def fetch_fund_flow(symbol):
    symbol = normalize_symbol(symbol)
    url = 'https://push2.eastmoney.com/api/qt/stock/get?' + urlencode({'secid': _secid(symbol), 'fields': 'f57,f58,f62,f184,f86'})
    result = _result('eastmoney_public_fund_flow_estimate', url, 120)
    if symbol.endswith('.BJ') or symbol in INDEXES:
        result['missing'] = ['unsupported_asset_mapping']
        return result
    try:
        payload, result['fetched_at'] = _get(url)
        data = payload.get('data') or {}
        amount = _number(data.get('f62'))
        if amount is None:
            result['missing'] = ['main_net_amount_cny']
            return result
        stamp = _number(data.get('f86'))
        source_time = datetime.fromtimestamp(stamp, CN).isoformat() if stamp else None
        result['items'] = [{'symbol': symbol, 'main_net_amount_cny': amount,
                            'main_net_ratio_percent': _number(data.get('f184')),
                            'source_time': source_time, 'is_estimate': True,
                            'methodology': 'vendor_order_size_classification', 'window': 'trading_day_cumulative'}]
        result['status'] = 'ok'
        _freshness(result, source_time)
        return result
    except Exception as exc:
        return _failed(result, exc)


class _NewsParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag != 'a': return
        attrs = dict(attrs)
        title = attrs.get('title', '').strip()
        url = urljoin('https://www.sse.com.cn/', attrs.get('href', ''))
        p = urlsplit(url)
        match = re.fullmatch(r'/aboutus/mediacenter/hotandd/c/c_(\d{8})_\d+\.shtml', p.path)
        if not title or not match or p.scheme != 'https' or p.hostname != 'www.sse.com.cn' or p.query or p.fragment or p.username or p.port:
            return
        try: date = datetime.strptime(match[1], '%Y%m%d').date().isoformat()
        except ValueError: return
        self.items.append({'title': unescape(title)[:500], 'url': url,
                           'publisher': '上海证券交易所', 'published_date': date,
                           'published_at': None, 'source_time': None, 'published_precision': 'date',
                           'category': 'official_exchange_news', 'text_trusted': False})


def parse_news(html):
    parser = _NewsParser()
    parser.feed(html)
    unique = {i['url']: i for i in parser.items}
    return sorted(unique.values(), key=lambda i: i['published_date'], reverse=True)


def fetch_news(limit=20):
    limit = max(1, min(30, int(limit)))
    url = 'https://www.sse.com.cn/aboutus/mediacenter/hotandd/'
    result = _result('sse_official_exchange_news', url, 900)
    result['source_time_semantics'] = 'publication_date_only'
    try:
        html, result['fetched_at'] = _get(url, text=True)
        result['items'] = parse_news(html)[:limit]
        result['status'] = 'partial' if result['items'] else 'unavailable'
        result['missing'] = ['publication_time_of_day', 'comprehensive_market_news_coverage']
        return result
    except Exception as exc:
        return _failed(result, exc)


FINANCIAL_FIELDS = {
    'roe': ('ROEJQ', 'percent'), 'net_profit_yoy': ('PARENTNETPROFITTZ', 'percent'),
    'revenue_yoy': ('TOTALOPERATEREVETZ', 'percent'), 'gross_margin': ('XSMLL', 'percent'),
    'debt_ratio': ('ZCFZL', 'percent'), 'eps': ('EPSJB', 'CNY/share'),
    'ocf_per_share': ('MGJYXJJE', 'CNY/share'), 'revenue': ('TOTALOPERATEREVE', 'CNY'),
    'net_profit': ('PARENTNETPROFIT', 'CNY'), 'liabilities': ('LIABILITY', 'CNY')}


def _date_only(value):
    if not isinstance(value, str): return None
    try: return datetime.strptime(value[:10], '%Y-%m-%d').date().isoformat()
    except ValueError: return None


def parse_financial_snapshot(payload, symbol):
    """Current vendor database values, potentially restated; never PIT history."""
    today = _now().astimezone(CN).date().isoformat()
    candidates = []
    for raw in payload.get('data') or []:
        if raw.get('SECUCODE') != symbol:
            continue
        period, noticed = _date_only(raw.get('REPORT_DATE')), _date_only(raw.get('NOTICE_DATE'))
        if not period or not noticed or period > noticed or noticed > today:
            continue
        candidates.append((period, noticed, raw))
    if not candidates: return None
    period, noticed, raw = max(candidates, key=lambda r: (r[0], r[1]))
    record = {'symbol': symbol, 'reporting_period': period, 'reported_at': noticed,
              'reported_at_precision': 'date', 'reporting_period_precision': 'date',
              'available_at': noticed, 'available_at_precision': 'date',
              'report_date': period, 'report_period': period,
              'pit_eligible': False, 'snapshot_only': True,
              'source_time': None, 'currency': raw.get('CURRENCY'),
              'raw_report_dates': {k: raw.get(k) for k in ('REPORT_DATE', 'NOTICE_DATE', 'UPDATE_DATE')},
              'raw_fields': {}, 'units': {}, 'field_provenance': {}}
    for key, (field, unit) in FINANCIAL_FIELDS.items():
        record[key] = _number(raw.get(field))
        record['raw_fields'][field] = raw.get(field)
        record['units'][key] = unit
        record['field_provenance'][key] = {'provider': 'eastmoney_financial_snapshot', 'raw_field': field,
                                         'reporting_period': period, 'reported_at': noticed}
    return record


def fetch_financial_snapshot(symbol):
    """No-key financial research snapshot plus separately dated quote PE/PB.

    NOTICE_DATE midnight is a date-valued vendor convention, not an actual
    publication instant. available_at is a date only. snapshot_only and observed_at
    must be checked by research adapters; this is not point-in-time history.
    """
    symbol = normalize_symbol(symbol)
    code = symbol[-2:] + symbol[:6]
    url = 'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew?' + urlencode({'type': 0, 'code': code})
    result = _result('eastmoney_financial_snapshot+tencent_valuation', url, 21600)
    result.update({'pit_eligible': False, 'snapshot_only': True, 'fundamentals': {},
                   'reported_at': None, 'reporting_period': None,
                   'source_time_semantics': 'current_database_snapshot_not_publication_instant',
                   'sources': []})
    required = list(FINANCIAL_FIELDS) + ['pe', 'pb', 'reported_at', 'reporting_period']
    if symbol in INDEXES or symbol.endswith('.BJ'):
        result['missing'] = required + ['unsupported_asset_mapping']
        return result
    record = None
    try:
        payload, fetched = _get(url)
        result['sources'].append({'source_url': url, 'fetched_at': fetched, 'source_time': None})
        record = parse_financial_snapshot(payload, symbol)
        result['fetched_at'] = fetched
    except Exception as exc:
        result['finance_error_type'] = type(exc).__name__
    quote_url = 'https://qt.gtimg.cn/q=' + symbol[-2:].lower() + symbol[:6]
    valuation = {}
    try:
        text, fetched = _get(quote_url, text=True, encoding='gb18030')
        result['fetched_at'] = fetched
        result['sources'].append({'source_url': quote_url, 'fetched_at': fetched})
        # Dedicated parse preserves the original five source methods unchanged.
        for exchange, code, body in re.findall(r'v_(sh|sz)(\d{6})="([^"\n]*)"', text):
            if code + '.' + exchange.upper() != symbol: continue
            fields = body.split('~')
            if len(fields) <= 46: continue
            stamp = None
            try: stamp = datetime.strptime(fields[30], '%Y%m%d%H%M%S').replace(tzinfo=CN).isoformat()
            except ValueError: pass
            result['sources'][-1]['source_time'] = stamp
            for name, idx in [('pe', 39), ('pb', 46)]:
                valuation[name] = {'value': _number(fields[idx]), 'raw_value': fields[idx],
                                   'raw_field': 'tencent_index_' + str(idx), 'unit': 'ratio',
                                   'source_time': stamp, 'fetched_at': fetched, 'source_url': quote_url,
                                   'definition': 'vendor_dynamic_PE' if name == 'pe' else 'vendor_PB'}
    except Exception as exc:
        result['valuation_error_type'] = type(exc).__name__
    if record is None and not any(v['value'] is not None for v in valuation.values()):
        result['missing'] = required
        result['fetched_at'] = result['fetched_at'] or _now().isoformat()
        return result
    if record is None:
        record = {'symbol': symbol, 'reported_at': None, 'reporting_period': None,
                  'pit_eligible': False, 'snapshot_only': True, 'available_at': None,
                  'units': {}, 'field_provenance': {}, 'raw_fields': {}}
    for key in FINANCIAL_FIELDS: record.setdefault(key, None)
    for key in ('pe', 'pb'):
        obs = valuation.get(key)
        record[key] = obs['value'] if obs else None
        if obs:
            record['field_provenance'][key] = obs
            record['units'][key] = 'ratio'
    result['fundamentals'] = record
    record['observed_at'] = result['fetched_at'] or _now().isoformat()
    result['items'] = [record]
    result['reported_at'] = record.get('reported_at')
    result['reporting_period'] = record.get('reporting_period')
    result['missing'] = [k for k in required if record.get(k) is None] + ['point_in_time_history', 'available_at_exact_time']
    result['status'] = 'partial'  # A current snapshot always lacks PIT provenance.
    result['fetched_at'] = result['fetched_at'] or _now().isoformat()
    return result
