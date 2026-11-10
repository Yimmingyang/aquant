"""Conservative, deterministic official fulltext facts. No network or execution."""
from datetime import datetime, timedelta, timezone, date
from hashlib import sha256
import re
from urllib.parse import urlsplit
CN=timezone(timedelta(hours=8))
SCHEMA=1
EXTRACTOR_VERSION="reported-operating-facts-v2"
NUM=r'[-－−+]?\d[\d,]*(?:\.\d+)?'
def _dt(value):
 value=value if isinstance(value,datetime) else datetime.fromisoformat(str(value).replace('Z','+00:00'))
 return value.replace(tzinfo=CN) if value.tzinfo is None else value

def _num(value):return float(value.replace(',','').replace('－','-').replace('−','-'))
def _official(url):
 try:
  p=urlsplit(url)
  return p.scheme=='https' and p.hostname=='static.cninfo.com.cn' and not(p.username or p.password or p.query or p.fragment) and p.port in (None,443) and bool(re.fullmatch(r'/finalpage/\d{4}-\d{2}-\d{2}/\d+\.[Pp][Dd][Ff]',p.path))
 except (ValueError,TypeError):return False

def _period(text):
 # Real reported period, not signing/publication date. No date inferred from title.
 matches=list(re.finditer(r'(20\d{2})\s*年\s*(前三季度|第三季度|半年度|上半年|第一季度|一季度|年度|度|[1１][-—至]9月|[1１][-—至]6月)',text))
 if not matches:return None
 m=matches[0];year=int(m[1]);label=m[2]
 month=9 if label in ('前三季度','第三季度','1-9月','1至9月') or '9月' in label else 6 if label in ('半年度','上半年') or '6月' in label else 3 if label in ('第一季度','一季度') else 12
 return date(year,month,31 if month in (3,12) else 30),m[0]

def extract_operating_facts(meta,pages,now,pdf_sha256):
 now=_dt(now);out=dict(fact_schema_version=SCHEMA,fact_extractor_version=EXTRACTOR_VERSION,operating_facts=[],operating_fact_review=dict(status='review_required',reason='no_unambiguous_reported_numeric_fact'))
 try:published=date.fromisoformat(str(meta.get('published_date','')))
 except ValueError:return out
 if published>now.date() or not _official(meta.get('url')) or not re.fullmatch('[a-f0-9]{64}',str(pdf_sha256)):return out
 full='\n'.join(pages);period=_period(full)
 orders=_orders(meta,pages,now,pdf_sha256,published)
 if not period or not 0<=(published-period[0]).days<=185:
  out['operating_facts']=orders
  if orders:out['operating_fact_review']=dict(status='extracted',reason='dated_signed_contract_verified')
  return out
 # Document-wide forecast/correction ambiguity must be reviewed manually.
 if re.search(r'业绩预告|业绩预测|业绩预增|业绩预亏|更正公告|差错更正',full[:1500]):return out
 finance_allowed=not re.search(r'收购|对外投资|资产出售|资产处置|出售资产|关联交易|重大资产重组',meta.get('title',''))
 for page_index,page in enumerate(pages if finance_allowed else [],1):
  for match in re.finditer(r'(?:营业收入|归属于(?:上市公司股东|母公司所有者|母公司股东)的净利润|归母净利润|净利润)',page):
   start=max(0,page.rfind('。',0,match.start())+1,page.rfind('\n',0,match.start())+1)
   end_candidates=[v for v in (page.find('。',match.end()),page.find('\n',match.end()+180)) if v>=0]
   end=min(end_candidates) if end_candidates else min(len(page),match.end()+450)
   quote=page[start:end];segment=page[match.end():end]
   if len(quote)>650 or re.search(r'预计|预测|目标|计划|有望|可能|拟|未经审计调整|不代表|不构成',quote):continue
   context=page[max(0,start-240):min(len(page),end+160)]
   if re.search(r'标的公司|交易对方|被收购|拟收购|收购标的|出售资产|处置资产|关联交易|客户与第三方',context):continue
   periodic=bool(re.search(r'(?:年度|季度|半年度)报告|业绩快报',meta.get('title','')))
   issuer=bool(re.search(r'(?:本公司|本集团|(?<![\w\u4e00-\u9fff])公司)(?:实现|于|在|本期|报告期|20\d{2}|[，,])',quote[:match.start()-start]))
   if not periodic and not issuer:continue
   local_period=_period(quote)
   if local_period and local_period[0]!=period[0]:continue
   metric=match[0];values=re.findall(NUM,segment)
   growth=re.search(r'同比\s*(?:增长|增加|上升|下降|减少|降低)\s*('+NUM+r')\s*[%％]',segment)
   prior=re.search(r'上年同期\s*('+NUM+r')',segment)
   table=bool(re.search(r'上年同期',page[max(0,start-220):start]) and re.search(r'增减|增长',page[max(0,start-220):start]))
   try:
    if growth and prior and values:
     current=_num(values[0]);base=_num(prior[1]);rate=_num(growth[1]);rate=-abs(rate) if re.search('下降|减少|降低',growth[0]) else rate
     # Explicit comparable unit required for prose arithmetic check.
     units=re.findall(r'亿元|万元|千元|元',segment)
     if len(units)<2 or units[0]!=units[-1]:continue
    elif table and len(values)>=3 and re.search(r'[%％]',segment):
     current,base,rate=map(_num,values[:3])
    else:continue
    if base<=0 or abs((current/base-1)*100-rate)>max(.25,abs(rate)*.02):continue
    if current<0 or rate<0:positive=False
    elif current>0 and rate>0:positive=True
    else:continue
   except (ValueError,ZeroDivisionError,OverflowError):continue
   typ='revenue' if metric=='营业收入' else 'profit'
   out['operating_facts'].append(dict(kind='operating',positive=positive,fact_type='reported_'+typ+'_growth',detail=quote,source=meta['url'],url=meta['url'],symbol=meta.get('symbol'),document_id=meta.get('id'),document_status='verified',published_at=published.isoformat(),publication_precision='date_only',available_at=now.isoformat(),reported_period_end=period[0].isoformat(),reported_period_label=period[1],values=dict(current=current,prior=base,growth_percent=rate),fulltext_sha256=sha256(full.encode()).hexdigest(),pdf_sha256=pdf_sha256,span=dict(page=page_index,start=start,end=end,quote=quote,page_sha256=sha256(page.encode()).hexdigest()),impact_status='verified_numeric_operating_fact',review_required=False))
 out['operating_facts'].extend(orders)
 if out['operating_facts']:out['operating_fact_review']=dict(status='extracted',reason='reported_period_and_numeric_comparison_verified')
 return out

