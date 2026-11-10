"""Resolve display identities by exact code; never alter ledger history or trade logic."""
import re

def attach_stock_names(payload,metadata):
 master={}
 for row in metadata:
  if not isinstance(row,dict):continue
  symbol=str(row.get('thscode') or row.get('symbol') or '').strip().upper()
  name=str(row.get('name') or '').strip()
  if re.fullmatch(r'\d{6}\.(SH|SZ|BJ)',symbol) and name and name!=symbol:master[symbol]=name
 result={}
 def visit(value):
  if isinstance(value,dict):
   symbol=str(value.get('symbol') or '').strip().upper()
   name=master.get(symbol) or value.get('name')
   if re.fullmatch(r'\d{6}\.(SH|SZ|BJ)',symbol) and isinstance(name,str) and name.strip() and name.strip()!=symbol:result[symbol]=name.strip()
   for item in value.values():visit(item)
  elif isinstance(value,list):
   for item in value:visit(item)
 visit(payload)
 payload['symbol_names']=result
 return payload
