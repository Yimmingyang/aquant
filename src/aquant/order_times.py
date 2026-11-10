from datetime import datetime,timezone,timedelta
CN=timezone(timedelta(hours=8))
def display(value,sqlite_utc=False):
 if not value:return None
 try:
  d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
  if d.tzinfo is None:
   if not sqlite_utc:return None
   d=d.replace(tzinfo=timezone.utc)
  return d.astimezone(CN).strftime('%Y-%m-%d %H:%M:%S')
 except (ValueError,TypeError):return None

def decorate_orders(orders,evidence):
 for row in orders:
  e=evidence.get(row['id']) or {};recorded=display(row.get('filled_at'),True)
  row['recorded_time_display']=recorded
  row['execution_time_display']=recorded if e and row.get('status')=='filled' else None
  row['quote_time_display']=display(e.get('source_time'))
  row['observation_time_display']=display(e.get('observed_at'))
  row['time_zone']='Asia/Shanghai'
 return orders