def evidence_from_reviews(items,symbol,decision_time):
 decision=_dt(decision_time);result=[]
 for row in items:
  if row.get('symbol')!=symbol or row.get('document_status')!='verified' or row.get('fact_schema_version')!=SCHEMA:continue
  for fact in row.get('operating_facts',[]):
   try:
    available=_dt(fact['available_at']);published=date.fromisoformat(fact['published_at']);period=date.fromisoformat(fact['reported_period_end'])
    if not 0<=(decision-available).total_seconds()<=180*86400 or published>decision.date() or not 0<=(decision.date()-period).days<=365:continue
    if available<_dt(row['available_at']) or fact.get('pdf_sha256')!=row.get('sha256') or fact.get('source')!=row.get('url') or not _official(fact.get('source')):continue
    span=fact['span']
    if not span.get('quote') or fact.get('detail')!=span['quote'] or span['end']-span['start']!=len(span['quote']) or not re.fullmatch('[a-f0-9]{64}',span.get('page_sha256','')):continue
    if fact.get('kind')!='operating' or type(fact.get('positive')) is not bool or fact.get('review_required') is not False:continue
    result.append(dict(fact))
   except (ValueError,TypeError,KeyError,OverflowError):continue
 # Financial observations describe a reported period. Keep the latest period
 # for each metric rather than letting an older quarterly decline veto a newer
 # reported recovery forever. Conflicts within the SAME period remain visible;
 # explicit adverse contracts are separate events and are never discarded here.
 financial={'reported_revenue_growth','reported_profit_growth'}
 latest={}
 for fact in result:
  typ=fact.get('fact_type')
  if typ in financial:latest[typ]=max(latest.get(typ,''),fact['reported_period_end'])
 return [dict(fact,evidence_policy_version='latest-reported-period-v1') for fact in result if fact.get('fact_type') not in financial or fact['reported_period_end']==latest[fact['fact_type']]]



def _orders(meta,pages,now,pdf_sha,published):
 result=[];full='\n'.join(pages)
 for index,page in enumerate(pages,1):
  for match in re.finditer(r'20\d{2}年\s*\d{1,2}月\s*\d{1,2}日[^。]{0,260}(?:签订|签署|解除|终止)[^。]{0,260}',page):
   quote=match[0]
   adverse=bool(re.search(r'(?:解除|终止)[^。]{0,40}(?:销售合同|采购合同|重大合同|合同|订单)',quote))
   if re.search(r'拟|计划|预计|意向|框架|尚未|未签|不确定|可能|不予|未解除|未终止',quote):continue
   if not adverse and re.search(r'取消|终止|解除',quote):continue
   context=page[max(0,match.start()-160):min(len(page),match.end()+500)]
   if re.search(r'标的公司|交易对方|客户与第三方',context):continue
   if not adverse and re.search(r'终止|解除|取消|未生效|尚待批准|附生效条件',context):continue
   subject=re.split(r'签订|签署|解除|终止',quote,maxsplit=1)[0]
   if not re.search(r'(?:^|[，,、\s])(?:本公司|公司|本集团|公司控股子公司|本公司控股子公司)(?:与|及|于|近日|已|\s|[，,])',subject):continue
   amount=re.search(r'(?:合同(?:总)?金额|合同总价|订单金额)(?:为|约为|约|合计|：|:|人民币|\s)*([\d,]+(?:\.\d+)?)\s*(亿元|万元|元)',quote)
   if not amount:continue
   try:
    bits=re.match(r'(20\d{2})\s*年\s*(\d{1,2})月\s*(\d{1,2})日',quote)
    day=date(*map(int,bits.groups()));value=_num(amount[1])
    if value<=0 or not 0<=(published-day).days<=30:continue
   except (ValueError,TypeError):continue
   result.append(dict(kind='operating',positive=not adverse,fact_type='disclosed_contract_termination' if adverse else 'disclosed_signed_order',detail=quote,source=meta['url'],url=meta['url'],symbol=meta.get('symbol'),document_id=meta.get('id'),document_status='verified',published_at=published.isoformat(),publication_precision='date_only',available_at=now.isoformat(),reported_period_end=day.isoformat(),reported_period_label='合同签订日',values=dict(contract_amount=value,unit=amount[2]),fulltext_sha256=sha256(full.encode()).hexdigest(),pdf_sha256=pdf_sha,span=dict(page=index,start=match.start(),end=match.end(),quote=quote,page_sha256=sha256(page.encode()).hexdigest()),impact_status='verified_numeric_operating_fact',review_required=False))
 return result
