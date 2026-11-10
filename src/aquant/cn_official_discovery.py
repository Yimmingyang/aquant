"""Bounded exact-issuer discovery. Metadata is never an operating conclusion."""
from datetime import datetime,timedelta
from html import unescape
from urllib.parse import urlsplit
import re,math
PERIODIC=r'季度报告|半年度报告摘要|年度报告摘要|业绩快报'
EVENT=r'重大合同|合同签订|签订.*合同|中标|解除.*合同|终止|立案|处罚|业绩预告'
def normal(v):return re.sub(r'[\s:：·（）()]+','',unescape(re.sub('<[^>]+>','',str(v or ''))))
def select_documents(symbol,stock,announcements,news,now,limit=2):
 result={}
 for a in announcements:
  if str(a.get('secCode',''))!=symbol[:6]:continue
  ident=str(a.get('announcementId') or '');url='https://static.cninfo.com.cn/'+str(a.get('adjunctUrl') or '');p=urlsplit(url)
  if not ident.isdigit() or p.hostname!='static.cninfo.com.cn' or p.username or p.password or p.query or p.fragment or p.port not in (None,443) or not re.fullmatch(r'/finalpage/\d{4}-\d{2}-\d{2}/\d+\.[Pp][Dd][Ff]',p.path):continue
  try:
   stamp=float(a['announcementTime'])/1000
   if not math.isfinite(stamp):continue
   published=datetime.fromtimestamp(stamp,now.tzinfo)
   if not now-timedelta(days=185)<=published<=now:continue
  except (KeyError,ValueError,OverflowError,TypeError):continue
  title=unescape(re.sub('<[^>]+>','',str(a.get('announcementTitle') or '')))
  linked=[str(n['id']) for n in news if n.get('id') and (n.get('symbol')==symbol or any(x.get('symbol')==symbol for x in n.get('related_stocks',[]))) and len(normal(title))>=6 and normal(title) in normal(n.get('title'))]
  if not linked and not re.search(PERIODIC+'|'+EVENT,title):continue
  priority=0 if re.search(r'终止|解除|立案|处罚',title) else 1 if re.search(PERIODIC,title) else 2 if re.search(EVENT,title) else 3
  result[ident]=(priority,-stamp,dict(symbol=symbol,name=stock.get('zwjc') or a.get('secName'),id='cninfo:'+ident,title=title,url=url,linked_news_ids=linked,published_date=published.date().isoformat(),publication_precision='date_only',discovery_basis='linked_news' if linked else 'direct_official_periodic_or_event'))
 return [r[2] for r in sorted(result.values(),key=lambda r:(r[0],r[1],r[2]['id']))[:limit]]
