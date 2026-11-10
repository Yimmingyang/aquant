"""Bounded public headlines and announcement metadata. All text is untrusted."""
import json,re,os
from datetime import datetime,timezone,timedelta
from html import unescape
from urllib.parse import urlsplit,urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler
CN=timezone(timedelta(hours=8))
SINA='https://zhibo.sina.com.cn/api/zhibo/feed?zhibo_id=152&tag_id=0&page=1&page_size=50&type=0'
CLS='https://www.cls.cn/index'
HOSTS={'zhibo.sina.com.cn','www.cls.cn','np-anotice-stock.eastmoney.com','www.cninfo.com.cn'}
def valid_url(url,hosts=HOSTS):
 p=urlsplit(url)
 if p.scheme!='https' or p.hostname not in hosts or p.username or p.password or p.port not in (None,443):raise ValueError('invalid_source')
 return url
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
def fetch(url):
 valid_url(url)
 with build_opener(NoRedirect()).open(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=8) as r:b=r.read(2000001)
 if len(b)>2000000:raise ValueError('response_size')
 return b.decode('utf-8')
def plain(s):return ' '.join(unescape(re.sub(r'<[^>]*>',' ',str(s or ''))).split())
def triage(title):
 if any(x in title for x in ['不存在','未发生','不涉及','无重大','未发现']):return 'unclassified'
 if any(x in title for x in ['诉讼','立案','处罚','退市','停牌','预亏','预减','减持','风险提示','终止','亏损','调查','下调']):return 'risk_review'
 if any(x in title for x in ['预增','中标','重大合同','回购','增持','获批']):return 'catalyst_review'
 return 'unclassified'
def stamp(value,now):
 try:
  d=datetime.fromtimestamp(value,CN) if isinstance(value,(int,float)) else datetime.fromisoformat(str(value)[:19]).replace(tzinfo=CN)
  if d>now+timedelta(seconds=120) or d.year<2020:return None
  return d.isoformat()
 except (ValueError,TypeError,OverflowError,OSError):return None
def item(source,identity,title,published,url,now):
 return {'id':source+':'+str(identity),'source':source,'title':plain(title)[:600],'url':url,'published_at':published,'published_date':published[:10] if published else None,'time_precision':'second' if published else 'unknown','first_seen_at':now.isoformat(),'fetched_at':now.isoformat(),'triage':triage(plain(title)),'body_verified':False,'text_trusted':False,'trade_authority':False,'evidence_kind':'news_headline'}
def parse_sina(data,now):
 rows=data.get('result',{}).get('data',{}).get('feed',{}).get('list',[]);out=[]
 for r in rows[:100]:
  t=stamp(r.get('create_time'),now);identity=str(r.get('id',''));title=plain(r.get('rich_text'))
  if not t or not identity.isdigit() or not title or r.get('is_delete') not in (None,0,'0'):continue
  url=r.get('docurl','')
  try:valid_url(url,{'finance.sina.cn','finance.sina.com.cn'})
  except ValueError:url='https://finance.sina.com.cn/7x24/'
  # Store a headline or a short excerpt only; leave full text with the publisher.
  headline=re.match(r'【([^】]+)】',title)
  title=headline.group(1) if headline else title[:180]
  out.append(item('sina_7x24',identity,title,t,url,now))
 return out

def parse_cls(html,now):
 m=re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>',html,re.S)
 if not m:raise ValueError('schema')
 assembly=json.loads(m.group(1))['props']['pageProps']['assembleData'];out=[]
 for r in (assembly.get('top_article',[])+assembly.get('depth_list',[]))[:100]:
  if r.get('is_ad') or r.get('is_paid') or r.get('pay'):continue
  t=stamp(r.get('ctime'),now);identity=str(r.get('id',''));title=r.get('title')
  if t and identity.isdigit() and title:out.append(item('cls_public',identity,title,t,'https://www.cls.cn/detail/'+identity,now))
 return out

def parse_eastmoney(data,now,requested):
 out=[]
 for r in (data.get('data') or {}).get('list',[])[:100]:
  identity=str(r.get('art_code',''))
  if not re.fullmatch(r'AN\d+',identity) or not r.get('title'):continue
  stocks=[]
  for c in r.get('codes') or []:
   code=str(c.get('stock_code',''));market=str(c.get('market_code',''))
   symbol=code+('.SH' if market=='1' and re.fullmatch(r'(60|68)\d{4}',code) else '.SZ' if market=='0' and re.fullmatch(r'(00|30)\d{4}',code) else '')
   if symbol in requested:stocks.append({'symbol':symbol,'name':plain(c.get('short_name'))[:40]})
  if not stocks:continue
  # display_time is the vendor display timestamp; notice_date may be a later legal disclosure date.
  published=stamp(r.get('display_time'),now)
  row=item('eastmoney_announcement',identity,r['title'],published,'https://data.eastmoney.com/notices/detail/'+stocks[0]['symbol'][:6]+'/'+identity+'.html',now)
  row.update(symbol=stocks[0]['symbol'],related_stocks=stocks,published_date=str(r.get('notice_date',''))[:10],evidence_kind='redistributed_disclosure_headline',source_time_semantics='vendor_display_time')
  out.append(row)
 return out

def merge_items(old,new):
 merged={r['id']:r for r in old if isinstance(r,dict) and r.get('id')}
 for row in new:
  row=dict(row)
  if row['id'] in merged:row['first_seen_at']=merged[row['id']].get('first_seen_at',row['first_seen_at'])
  merged[row['id']]=row
 ordered=sorted(merged.values(),key=lambda r:r.get('published_at') or (r.get('published_date') or '')+'T00:00:00+08:00',reverse=True)
 news=[r for r in ordered if r.get('source') in ('sina_7x24','cls_public')][:300]
 announcements=[r for r in ordered if r.get('source') not in ('sina_7x24','cls_public')][:200]
 return sorted(news+announcements,key=lambda r:r.get('published_at') or (r.get('published_date') or '')+'T00:00:00+08:00',reverse=True)

def announcement_url(symbols):
 return 'https://np-anotice-stock.eastmoney.com/api/security/ann?'+urlencode({'page_size':100,'page_index':1,'ann_type':'A','stock_list':','.join(x[:6] for x in symbols),'f_node':0})
