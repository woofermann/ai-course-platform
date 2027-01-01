import sqlite3,json,time,sys
from curriculum import MODULES
import google_sync
from app import DB
if not google_sync.BOOKS: sys.exit('Задайте COURSE_GOOGLE_BOOKS')
params=','.join('?' for _ in google_sync.BOOKS)
mods={x['id']:x for x in MODULES}; db=DB
with sqlite3.connect(db) as c:
 c.row_factory=sqlite3.Row
 records=[dict(r) for r in c.execute(f"select w.*,u.email from work w join users u on u.id=w.user_id where u.email in ({params}) and not exists (select 1 from sheet_sync s where s.user_id=w.user_id and s.module=w.module and s.revision=w.revision and s.status='synced') order by u.email,w.module",tuple(google_sync.BOOKS))]
for r in records:
 m=mods[r['module']]
 try:
  for attempt in range(4):
   try:
    status,detail=google_sync.write(r['email'],r['module'],r['revision'],json.loads(r['body']),r['status'],dict(m['fields']),m['title'],m['lesson']);break
   except Exception as e:
    if getattr(e,'code',None)!=429 or attempt==3:raise
    print('Google limit: retry in 65 seconds',flush=True);time.sleep(65)
  time.sleep(2)
 except Exception as e:status='pending';detail='Не удалось подтвердить запись в Google-таблице';print(r['email'],r['module'],'ERROR',type(e).__name__,str(e)[:100],flush=True)
 with sqlite3.connect(db,timeout=10) as c:
  current=c.execute('select revision from work where user_id=? and module=?',(r['user_id'],r['module'])).fetchone()
  if current and current[0]==r['revision']:
   c.execute('insert into sheet_sync values(?,?,?,?,?,?) on conflict(user_id,module) do update set revision=excluded.revision,status=excluded.status,detail=excluded.detail,updated=excluded.updated',(r['user_id'],r['module'],r['revision'],status,detail,int(time.time())))
 print(r['email'],r['module'],status,flush=True)
