"""Independent, bounded public-disclosure watch; headlines are alerts, not orders."""
from datetime import datetime,timezone,date,timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit,parse_qs
from pathlib import Path
import json,re
from aquant.cn_news_feeds import fetch,parse_sina,parse_cls,parse_eastmoney,merge_items,announcement_url,CN
from concurrent.futures import ThreadPoolExecutor,as_completed
import os

def triage(title):
 if any(s in title for s in ['不存在','未发生','不涉及','无重大','未发现']):return 'unclassified'
 if any(s in title for s in ['诉讼','立案','处罚','退市','停牌','预亏','预减','减持','风险提示','终止','亏损']):return 'risk_review'
 if any(s in title for s in ['预增','中标','重大合同','回购','增持','获批']):return 'catalyst_review'
 return 'unclassified'

class Announcements(HTMLParser):
 def __init__(self,fetched):
  super().__init__();self.fetched=fetched;self.items={};self.current=None;self.parts=[]
 def handle_starttag(self,tag,attrs):
  if tag!='a':return
  self.current=None;self.parts=[]
  url=urljoin('https://www.cninfo.com.cn/',dict(attrs).get('href',''));p=urlsplit(url)
  if p.scheme!='https' or p.hostname!='www.cninfo.com.cn' or p.username or p.password or p.port not in (None,443) or p.path!='/new/disclosure/detail':return
  q=parse_qs(p.query);code=q.get('stockCode',[''])[0];identity=q.get('announcementId',[''])[0];day=q.get('announcementTime',[''])[0]
  if not re.fullmatch(r'(?:60|68|00|30)\d{4}',code) or not identity.isdigit():return
  try:date.fromisoformat(day)
  except ValueError:return
  self.current={'id':'cninfo:'+identity,'symbol':code+('.SH' if code.startswith('6') else '.SZ'),'url':url,'published_date':day,'published_at':None,'time_precision':'date_only','first_seen_at':self.fetched,'fetched_at':self.fetched,'source':'cninfo_official_disclosure','evidence_kind':'official_disclosure_headline','body_verified':False,'trade_authority':False}
 def handle_data(self,data):
  if self.current is not None:self.parts.append(data)
 def handle_endtag(self,tag):
  if tag!='a' or self.current is None:return
  title=' '.join(' '.join(self.parts).split())[:600]
  if title:
   self.current.update(title=title,triage=triage(title));self.items[self.current['id']]=self.current
  self.current=None;self.parts=[]

def parse_announcements(html,fetched):
 parser=Announcements(fetched);parser.feed(html);return list(parser.items.values())

