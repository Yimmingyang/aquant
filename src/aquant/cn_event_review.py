"""Public official-disclosure document identity checks and review excerpts; no orders."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlsplit,urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler
from concurrent.futures import ThreadPoolExecutor,as_completed
from html import unescape
import io,json,re,hashlib,os,sqlite3
CN=timezone(timedelta(hours=8));BASE='https://www.cninfo.com.cn';MAX_PDF=2000000
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None

def validate_pdf_url(url):
 p=urlsplit(url)
 if p.scheme!='https' or p.hostname!='static.cninfo.com.cn' or p.username or p.password or p.port not in (None,443) or p.query or p.fragment or not re.fullmatch(r'/finalpage/\d{4}-\d{2}-\d{2}/\d+\.[Pp][Dd][Ff]',p.path):raise ValueError('official_document_url_invalid')
 return url

def _post(path,params):
 if path not in ('/new/information/topSearch/query','/new/hisAnnouncement/query'):raise ValueError('endpoint')
 request=Request(BASE+path,data=urlencode(params).encode(),headers={'User-Agent':'Mozilla/5.0','Referer':BASE+'/'})
 with build_opener(NoRedirect()).open(request,timeout=8) as r:raw=r.read(1000001)
 if len(raw)>1000000:raise ValueError('metadata_size')
 return json.loads(raw)

def normal(text):return re.sub(r'[\s:：·（）()]+','',unescape(re.sub('<[^>]+>','',str(text or ''))))

def match_announcement(news,a):
 symbol=str(news.get('symbol') or '')
 if not re.fullmatch(r'(?:60\d{4}|68\d{4})\.SH|(?:00\d{4}|30\d{4})\.SZ',symbol) or a.get('secCode')!=symbol[:6]:return False
 official=normal(a.get('announcementTitle'));original=normal(news.get('title'))
 return len(official)>=6 and official in original

def review_pages(meta,pages,now,sha256,complete=True):
 text='\n'.join(pages);compact=normal(text);code=meta['symbol'][:6];name=normal(meta.get('name'))
 identity=bool(name and name in compact[:2500] and re.search(r'(?:证券|股票)代码'+code+r'(?!\d)',compact[:2500]))
 sufficient=complete and bool(pages) and all(len(normal(p))>=25 for p in pages) and len(compact)>=80
 verified=identity and sufficient
 keywords=['终止','诉讼','立案','处罚','退市','停牌','预亏','减持','风险','收购','回购','增持','预增','重大合同']
 excerpts=[]
 for page,content in enumerate(pages,1):
  for sentence in re.split(r'[。！？\n]',content):
   sentence=' '.join(sentence.split())
   if len(sentence)>5 and any(k in sentence for k in keywords):
    excerpts.append({'page':page,'text':sentence[:320],'statement_type':'negated_or_uncertain' if any(k in sentence for k in ['不存在','未发生','不涉及','无重大','尚未','可能','拟']) else 'requires_context_review'})
    if len(excerpts)>=12:break
  if len(excerpts)>=12:break
 reviewed = dict(meta,document_status='verified' if verified else 'unverified',identity_verified=identity,extraction_complete=complete,impact_status='review_required',evidence_kind='official_document_excerpt',sha256=sha256,page_count=len(pages),text_characters=len(text),available_at=now.isoformat(),review_due_at=(now+timedelta(hours=24)).isoformat(),excerpts=excerpts,numeric_mentions=re.findall(r'\d[\d,.]*\s*(?:亿元|万元|元|万股|股|%)',text)[:20],event_tags=[k for k in keywords if k in meta.get('title','')],event_risk_cleared=False,automatic_buy_veto=False,text_trusted=False)
 from aquant.cn_operating_facts import extract_operating_facts
 if verified:reviewed.update(extract_operating_facts(meta,pages,now,sha256))
 return reviewed

def _documents(symbol,news,now):
 code=symbol[:6];directory=_post('/new/information/topSearch/query',{'keyWord':code,'maxNum':5})
 exact=[r for r in directory if r.get('code')==code and re.fullmatch(r'[A-Za-z0-9]+',str(r.get('orgId') or ''))]
 if len(exact)!=1:raise ValueError('official_identity_ambiguous')
 stock=exact[0];begin=(now-timedelta(days=185)).date().isoformat();end=now.date().isoformat()
 params={'pageNum':1,'pageSize':20,'column':'sse' if symbol.endswith('.SH') else 'szse','tabName':'fulltext','stock':code+','+stock['orgId'],'searchkey':'','secid':'','plate':'','category':'','trade':'','seDate':begin+'~'+end,'sortName':'time','sortType':'desc','isHLtitle':'true'}
 raw=_post('/new/hisAnnouncement/query',params)
 rows=list(raw.get('announcements') or [])
 if not any(re.search(r'季度报告|半年度报告摘要|年度报告摘要|业绩快报',str(a.get('announcementTitle') or '')) for a in rows):
  # Two bounded exact-issuer searches, not a full-market crawler.
  for term in ['季度报告','报告摘要']:
   try:rows.extend(_post('/new/hisAnnouncement/query',dict(params,searchkey=term,pageSize=10)).get('announcements') or [])
   except Exception:pass
 from aquant.cn_official_discovery import select_documents
 return select_documents(symbol,stock,rows,news,now)


def _review(meta,now):
 from pypdf import PdfReader
 with build_opener(NoRedirect()).open(Request(validate_pdf_url(meta['url']),headers={'User-Agent':'Mozilla/5.0'}),timeout=10) as r:
  mime=r.headers.get_content_type();raw=r.read(MAX_PDF+1)
 if len(raw)>MAX_PDF or not raw.startswith(b'%PDF-') or mime not in ('application/pdf','application/octet-stream'):raise ValueError('pdf_validation_failed')
 reader=PdfReader(io.BytesIO(raw),strict=True)
 if reader.is_encrypted or not 1<=len(reader.pages)<=30:raise ValueError('pdf_page_or_encryption_limit')
 pages=[p.extract_text() or '' for p in reader.pages]
 return review_pages(meta,pages,now,hashlib.sha256(raw).hexdigest(),complete=all(len(normal(p))>=25 for p in pages))

def collect(data=Path('data'),now=None):
 now=now or datetime.now(CN);path=data/'cn-event-review-status.json'
 try:old=json.loads(path.read_text(encoding='utf8')) if path.exists() and path.stat().st_size<7500000 else {}
 except (ValueError,OSError):old={}
 news=json.loads((data/'cn-news-status.json').read_text(encoding='utf8'));items=news.get('items',[]);requested=news.get('requested_symbols',[])[:60]
 last=old.get('symbol_checks',{});held=set();repair=set()
 dbpath=data/'aquant.db'
 if dbpath.exists():
  with sqlite3.connect('file:'+str(dbpath.resolve())+'?mode=ro',uri=True) as db:
   held={r[0] for r in db.execute("SELECT p.symbol FROM paper_positions p JOIN paper_accounts a ON a.id=p.account_id WHERE a.name IN ('system-paper-router-v2','system-paper-target-scenario-2026q3')")}
   if db.execute("SELECT 1 FROM sqlite_master WHERE name='research_watchlist'").fetchone():repair={r[0] for r in db.execute("SELECT symbol FROM research_watchlist WHERE manager_id='trend_repair'")}
 from aquant.cn_repair_discovery import latest_candidates
 discovered={r['symbol'] for r in latest_candidates()}
 repair.update(discovered);requested=list(dict.fromkeys(requested+sorted(discovered)))
 def oldest(pool):return sorted(pool,key=lambda s:(last.get(s,{}).get('checked_at',''),s))
 core=oldest([s for s in requested if s in held])[:2]
 preferred=oldest([s for s in requested if s in repair and s not in core])[:1]
 other=oldest([s for s in requested if s not in held and s not in repair])[:1]
 selected=list(dict.fromkeys(core+preferred+other+oldest([s for s in requested if s not in core+preferred+other])))[:4]
 selected+=oldest([s for s in discovered if s not in selected])[:2]
 records={r['id']:r for r in old.get('items',[]) if isinstance(r,dict) and r.get('id')};errors={}
 def scan(symbol):
  rows=[];failures=[];metadata=_documents(symbol,[r for r in items if r.get('symbol')==symbol or any(x.get('symbol')==symbol for x in r.get('related_stocks',[]))],now)
  for meta in metadata:
   prior=records.get(meta['id'])
   if prior and prior.get('document_status')=='verified' and prior.get('fact_schema_version')==1 and prior.get('fact_extractor_version')=='reported-operating-facts-v2' and prior.get('title')==meta['title'] and now-datetime.fromisoformat(prior['available_at'])<timedelta(hours=24):
    rows.append(dict(prior,last_seen_at=now.isoformat(),linked_news_ids=list(dict.fromkeys(prior.get('linked_news_ids',[])+meta['linked_news_ids']))));continue
   try:
    reviewed=_review(meta,now)
    if prior and prior.get('sha256')!=reviewed.get('sha256'):reviewed['previous_document_hashes']=list(dict.fromkeys(prior.get('previous_document_hashes',[])+[prior.get('sha256')]))[-10:]
    rows.append(reviewed)
   except Exception as exc:
    rows.append(dict(meta,document_status='unverified',impact_status='review_required',error_type=type(exc).__name__,available_at=now.isoformat(),automatic_buy_veto=False,event_risk_cleared=False));failures.append(type(exc).__name__)
  return rows,failures
 with ThreadPoolExecutor(max_workers=4) as pool:
  jobs={pool.submit(scan,s):s for s in selected}
  for future in as_completed(jobs):
   s=jobs[future]
   try:
    rows,failures=future.result();last[s]={'checked_at':now.isoformat(),'status':'partial' if failures else 'ok' if rows else 'no_exact_match','matched_documents':len(rows)}
    for r in rows:records[r['id']]=r
   except Exception as exc:errors[s]=type(exc).__name__;last[s]={'checked_at':now.isoformat(),'status':'unavailable','error_type':type(exc).__name__}
 values=sorted(records.values(),key=lambda r:r.get('available_at',''),reverse=True)[:200]
 status={'checked_at':now.isoformat(),'status':'partial' if errors or any(last.get(s,{}).get('status') in ('partial','unavailable') for s in selected) else 'ok','coverage':'original_four_issuer_slots_plus_two_independent_repair_issuers_two_documents_each','poll_seconds':600,'requested_symbols':requested,'scanned_symbols':selected,'symbol_checks':last,'items':values,'verified_documents':sum(r.get('document_status')=='verified' for r in values),'event_risk_cleared':False,'automatic_buy_veto':False,'errors':errors}
 data.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.'+str(os.getpid())+'.next');tmp.write_text(json.dumps(status,ensure_ascii=False),encoding='utf8');tmp.replace(path)
 return status

if __name__=='__main__':
 r=collect();print(json.dumps({k:v for k,v in r.items() if k not in ('items','requested_symbols','symbol_checks')},ensure_ascii=False))
