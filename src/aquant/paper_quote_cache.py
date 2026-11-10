"""Bounded daemon refresh for read-only paper telemetry, never execution quotes."""
import math
import threading
import time


class PaperQuoteCache:
    def __init__(self, *, ttl=15, failure_cooldown=30, max_workers=2, clock=time.monotonic):
        self.ttl=ttl
        self.failure_cooldown=failure_cooldown
        self.max_workers=max_workers
        self.clock=clock
        self._lock=threading.Lock()
        self._entries={}
        self._active=0

    def get(self, symbol, fetcher):
        """Return immediately; only unexpired quotes may change a displayed mark."""
        with self._lock:
            now=self.clock()
            if symbol not in self._entries and len(self._entries)>=256:
                removable=next((key for key,e in self._entries.items() if not e['refreshing']),None)
                if removable is not None:self._entries.pop(removable)
            e=self._entries.setdefault(symbol,{'quote':None,'expires':0,'next_try':0,'refreshing':False,'error':None,'refreshed_at':None})
            fresh=e['quote'] is not None and now<e['expires']
            if not fresh and not e['refreshing'] and now>=e['next_try'] and self._active<self.max_workers:
                e['refreshing']=True
                self._active+=1
                thread=threading.Thread(target=self._refresh,args=(symbol,fetcher),daemon=True,name='paper-mark-refresh')
                try:thread.start()
                except Exception:
                    self._active-=1;e['refreshing']=False;e['error']='quote_unavailable';e['next_try']=now+self.failure_cooldown
            return {'quote':dict(e['quote']) if fresh else None,'refreshing':e['refreshing'],'error':e['error'],'refreshed_at':e['refreshed_at'] if fresh else None}

    def _refresh(self,symbol,fetcher):
        quote=None
        try:
            raw=fetcher(symbol)
            price=raw.get('latestClose') if isinstance(raw,dict) else None
            if not isinstance(price,bool) and price is not None and math.isfinite(float(price)) and float(price)>0:
                quote=dict(raw)
        except Exception:
            pass  # Never include transport errors or credentials in telemetry.
        with self._lock:
            e=self._entries[symbol]
            now=self.clock()
            e.update(quote=quote,expires=now+self.ttl if quote is not None else 0,next_try=now+(self.ttl if quote is not None else self.failure_cooldown),refreshing=False,error=None if quote is not None else 'quote_unavailable',refreshed_at=int(time.time()) if quote is not None else None)
            self._active-=1