def watch_symbols():
 from aquant.paper_trading import PaperTradingStore
 from aquant.cn_intraday import account_names
 store=PaperTradingStore();symbols=[]
 for name in account_names():
  account=store.account(name)
  if not account:continue
  symbols.extend(sorted(store.positions(account.id)))
  symbols.extend(r['symbol'] for r in store.planned_orders(account.id))
  with store._connect() as db:
   symbols.extend(r['symbol'] for r in db.execute('SELECT symbol FROM paper_candidates WHERE account_id=? AND trade_date=(SELECT MAX(trade_date) FROM paper_candidates WHERE account_id=?) ORDER BY selection_rank LIMIT 25',(account.id,account.id)))
 # Reuse the existing bounded collector for independent observation coverage.
 with store._connect() as db:
  if db.execute("SELECT 1 FROM sqlite_master WHERE name='research_watchlist'").fetchone():
   watched=[r['symbol'] for r in db.execute("SELECT symbol FROM research_watchlist ORDER BY CASE WHEN manager_id='trend_repair' THEN 0 ELSE 1 END,created_at DESC LIMIT 40")]
   held=[]
   for account_name in account_names():
    account=store.account(account_name)
    if account:held.extend(store.positions(account.id));held.extend(r['symbol'] for r in store.planned_orders(account.id))
   symbols=held+watched+symbols
 return list(dict.fromkeys(s for s in symbols if re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ',s)))[:60]

def collect(path=Path('data/cn-news-status.json'),symbols=None,now=None):
 now=now or datetime.now(CN);checked=now.isoformat()
 try:old=json.loads(path.read_text(encoding='utf8')) if path.exists() and path.stat().st_size<1500000 else {}
 except (ValueError,OSError):old={}
 watch_error=None
 if symbols is None:
  try:symbols=watch_symbols()
  except Exception as exc:symbols=[];watch_error=type(exc).__name__
 symbols=list(dict.fromkeys(symbols))[:60]
 sources={};new=[]
 def run(key,url,parser):
  prior=old.get('sources',{}).get(key,{})
  health={'status':'unavailable','checked_at':checked,'last_success_at':prior.get('last_success_at'),'latest_published_at':prior.get('latest_published_at'),'count':0}
  try:
   rows=parser(fetch(url))
   if not rows:
    if key.startswith('eastmoney_announcements_'):
     health.update(status='empty',last_success_at=checked);return key,health,[]
    raise ValueError('empty_or_schema')
   health.update(status='ok',last_success_at=checked,count=len(rows),latest_published_at=max((r.get('published_at') or '' for r in rows),default='') or None)
   if key in ('sina_7x24','cls_public'):
    latest=health['latest_published_at']
    if not latest or now-datetime.fromisoformat(latest)>timedelta(minutes=30):health['status']='stale'
   return key,health,rows
  except Exception as exc:health['error_type']=type(exc).__name__;return key,health,[]
 jobs=[('sina_7x24','https://zhibo.sina.com.cn/api/zhibo/feed?zhibo_id=152&tag_id=0&page=1&page_size=50&type=0',lambda raw:parse_sina(json.loads(raw),now)),('cls_public','https://www.cls.cn/index',lambda raw:parse_cls(raw,now)),('cninfo_official_disclosure','https://www.cninfo.com.cn/',lambda raw:parse_announcements(raw,checked))]
 # Two bounded batches, prioritize held and pending stocks before latest candidates.
 for index in range(0,len(symbols),30):
  selected=symbols[index:index+30]
  jobs.append(('eastmoney_announcements_'+str(index//30+1),announcement_url(selected),lambda raw,selected=selected:parse_eastmoney(json.loads(raw),now,set(selected))))
 with ThreadPoolExecutor(max_workers=4) as pool:
  for future in as_completed([pool.submit(run,*job) for job in jobs]):
   key,health,rows=future.result();sources[key]=health;new.extend(rows)
 items=merge_items(old.get('items',[]),new)
 # 500 short headlines remain within the API's existing size ceiling.
 status={'status':'ok' if all(s['status']=='ok' for s in sources.values()) else 'partial' if new else 'unavailable','checked_at':checked,'fetched_at':checked if new else old.get('fetched_at'),'source':'public_news_and_stock_announcements','poll_seconds':120,'coverage':'partial_public_headlines_and_latest_100_announcements_per_30_requested_stocks','sources':sources,'requested_symbols':symbols,'watch_error_type':watch_error,'items':items,'current_page_count':len(new),'event_risk_cleared':False,'automatic_orders_from_headlines':False,'latency_guarantee':None}
 # A per-stock evidence list exposes exact code matches only, never inferred names.
 status['stock_events']=[{'symbol':s,'evidence_ids':[r['id'] for r in items if any(x.get('symbol')==s for x in r.get('related_stocks',[])) or r.get('symbol')==s][:12],'coverage':'partial_metadata_only','event_risk_cleared':False} for s in symbols]
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.'+str(os.getpid())+'.next');tmp.write_text(json.dumps(status,ensure_ascii=False),encoding='utf8');tmp.replace(path)
 return status

if __name__=='__main__':
 result=collect();print(json.dumps({k:v for k,v in result.items() if k not in ('items','stock_events','requested_symbols')},ensure_ascii=False))
