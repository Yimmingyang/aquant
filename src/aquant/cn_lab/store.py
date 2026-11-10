"""Shared CN observations/cache. Separate database; never creates paper orders."""
from contextlib import contextmanager
from datetime import datetime,date,timezone
import hashlib,json,math,os,pathlib,sqlite3,time,zlib,threading,uuid

def clean(v):
 if isinstance(v,dict):return {str(k):clean(x) for k,x in v.items()}
 if isinstance(v,(list,tuple)):return [clean(x) for x in v]
 if isinstance(v,float):return v if math.isfinite(v) else None
 if isinstance(v,(datetime,date)):return v.isoformat()
 if hasattr(v,'item'):return clean(v.item())
 return v
def encode(v):return zlib.compress(json.dumps(clean(v),ensure_ascii=False,allow_nan=False).encode())
def decode(v):return json.loads(zlib.decompress(v))

class CNLabStore:
 def __init__(self,path=None):
  self.path=pathlib.Path(path or os.getenv('AQUANT_CN_LAB_DB','data/cn_lab.db'));self.path.parent.mkdir(parents=True,exist_ok=True)
  with self.connect() as db:
   db.executescript('''PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,body BLOB,fetched REAL,expires REAL,error TEXT);
    CREATE TABLE IF NOT EXISTS leases(key TEXT PRIMARY KEY,expires REAL,owner TEXT);
    CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY,day TEXT,at TEXT,body BLOB);
    CREATE TABLE IF NOT EXISTS shadow(account TEXT,day TEXT,created_at TEXT,body BLOB,PRIMARY KEY(account,day));
    CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY,day TEXT,account TEXT,kind TEXT,created_at TEXT,body BLOB,UNIQUE(day,account,kind));''')
   if 'owner' not in {r[1] for r in db.execute('PRAGMA table_info(leases)')}:db.execute('ALTER TABLE leases ADD COLUMN owner TEXT')
 @contextmanager
 def connect(self):
  db=sqlite3.connect(self.path,timeout=8);db.row_factory=sqlite3.Row
  try:yield db;db.commit()
  finally:db.close()
 def peek(self,key,now=None):
  now=time.time() if now is None else now
  with self.connect() as db:r=db.execute('SELECT * FROM cache WHERE key=?',(key,)).fetchone()
  if not r:return None
  return {'data':decode(r['body']),'meta':{'fetched_at':datetime.fromtimestamp(r['fetched'],timezone.utc).isoformat(),'cache_age_seconds':max(0,now-r['fetched']),'stale':now>=r['expires'],'error':r['error']}}
 def cached(self,key,fetch,ttl,now=None):
  now=time.time() if now is None else now;old=self.peek(key,now)
  if old and not old['meta']['stale']:return old
  owner=uuid.uuid4().hex;stop=threading.Event()
  with self.connect() as db:
   db.execute('DELETE FROM leases WHERE key=? AND expires<=?',(key,now))
   try:db.execute('INSERT INTO leases VALUES(?,?,?)',(key,now+90,owner))
   except sqlite3.IntegrityError:raise RuntimeError('shared_source_refresh_in_progress') from None
  def renew():
   while not stop.wait(20):
    try:
     with self.connect() as db:db.execute('UPDATE leases SET expires=? WHERE key=? AND owner=?',(time.time()+90,key,owner))
    except sqlite3.Error:pass
  threading.Thread(target=renew,daemon=True,name='cn-cache-lease').start()
  try:
   data=fetch();stamp=time.time() if now>1e9 else now
   with self.connect() as db:
    db.execute('BEGIN IMMEDIATE')
    lease=db.execute('SELECT owner FROM leases WHERE key=?',(key,)).fetchone()
    if not lease or lease['owner']!=owner:raise RuntimeError('shared_source_lease_lost')
    db.execute('INSERT OR REPLACE INTO cache VALUES(?,?,?,?,NULL)',(key,encode(data),stamp,stamp+ttl))
   return self.peek(key,stamp)
  except Exception:
   with self.connect() as db:db.execute('UPDATE cache SET error=? WHERE key=? AND EXISTS(SELECT 1 FROM leases WHERE key=? AND owner=?)',('source_unavailable',key,key,owner))
   raise RuntimeError('shared_source_unavailable') from None
  finally:
   stop.set()
   with self.connect() as db:db.execute('DELETE FROM leases WHERE key=? AND owner=?',(key,owner))
 def record_snapshot(self,payload):
  day=str(payload.get('session',{}).get('trading_day') or str(payload['asof'])[:10])
  with self.connect() as db:
   c=db.execute('INSERT INTO snapshots(day,at,body) VALUES(?,?,?)',(day,payload['asof'],encode(payload)))
   db.execute('DELETE FROM snapshots WHERE id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT 2000)')
   return c.lastrowid
 def state(self):
  with self.connect() as db:r=db.execute('SELECT body FROM snapshots ORDER BY id DESC LIMIT 1').fetchone()
  return decode(r['body']) if r else {'status':'warming','missing':['Shared collector has not completed a source refresh.']}
 snapshot=state
 def snapshot_for_day(self,day):
  with self.connect() as db:r=db.execute('SELECT body FROM snapshots WHERE day=? ORDER BY id DESC LIMIT 1',(str(day),)).fetchone()
  return decode(r['body']) if r else None
 def shadow(self,account,day,payload):
  with self.connect() as db:db.execute('INSERT OR IGNORE INTO shadow VALUES(?,?,?,?)',(str(account),str(day),datetime.now(timezone.utc).isoformat(),encode(payload)))
 def shadows(self,account=None,day=None):
  sql='SELECT * FROM shadow WHERE 1=1';args=[]
  if account is not None:sql+=' AND account=?';args.append(str(account))
  if day is not None:sql+=' AND day=?';args.append(str(day))
  with self.connect() as db:rows=db.execute(sql+' ORDER BY day DESC LIMIT 30',args).fetchall()
  return [{'account':r['account'],'date':r['day'],'created_at':r['created_at'],'payload':decode(r['body'])} for r in rows]
 def save_report(self,day,account,payload):
  kind=payload.get('kind','daily');key=hashlib.sha256(f'{day}|{account}|{kind}'.encode()).hexdigest()[:24]
  stamp=datetime.now(timezone.utc).isoformat();body={**payload,'id':key,'created_at':stamp}
  with self.connect() as db:db.execute('INSERT OR IGNORE INTO reports VALUES(?,?,?,?,?,?)',(key,str(day),str(account),kind,stamp,encode(body)))
  return self.report(key)
 def reports(self):
  with self.connect() as db:rows=db.execute('SELECT id,day as date,account,kind,created_at FROM reports ORDER BY day DESC,account LIMIT 120').fetchall()
  return [dict(r) for r in rows]
 def report(self,key):
  if not isinstance(key,str) or len(key)!=24 or any(c not in '0123456789abcdef' for c in key):raise ValueError('Invalid report id')
  with self.connect() as db:r=db.execute('SELECT body FROM reports WHERE id=?',(key,)).fetchone()
  if not r:raise LookupError('Report unavailable')
  return decode(r['body'])
