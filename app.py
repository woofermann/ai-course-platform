import argparse, csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, time, urllib.request, urllib.error
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from http.cookies import SimpleCookie
from curriculum import LESSONS,MODULES,STEPS,ACCEPTANCE,QUIZ,POLLS
from materials import MATERIALS
from course_copy import GUIDES, LESSON_NOTES
from management_os import MANAGEMENT_OS, THEORY_LINKS
from lesson_quizzes import LESSON_QUIZZES
from course_v3.curriculum import DATA as COURSE_V3, MODULES as V3_MODULES, QUIZZES as V3_QUIZZES
def quiz_key(lesson):
    return "basic-"+lesson if lesson in ("06","07","08") else lesson

V3_MOD={m['id']:m for m in V3_MODULES}
ROOT=Path(__file__).parent
DB=Path(os.environ.get('COURSE_DB',str(ROOT/'data/course.sqlite3')))
MOD={m['id']:m for m in MODULES}
@contextmanager
def db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=10000')
    try:
        with c: yield c
    finally:c.close()
def now():return int(time.time())
def hashpw(p,s):return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),310000).hex()
def activity_identity(value):return re.sub(r'[^\w]+','',str(value or '').casefold().replace('ё','е'),flags=re.UNICODE)
def normalize_activity_map(body,candidates=''):
    try:
        existing=json.loads(body.get('activities','[]'))
        if isinstance(existing,list):
            rows=[{key:str(row.get(key,'')).strip() for key in ('area','task','frequency','time','current','difficulty','desired')} for row in existing if isinstance(row,dict)]
            notes=str(body.get('notes','')).strip();by_name={activity_identity(row['task']):i for i,row in enumerate(rows) if activity_identity(row['task'])}
            for task in [x.strip() for x in re.split(r'[;\n]+',str(candidates or '')) if x.strip()]:
                key=activity_identity(task)
                if key and key not in by_name:by_name[key]=len(rows);rows.append({'area':'','task':task,'frequency':'','time':'','current':'','difficulty':'','desired':''})
            return rows,notes
    except (ValueError,TypeError):pass
    raw_tasks=[x.strip(' •-\t') for x in str(body.get('task','')).splitlines() if x.strip()]
    rows=[];by_name={}
    for task in raw_tasks:
        key=activity_identity(task)
        if key and key not in by_name:
            by_name[key]=len(rows);rows.append({'area':'','task':task,'frequency':'','time':'','current':'','difficulty':'','desired':''})
    notes=[str(body.get('notes','')).strip()] if str(body.get('notes','')).strip() else []
    labels={'direction':'area','frequency':'frequency','time':'time','current':'current','difficulty':'difficulty','desired':'desired'}
    def assign(key,value,field):
        current=rows[key].get(field,'')
        if not current:rows[key][field]=value.strip()
        elif current.strip()!=value.strip():notes.append(f'{field}: {raw_tasks[key] if key<len(raw_tasks) else "дело"} — {value.strip()}')
    for source,target in labels.items():
        raw=str(body.get(source,'')).strip()
        if not raw:continue
        parts=[x.strip() for x in raw.splitlines() if x.strip()]
        if raw_tasks and len(parts)==len(raw_tasks):
            for idx,value in enumerate(parts):
                key=activity_identity(raw_tasks[idx])
                if key in by_name:assign(by_name[key],value,target)
            continue
        pieces=[x.strip() for x in re.split(r'[;\n]+',raw) if x.strip()]
        matched=0
        for piece in pieces:
            if ':' not in piece:continue
            name,value=piece.split(':',1);name_key=activity_identity(name)
            candidates_found=[key for key in by_name if name_key and (name_key in key or key in name_key)]
            if len(candidates_found)==1:
                assign(by_name[candidates_found[0]],value,target);matched+=1
        if not matched:notes.append(f'{source}: {raw}')
        else:
            unmatched=[p for p in pieces if ':' not in p]
            if unmatched:notes.append(f'{source}: '+'; '.join(unmatched))
    extras=[x.strip() for x in re.split(r'[;\n]+',str(candidates or '')) if x.strip()]
    for task in extras:
        key=activity_identity(task)
        if key and key not in by_name:
            by_name[key]=len(rows);rows.append({'area':'','task':task,'frequency':'','time':'','current':'','difficulty':'','desired':''})
    return rows,'\n\n'.join(dict.fromkeys(notes))
def setup():
    with db() as c:
        c.executescript('''PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('teacher','student')),salt TEXT NOT NULL,pw TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),csrf TEXT NOT NULL,expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS work(user_id INTEGER REFERENCES users(id),module TEXT,body TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'draft',revision INTEGER NOT NULL DEFAULT 1,updated INTEGER,PRIMARY KEY(user_id,module));
        CREATE TABLE IF NOT EXISTS participant_facts(user_id INTEGER REFERENCES users(id),fact TEXT,value TEXT NOT NULL,source_module TEXT NOT NULL,source_revision INTEGER NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(user_id,fact));
        CREATE TABLE IF NOT EXISTS sheet_sync(user_id INTEGER,module TEXT,revision INTEGER,status TEXT NOT NULL DEFAULT 'pending',detail TEXT,updated INTEGER NOT NULL,PRIMARY KEY(user_id,module));
        CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY,user_id INTEGER,module TEXT,revision INTEGER,body TEXT,status TEXT,created INTEGER);
        CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY,user_id INTEGER,module TEXT,revision INTEGER,teacher_id INTEGER,status TEXT,comment TEXT,created INTEGER);
        CREATE TABLE IF NOT EXISTS live(id INTEGER PRIMARY KEY CHECK(id=1),module TEXT,active INTEGER,show_results INTEGER,deadline INTEGER); INSERT OR IGNORE INTO live VALUES(1,'2.1',0,0,0);
        CREATE TABLE IF NOT EXISTS poll(user_id INTEGER,question TEXT,answer INTEGER,PRIMARY KEY(user_id,question));
        CREATE TABLE IF NOT EXISTS quiz(user_id INTEGER PRIMARY KEY,answers TEXT,score INTEGER,attempts INTEGER);
        CREATE TABLE IF NOT EXISTS lesson_quiz(user_id INTEGER NOT NULL,lesson TEXT NOT NULL,answers TEXT NOT NULL,score INTEGER NOT NULL,attempts INTEGER NOT NULL,PRIMARY KEY(user_id,lesson));
        CREATE TABLE IF NOT EXISTS checks(user_id INTEGER,criterion TEXT,status TEXT,evidence TEXT,PRIMARY KEY(user_id,criterion));
        CREATE TABLE IF NOT EXISTS materials(module TEXT PRIMARY KEY, slides TEXT NOT NULL, updated INTEGER, teacher_id INTEGER REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor INTEGER,event TEXT,detail TEXT,created INTEGER);''')
        if 'active' not in [r[1] for r in c.execute('PRAGMA table_info(users)')]:
            c.execute('ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1')
        c.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version TEXT PRIMARY KEY, applied INTEGER NOT NULL)')
        if not c.execute("SELECT 1 FROM schema_migrations WHERE version='single-owner-facts-v3'").fetchone():
            def migrated_save(uid,module,body,status='draft'):
                old=c.execute('SELECT revision FROM work WHERE user_id=? AND module=?',(uid,module)).fetchone();revision=(old['revision'] if old else 0)+1;raw=json.dumps(body,ensure_ascii=False,sort_keys=True)
                c.execute('INSERT INTO work VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,module) DO UPDATE SET body=excluded.body,status=excluded.status,revision=excluded.revision,updated=excluded.updated',(uid,module,raw,status,revision,now()))
                c.execute('INSERT INTO revisions(user_id,module,revision,body,status,created) VALUES(?,?,?,?,?,?)',(uid,module,revision,raw,status,now()))
            for user in c.execute("SELECT id FROM users WHERE role='student'").fetchall():
                uid=user['id']
                # The activity map owns activity details; the selected task is a reference to one row.
                inventory=c.execute('SELECT body,status FROM work WHERE user_id=? AND module=\'1.3\'',(uid,)).fetchone();activities=json.loads(inventory['body']) if inventory else {}
                row=c.execute('SELECT body,status FROM work WHERE user_id=? AND module=\'1.4\'',(uid,)).fetchone();choice=json.loads(row['body']) if row else {}
                candidates=str(choice.pop('candidates','')).strip();comparison=str(choice.pop('comparison','')).strip()
                rows,notes=normalize_activity_map(activities,candidates)
                if inventory or rows or notes:
                    normalized={'activities':json.dumps(rows,ensure_ascii=False),'notes':notes}
                    if not inventory or normalized!=activities:migrated_save(uid,'1.3',normalized,inventory['status'] if inventory else 'draft')
                if row and (candidates or comparison):
                    if comparison:choice['choice_note']=comparison
                    migrated_save(uid,'1.4',choice,row['status'])
                # Move repeated restrictions and service facts to the module that owns each fact.
                for module,source_key,target_module,target_key in [('2.3','limits','2.2','limits'),('3.5','problem','3.1','problem'),('3.5','user','3.1','user'),('3.5','value','3.1','value')]:
                    src=c.execute('SELECT body,status FROM work WHERE user_id=? AND module=?',(uid,module)).fetchone()
                    if not src:continue
                    sb=json.loads(src['body']);value=str(sb.get(source_key,'')).strip()
                    if not value:continue
                    dst=c.execute('SELECT body,status FROM work WHERE user_id=? AND module=?',(uid,target_module)).fetchone();target=json.loads(dst['body']) if dst else {};existing=str(target.get(target_key,'')).strip()
                    if value!=existing:target[target_key]=(existing+'\n\n'+value).strip() if existing else value;migrated_save(uid,target_module,target,dst['status'] if dst else 'draft')
                    sb.pop(source_key,None);migrated_save(uid,module,sb,src['status'])
            c.execute("INSERT INTO schema_migrations VALUES('single-owner-facts-v3',?)",(now(),))
        for r in c.execute("SELECT w.user_id,w.module,w.revision,w.body FROM work w JOIN users u ON u.id=w.user_id WHERE u.role='student'").fetchall():
            set_facts(c,r['user_id'],r['module'],json.loads(r['body']),r['revision'])
            c.execute('INSERT OR IGNORE INTO sheet_sync VALUES(?,?,?,\'not_configured\',?,?)',(r['user_id'],r['module'],r['revision'],'Google Sheets connection is not configured',now()))
def add_user(email,name,role,password):
    salt=secrets.token_hex(16)
    with db() as c:c.execute('INSERT INTO users(email,name,role,salt,pw) VALUES(?,?,?,?,?)',(email.strip().lower(),name,role,salt,hashpw(password,salt)))
def audit(c,actor,event,detail):c.execute('INSERT INTO audit(actor,event,detail,created) VALUES(?,?,?,?)',(actor,event,detail,now()))
def rowdict(r):return dict(r) if r else None
def workrows(c,uid):
    out=[]
    for r in c.execute('SELECT * FROM work WHERE user_id=?',(uid,)):
        d=dict(r);d['body']=json.loads(d['body']);d['reviews']=[dict(x) for x in c.execute('SELECT status,comment,revision,created FROM reviews WHERE user_id=? AND module=? ORDER BY id DESC',(uid,d['module']))];out.append(d)
    return out
def set_facts(c,uid,module,body,revision):
    from curriculum import FACT_FIELDS
    for key,fact in FACT_FIELDS.get(module,{}).items():
        value=str(body.get(key,'')).strip()
        if value:
            c.execute('INSERT INTO participant_facts VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,fact) DO UPDATE SET value=excluded.value,source_module=excluded.source_module,source_revision=excluded.source_revision,updated=excluded.updated',(uid,fact,value,module,revision,now()))
        else:c.execute('DELETE FROM participant_facts WHERE user_id=? AND fact=? AND source_module=?',(uid,fact,module))
def sync_google_sheet(email,module,revision,body,status):
    try:
        import google_sync
        m=MOD[module]
        return google_sync.write(email,module,revision,body,status,dict(m['fields']),m['title'],m['lesson'])
    except Exception:
        import traceback
        traceback.print_exc()
        return ('pending','Ответ сохранён в платформе; запись в Google-таблицу ожидает повтора')
class APIError(Exception):
    def __init__(self,status,message):self.status=status;self.message=message
class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):super().log_message(fmt,*args)
    def respond(self,status,data,ctype='application/json; charset=utf-8',headers=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.end_headers();self.wfile.write(data)
    def readbody(self):
        n=int(self.headers.get('Content-Length','0'))
        if n>1000000:raise APIError(413,'Слишком большой запрос')
        try:
            x=json.loads(self.rfile.read(n) or b'{}');assert isinstance(x,dict);return x
        except (ValueError,AssertionError):raise APIError(400,'Некорректный JSON')
    def user(self,c):
        cookie=SimpleCookie(self.headers.get('Cookie',''));token=cookie['session'].value if 'session' in cookie else ''
        r=c.execute('SELECT u.id,u.email,u.name,u.role,s.csrf,s.token FROM users u JOIN sessions s ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1',(token,now())).fetchone()
        if not r:raise APIError(401,'Войдите в систему')
        return dict(r)
    def require_teacher(self,u):
        if u['role']!='teacher':raise APIError(403,'Недостаточно прав')
    def project_zip(self,method):
        from zipfile import ZipFile, BadZipFile
        from io import BytesIO

        with db() as c:
            user=self.user(c)
            if user['role']!='student':
                raise APIError(403,'Архив доступен в кабинете участницы')
            c.execute('CREATE TABLE IF NOT EXISTS project_zip (user_id INTEGER PRIMARY KEY REFERENCES users(id), archive BLOB NOT NULL)')
            if method=='GET':
                row=c.execute('SELECT archive FROM project_zip WHERE user_id=?',(user['id'],)).fetchone()
                if not row:
                    raise APIError(404,'Архив ещё не загружен')
                return self.respond(200,row['archive'],'application/zip',headers={'Content-Disposition':'attachment; filename="course-project.zip"'})
            if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),user['csrf']):
                raise APIError(403,'Недействительная сессия')
            try:
                size=int(self.headers.get('Content-Length','0'))
            except ValueError:
                raise APIError(400,'Не удалось прочитать файл')
            if not 0<size<=20*1024*1024:
                raise APIError(400,'Выберите ZIP размером до 20 МБ')
            archive=self.rfile.read(size)
            try:
                with ZipFile(BytesIO(archive)) as uploaded:
                    if not any(not entry.is_dir() for entry in uploaded.infolist()):
                        raise BadZipFile()
            except BadZipFile:
                raise APIError(400,'Выберите ZIP с файлами приложения')
            c.execute('INSERT INTO project_zip VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET archive=excluded.archive',(user['id'],archive))
            c.commit()
            return self.respond(200,{'ok':True})
    def route(self,method):
        p=urlparse(self.path).path
        if method=='GET' and p=='/course-v3.css':return self.respond(200,(ROOT/'static/v3.css').read_bytes(),'text/css; charset=utf-8')
        if method=='GET' and p=='/presentations/management_os_v01.pdf':
            return self.respond(200,(ROOT/'static/presentations/management_os_v01.pdf').read_bytes(),'application/pdf')
        if method=='GET' and p.startswith('/presentations/foundation-') and p.endswith('.png'):
            name=p.rsplit('/',1)[-1]
            if name in {f'foundation-{n:02}.png' for n in range(1,19)}:
                return self.respond(200,(ROOT/'static/presentations'/name).read_bytes(),'image/png')
        if method=='GET' and p.startswith('/presentations/management-') and p.endswith('.png'):
            name=p.rsplit('/',1)[-1]
            if name in {f'management-{n:02}.png' for n in range(1,29)}:
                return self.respond(200,(ROOT/'static/presentations'/name).read_bytes(),'image/png')
        if method=='GET' and p in ('/','/app.js','/style.css','/course-v3','/course-v3.js'):
            if p in ('/course-v3','/course-v3.js'):
                name='v3.html' if p=='/course-v3' else 'v3.js';ctype='text/html; charset=utf-8' if p=='/course-v3' else 'text/javascript; charset=utf-8';return self.respond(200,(ROOT/'static'/name).read_bytes(),ctype)
        if method=='GET' and p in ('/','/app.js','/style.css'):
            f=ROOT/'static'/({'/':'index.html','/app.js':'app.js','/style.css':'style.css'}[p]);return self.respond(200,f.read_bytes(),{'/':'text/html; charset=utf-8','/app.js':'text/javascript; charset=utf-8','/style.css':'text/css; charset=utf-8'}[p])
        if method=='GET' and p=='/api/health':return self.respond(200,{'ok':True,'version':'0.3.1-pilot'})
        if not p.startswith('/api/'):raise APIError(404,'Не найдено')
        if p=='/api/project-zip':
            return self.project_zip(method)
        b=self.readbody() if method=='POST' else {}
        with db() as c:
            if p=='/api/login' and method=='POST':
                # Local pilot: short in-process per-IP throttle; production requires proxy-level rate limits.
                ip=self.client_address[0];t=time.monotonic();attempts=LOGIN_ATTEMPTS.setdefault(ip,[]);attempts[:]=[x for x in attempts if t-x<60]
                if len(attempts)>=10:raise APIError(429,'Слишком много попыток. Повторите через минуту.')
                attempts.append(t)
                r=c.execute('SELECT * FROM users WHERE email=?',(str(b.get('email','')).strip().lower(),)).fetchone();pw=str(b.get('password',''))
                if not r or not r['active'] or len(pw)>500 or not hmac.compare_digest(hashpw(pw,r['salt']),r['pw']):raise APIError(401,'Неверный email или пароль')
                token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24);c.execute('DELETE FROM sessions WHERE expires<?',(now(),));c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(token,r['id'],csrf,now()+86400));c.commit();attempts.clear()
                return self.respond(200,{'ok':True},headers={'Set-Cookie':f'session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=86400'+('; Secure' if SECURE else '')})
            u=self.user(c);uid=u['id']
            if method=='POST' and not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),u['csrf']):raise APIError(403,'Недействительная сессия')
            if p=='/api/v3/bootstrap' and method=='GET':
                c.execute('CREATE TABLE IF NOT EXISTS v3_work(user_id INTEGER NOT NULL,module TEXT NOT NULL,body TEXT NOT NULL,status TEXT NOT NULL DEFAULT "draft",revision INTEGER NOT NULL,updated INTEGER NOT NULL,sync TEXT,PRIMARY KEY(user_id,module))')
                c.execute('CREATE TABLE IF NOT EXISTS v3_quiz(user_id INTEGER NOT NULL,lesson TEXT NOT NULL,answers TEXT NOT NULL,score INTEGER NOT NULL,attempts INTEGER NOT NULL,PRIMARY KEY(user_id,lesson))')
                mine={r['module']:{'body':json.loads(r['body']),'status':r['status'],'revision':r['revision'],'sync':r['sync'] or 'Пока нет сохранённых ответов','updated':r['updated']} for r in c.execute('SELECT * FROM v3_work WHERE user_id=?',(uid,))}
                quizrows={key:{'answers':json.loads(r['answers']),'score':r['score'],'attempts':r['attempts']} for r in c.execute('SELECT * FROM v3_quiz WHERE user_id=?',(uid,)) if (key:=r['lesson'].removeprefix('basic-')) in V3_QUIZZES and r['lesson']==quiz_key(key)}
                quizzes={lesson:[{'q':q,'options':opts,'correct':correct,'why':why} for q,opts,correct,why in qs] for lesson,qs in V3_QUIZZES.items()}
                students=[]
                if u['role']=='teacher':
                    for student in c.execute("SELECT id,name,email FROM users WHERE role='student' AND active=1"):
                        sw={r['module']:{'body':json.loads(r['body']),'status':r['status'],'revision':r['revision'],'sync':r['sync'],'updated':r['updated']} for r in c.execute('SELECT * FROM v3_work WHERE user_id=?',(student['id'],))}
                        if sw:students.append({'name':student['name'],'email':student['email'],'work':sw})
                return self.respond(200,{'title':COURSE_V3['title'],'description':COURSE_V3['description'],'lessons':COURSE_V3['lessons'],'quizzes':quizzes,'work':mine,'quizResults':quizrows,'csrf':u['csrf'],'user':{'name':u['name'],'email':u['email'],'role':u['role']},'students':students})
            if p=='/api/v3/work' and method=='POST':
                module=str(b.get('module',''));body=b.get('body');expected=b.get('revision',0)
                if u['role']!='student' or module not in V3_MOD or not isinstance(body,dict):raise APIError(400,'Некорректная запись новой программы')
                allowed={key for key,_ in V3_MOD[module]['fields']}
                if set(body)-allowed or any(not isinstance(value,str) or len(value)>30000 for value in body.values()):raise APIError(400,'Проверьте поля и длину ответа')
                old=c.execute('SELECT * FROM v3_work WHERE user_id=? AND module=?',(uid,module)).fetchone()
                if expected!=(old['revision'] if old else 0):raise APIError(409,'Запись изменилась. Обновите страницу перед сохранением.')
                revision=(old['revision'] if old else 0)+1;raw=json.dumps(body,ensure_ascii=False,sort_keys=True);status='draft';sync='Ответ сохранён в платформе; проверяем личную Google-таблицу'
                c.execute('INSERT INTO v3_work(user_id,module,body,status,revision,updated,sync) VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,module) DO UPDATE SET body=excluded.body,status=excluded.status,revision=excluded.revision,updated=excluded.updated,sync=excluded.sync',(uid,module,raw,status,revision,now(),sync));c.commit()
                try:
                    from google_sync import write as sheet_write
                    fields={key:title for key,title in V3_MOD[module]['fields']}
                    result,detail=sheet_write(u['email'],module,revision,body,status,fields,V3_MOD[module]['title'],'Занятие '+V3_MOD[module]['lesson'])
                    sync='Записано и проверено в Google-таблице' if result=='synced' else 'Ответ сохранён в платформе. Google-таблица не подключена к этому аккаунту.' if result=='not_configured' else 'Ответ сохранён в платформе; запись в Google-таблицу ожидает повтора.'
                except Exception:
                    sync='Ответ сохранён в платформе; не удалось подтвердить запись в Google-таблице.'
                c.execute('UPDATE v3_work SET sync=? WHERE user_id=? AND module=?',(sync,uid,module));c.commit()
                return self.respond(200,{'ok':True,'revision':revision,'sync':sync})
            if p=='/api/v3/quiz' and method=='POST':
                lesson=str(b.get('lesson',''));answers=b.get('answers')
                if u['role']!='student' or lesson not in V3_QUIZZES or not isinstance(answers,list) or len(answers)!=5 or any(type(x) is not int or x not in range(3) for x in answers):raise APIError(400,'Ответьте на все пять вопросов')
                questions=V3_QUIZZES[lesson];score=sum(answer==question[2] for answer,question in zip(answers,questions));old=c.execute('SELECT attempts FROM v3_quiz WHERE user_id=? AND lesson=?',(uid,quiz_key(lesson))).fetchone();attempts=(old['attempts'] if old else 0)+1
                c.execute('INSERT INTO v3_quiz VALUES(?,?,?,?,?) ON CONFLICT(user_id,lesson) DO UPDATE SET answers=excluded.answers,score=excluded.score,attempts=excluded.attempts',(uid,quiz_key(lesson),json.dumps(answers),score,attempts));c.commit()
                return self.respond(200,{'answers':answers,'score':score,'attempts':attempts,'total':5})
            if p=='/api/logout' and method=='POST':
                c.execute('DELETE FROM sessions WHERE token=?',(u['token'],));c.commit();return self.respond(200,{'ok':True},headers={'Set-Cookie':'session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict'})
            if p=='/api/bootstrap' and method=='GET':
                quiz=[{k:v for k,v in q.items() if k not in ('correct','why')} for q in QUIZ]
                from curriculum import FACT_LABELS
                return self.respond(200,{'user':{k:v for k,v in u.items() if k!='token'},'lessons':LESSONS,'modules':MODULES,'guides':GUIDES,'lessonNotes':LESSON_NOTES,'managementOS':MANAGEMENT_OS,'theoryLinks':THEORY_LINKS,'materials':{**MATERIALS,**{r['module']:json.loads(r['slides']) for r in c.execute('SELECT module,slides FROM materials')}},'steps':STEPS,'acceptance':ACCEPTANCE,'quiz':quiz,'polls':POLLS,'work':workrows(c,uid),'facts':{r['fact']:{'label':FACT_LABELS.get(r['fact'],r['fact']),'value':r['value'],'module':r['source_module'],'revision':r['source_revision']} for r in c.execute('SELECT * FROM participant_facts WHERE user_id=?',(uid,))},'sheetSync':{r['module']:{'status':r['status'],'detail':r['detail'],'updated':r['updated']} for r in c.execute('SELECT * FROM sheet_sync WHERE user_id=?',(uid,))},'googleSyncConfigured':bool(u['email'].lower() in __import__('google_sync').BOOKS),'checks':[dict(r) for r in c.execute('SELECT * FROM checks WHERE user_id=?',(uid,))],'live':rowdict(c.execute('SELECT * FROM live').fetchone()),'quizResult':self.quizresult(c,uid),'lesson3Quiz':self.lesson3result(c,uid),'lessonQuizzes':{lesson:[{'q':q,'options':options} for q,options,correct,why in qs] for lesson,qs in LESSON_QUIZZES.items()},'lessonQuizResults':{lesson:self.lessonquizresult(c,uid,lesson) for lesson in LESSON_QUIZZES},'pollAnswers':{r['question']:r['answer'] for r in c.execute('SELECT * FROM poll WHERE user_id=?',(uid,))}})
            if p=='/api/live' and method=='GET':
                live=dict(c.execute('SELECT * FROM live').fetchone());out={'live':live,'slides':json.loads(saved['slides']) if (saved:=c.execute('SELECT slides FROM materials WHERE module=?',(live['module'],)).fetchone()) else MATERIALS[live['module']]}
                if u['role']=='teacher' or live['show_results']:
                    out['polls']={qid:[c.execute('SELECT COUNT(*) FROM poll WHERE question=? AND answer=?',(qid,i)).fetchone()[0] for i in range(len(opts))] for qid,_,opts in POLLS};out['quizCount']=c.execute('SELECT COUNT(*) FROM quiz').fetchone()[0]
                return self.respond(200,out)
            if p=='/api/materials' and method=='POST':
                self.require_teacher(u);m=b.get('module');slides=b.get('slides')
                if m not in MOD or not isinstance(slides,list) or not 1<=len(slides)<=30:raise APIError(400,'Некорректные материалы')
                for slide in slides:
                    if not isinstance(slide,dict) or set(slide)!={'title','points','example'} or not isinstance(slide['title'],str) or not 1<=len(slide['title'].strip())<=250 or not isinstance(slide['points'],list) or not 1<=len(slide['points'])<=12 or any(not isinstance(x,str) or not 1<=len(x.strip())<=1000 for x in slide['points']) or not isinstance(slide['example'],str) or len(slide['example'])>4000:raise APIError(400,'Проверьте заголовок, тезисы и пример слайда')
                c.execute('INSERT INTO materials VALUES(?,?,?,?) ON CONFLICT(module) DO UPDATE SET slides=excluded.slides,updated=excluded.updated,teacher_id=excluded.teacher_id',(m,json.dumps(slides,ensure_ascii=False),now(),uid));audit(c,uid,'materials_updated',m);c.commit();return self.respond(200,{'ok':True})
            if p=='/api/work' and method=='POST':
                m=str(b.get('module',''));body=b.get('body');submit=b.get('submit') is True
                if u['role']!='student' or m not in MOD or not isinstance(body,dict):raise APIError(400,'Некорректное задание')
                allowed={k for k,_ in MOD[m]['fields']}|{'source_module','source_revision'}
                if any(k not in allowed or not isinstance(v,str) or len(v)>30000 for k,v in body.items()):raise APIError(400,'Некорректные поля')
                src=body.get('source_module','');rev=body.get('source_revision','')
                if src:
                    if src not in MOD or tuple(map(int,src.split('.'))) >= tuple(map(int,m.split('.'))) or not rev.isdigit() or not c.execute('SELECT 1 FROM revisions WHERE user_id=? AND module=? AND revision=?',(uid,src,int(rev))).fetchone():raise APIError(400,'Исходный результат не найден')
                old=c.execute('SELECT * FROM work WHERE user_id=? AND module=?',(uid,m)).fetchone();expected=b.get('revision',0)
                if expected!=(old['revision'] if old else 0):raise APIError(409,'Работа изменилась. Обновите страницу перед сохранением.')
                if submit and not any(v.strip() for k,v in body.items() if k not in ('source_module','source_revision')):raise APIError(400,'Заполните результат')
                raw=json.dumps(body,ensure_ascii=False,sort_keys=True);status='submitted' if submit else 'draft'
                if old and old['body']==raw and (not submit or old['status']=='submitted'):
                    set_facts(c,uid,m,body,old['revision']);c.commit();sync_status,sync_detail=sync_google_sheet(u['email'],m,old['revision'],body,old['status']);c.execute('INSERT INTO sheet_sync VALUES(?,?,?, ?,?,?) ON CONFLICT(user_id,module) DO UPDATE SET revision=excluded.revision,status=excluded.status,detail=excluded.detail,updated=excluded.updated',(uid,m,old['revision'],sync_status,sync_detail,now()));c.commit();return self.respond(200,{'revision':old['revision'],'status':old['status'],'sheetSync':{'status':sync_status,'detail':sync_detail}})
                rev=(old['revision'] if old else 0)+1
                c.execute('INSERT INTO work VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,module) DO UPDATE SET body=excluded.body,status=excluded.status,revision=excluded.revision,updated=excluded.updated',(uid,m,raw,status,rev,now()));c.execute('INSERT INTO revisions(user_id,module,revision,body,status,created) VALUES(?,?,?,?,?,?)',(uid,m,rev,raw,status,now()));set_facts(c,uid,m,body,rev);c.execute('INSERT INTO sheet_sync VALUES(?,?,? ,\'pending\',?,?) ON CONFLICT(user_id,module) DO UPDATE SET revision=excluded.revision,status=excluded.status,detail=excluded.detail,updated=excluded.updated',(uid,m,rev,'Запись ожидает подтверждения',now()));c.commit();sync_status,sync_detail=sync_google_sheet(u['email'],m,rev,body,status);c.execute('UPDATE sheet_sync SET status=?,detail=?,updated=? WHERE user_id=? AND module=? AND revision=?',(sync_status,sync_detail,now(),uid,m,rev));c.commit();return self.respond(200,{'revision':rev,'status':status,'sheetSync':{'status':sync_status,'detail':sync_detail}})
            if p=='/api/sheets-sync/retry' and method=='POST':
                if u['role']!='student':raise APIError(403,'Только участница курса')
                m=str(b.get('module',''));records=c.execute('SELECT * FROM work WHERE user_id=?'+('' if m=='all' else ' AND module=?'),(uid,) if m=='all' else (uid,m)).fetchall()
                if not records or (m!='all' and m not in MOD):raise APIError(404,'Сохранённый модуль не найден')
                results=[]
                for old in records:
                    result,detail=sync_google_sheet(u['email'],old['module'],old['revision'],json.loads(old['body']),old['status']);c.execute('INSERT INTO sheet_sync VALUES(?,?,?,?,?,?) ON CONFLICT(user_id,module) DO UPDATE SET revision=excluded.revision,status=excluded.status,detail=excluded.detail,updated=excluded.updated',(uid,old['module'],old['revision'],result,detail,now()));results.append({'module':old['module'],'status':result,'detail':detail})
                c.commit();return self.respond(200,{'results':results,'synced':sum(x['status']=='synced' for x in results),'pending':sum(x['status']=='pending' for x in results),'notConfigured':sum(x['status']=='not_configured' for x in results)})
            if p=='/api/quiz' and method=='POST':
                if u['role']!='student':raise APIError(403,'Только участник')
                a=b.get('answers');live=c.execute('SELECT * FROM live').fetchone()
                if live['active'] and (live['module']!='2.1' or (live['deadline'] and live['deadline']<now())):raise APIError(409,'Квиз сейчас не открыт')
                if not isinstance(a,list) or len(a)!=len(QUIZ) or any(type(v)!=int or not 0<=v<len(QUIZ[i]['options']) for i,v in enumerate(a)):raise APIError(400,'Ответьте на все вопросы')
                score=sum(v==QUIZ[i]['correct'] for i,v in enumerate(a));c.execute('INSERT INTO quiz VALUES(?,?,?,1) ON CONFLICT(user_id) DO UPDATE SET answers=excluded.answers,score=excluded.score,attempts=quiz.attempts+1',(uid,json.dumps(a),score));c.commit();return self.respond(200,self.quizresult(c,uid))
            if p=='/api/lesson-quiz' and method=='POST':
                lesson=str(b.get('lesson',''));answers=b.get('answers');questions=LESSON_QUIZZES.get(lesson)
                if u['role']!='student':raise APIError(403,'Только участница курса')
                if not questions or not isinstance(answers,list) or len(answers)!=len(questions) or any(type(v)!=int or not 0<=v<len(questions[i][1]) for i,v in enumerate(answers)):raise APIError(400,'Ответьте на все вопросы')
                score=sum(value==questions[i][2] for i,value in enumerate(answers))
                c.execute("INSERT INTO lesson_quiz VALUES(?,?,?,?,1) ON CONFLICT(user_id,lesson) DO UPDATE SET answers=excluded.answers,score=excluded.score,attempts=lesson_quiz.attempts+1",(uid,lesson,json.dumps(answers),score));c.commit()
                return self.respond(200,self.lessonquizresult(c,uid,lesson))
            if p=='/api/lesson3-quiz' and method=='POST':
                answers=b.get('answers')
                if u['role']!='student' or not isinstance(answers,list) or len(answers)!=5 or any(type(v)!=int or v not in (0,1,2) for v in answers):raise APIError(400,'Ответьте на все пять вопросов')
                score=sum(a==b for a,b in zip(answers,[1,1,0,1,2]))
                c.execute("INSERT INTO lesson_quiz VALUES(?, '03', ?, ?, 1) ON CONFLICT(user_id,lesson) DO UPDATE SET answers=excluded.answers,score=excluded.score,attempts=lesson_quiz.attempts+1",(uid,json.dumps(answers),score))
                return self.respond(200,{'score':score,'total':5})
            if p=='/api/poll' and method=='POST':
                q=next((x for x in POLLS if x[0]==b.get('question')),None);a=b.get('answer');live=c.execute('SELECT * FROM live').fetchone()
                if u['role']!='student' or not q or type(a)!=int or not 0<=a<len(q[2]):raise APIError(400,'Некорректный ответ')
                if not live['active'] or live['module']!='2.1' or (live['deadline'] and live['deadline']<now()):raise APIError(409,'Опрос закрыт')
                c.execute('INSERT INTO poll VALUES(?,?,?) ON CONFLICT(user_id,question) DO UPDATE SET answer=excluded.answer',(uid,q[0],a));c.commit();return self.respond(200,{'ok':True})
            if p=='/api/check' and method=='POST':
                key=b.get('criterion');evidence=str(b.get('evidence',''));status=b.get('status')
                if u['role']!='student' or key not in [x[0] for x in ACCEPTANCE] or status not in ('todo','claimed','blocked') or len(evidence)>30000 or (status!='todo' and not evidence.strip()):raise APIError(400,'Укажите подтверждение или блокер')
                c.execute('INSERT INTO checks VALUES(?,?,?,?) ON CONFLICT(user_id,criterion) DO UPDATE SET status=excluded.status,evidence=excluded.evidence',(uid,key,status,evidence));c.commit();return self.respond(200,{'ok':True})
            if p=='/api/accounts' and method=='GET':
                self.require_teacher(u)
                return self.respond(200,{'users':[dict(r) for r in c.execute('SELECT id,email,name,role,active FROM users ORDER BY id')]})
            if p=='/api/accounts' and method=='POST':
                self.require_teacher(u)
                action=b.get('action')
                if action=='create':
                    email=str(b.get('email','')).strip().lower();name=str(b.get('name','')).strip();role=b.get('role');password=str(b.get('password',''))
                    if '@' not in email or len(email)>254 or not name or len(name)>120 or role not in ('teacher','student') or len(password)<12 or len(password)>500:raise APIError(400,'Проверьте имя, email, роль и пароль (не менее 12 знаков)')
                    salt=secrets.token_hex(16)
                    try:c.execute('INSERT INTO users(email,name,role,salt,pw) VALUES(?,?,?,?,?)',(email,name,role,salt,hashpw(password,salt)))
                    except sqlite3.IntegrityError:raise APIError(409,'Email уже используется')
                    audit(c,uid,'account_created',email)
                elif action in ('update','reset'):
                    sid=b.get('user_id');target=c.execute('SELECT id,role FROM users WHERE id=?',(sid,)).fetchone()
                    if not target:raise APIError(404,'Пользователь не найден')
                    if action=='reset':
                        password=str(b.get('password',''))
                        if not 12<=len(password)<=500:raise APIError(400,'Пароль должен содержать не менее 12 знаков')
                        salt=secrets.token_hex(16);c.execute('UPDATE users SET salt=?,pw=? WHERE id=?',(salt,hashpw(password,salt),sid));c.execute('DELETE FROM sessions WHERE user_id=?',(sid,));audit(c,uid,'password_reset',str(sid))
                    else:
                        role=b.get('role');active=b.get('active')
                        if role not in ('student','teacher') or type(active)!=bool:raise APIError(400,'Некорректная роль или доступ')
                        if sid==uid and (role!='teacher' or not active):raise APIError(400,'Нельзя отключить свой доступ')
                        if target['role']=='teacher' and (role!='teacher' or not active) and c.execute("SELECT COUNT(*) FROM users WHERE role='teacher' AND active=1").fetchone()[0]<=1:raise APIError(400,'Нужен хотя бы один активный преподаватель')
                        c.execute('UPDATE users SET role=?,active=? WHERE id=?',(role,int(active),sid));
                        if sid!=uid:c.execute('DELETE FROM sessions WHERE user_id=?',(sid,))
                        audit(c,uid,'account_updated',str(sid))
                else:raise APIError(400,'Неизвестное действие')
                c.commit();return self.respond(200,{'ok':True})
            if p=='/api/teacher' and method=='GET':
                self.require_teacher(u);students=[{**dict(r),'work':workrows(c,r['id']),'quiz':self.quizresult(c,r['id']),'checks':[dict(x) for x in c.execute('SELECT * FROM checks WHERE user_id=?',(r['id'],))]} for r in c.execute("SELECT id,name,email FROM users WHERE role='student'")];return self.respond(200,{'students':students})
            if p=='/api/live' and method=='POST':
                self.require_teacher(u);m=b.get('module');minutes=b.get('minutes',0)
                if m not in MOD or type(minutes)!=int or not 0<=minutes<=180:raise APIError(400,'Некорректный блок')
                c.execute('UPDATE live SET module=?,active=?,show_results=?,deadline=? WHERE id=1',(m,int(b.get('active') is True),int(b.get('show_results') is True),now()+minutes*60 if minutes else 0));c.commit();return self.respond(200,{'ok':True})
            if p=='/api/review' and method=='POST':
                self.require_teacher(u);sid=b.get('user_id');m=b.get('module');status=b.get('status');comment=str(b.get('comment',''));old=c.execute('SELECT * FROM work WHERE user_id=? AND module=?',(sid,m)).fetchone()
                if not old or old['status']!='submitted' or status not in ('accepted','revise') or b.get('revision')!=old['revision'] or len(comment)>30000 or (status=='revise' and not comment.strip()):raise APIError(409,'Работа изменилась или недоступна для проверки')
                c.execute('INSERT INTO reviews(user_id,module,revision,teacher_id,status,comment,created) VALUES(?,?,?,?,?,?,?)',(sid,m,old['revision'],uid,status,comment,now()));c.execute('UPDATE work SET status=? WHERE user_id=? AND module=?',(status,sid,m));c.commit();return self.respond(200,{'ok':True})
            if p=='/api/import' and method=='POST':
                self.require_teacher(u);sid=b.get('user_id');body=b.get('body');m='1.4'
                if not c.execute("SELECT 1 FROM users WHERE id=? AND role='student'",(sid,)).fetchone() or not isinstance(body,dict) or set(body)-{'task','input','output'} or any(not isinstance(v,str) or len(v)>30000 for v in body.values()) or not body.get('task','').strip():raise APIError(400,'Укажите задачу участника')
                if c.execute('SELECT 1 FROM work WHERE user_id=? AND module=?',(sid,m)).fetchone():raise APIError(409,'Результат уже существует; импорт не перезаписывает данные')
                raw=json.dumps(body,ensure_ascii=False,sort_keys=True);c.execute('INSERT INTO work VALUES(?,?,?,?,?,?)',(sid,m,raw,'draft',1,now()));c.execute('INSERT INTO revisions(user_id,module,revision,body,status,created) VALUES(?,?,?,?,?,?)',(sid,m,1,raw,'draft',now()));audit(c,uid,'manual_import',f'user={sid};module={m}');c.commit();return self.respond(200,{'ok':True})
            raise APIError(404,'Не найдено')
    def lessonquizresult(self,c,uid,lesson):
        r=c.execute('SELECT answers,score,attempts FROM lesson_quiz WHERE user_id=? AND lesson=?',(uid,lesson)).fetchone()
        if not r:return None
        questions=LESSON_QUIZZES[lesson]
        return {'answers':json.loads(r['answers']),'score':r['score'],'attempts':r['attempts'],'total':len(questions),'explanations':[{'correct':q[2],'why':q[3]} for q in questions]}
    def lesson3result(self,c,uid):
        r=c.execute("SELECT answers,score,attempts FROM lesson_quiz WHERE user_id=? AND lesson='03'",(uid,)).fetchone()
        return {'answers':json.loads(r['answers']),'score':r['score'],'attempts':r['attempts'],'total':5} if r else None
    def quizresult(self,c,uid):
        r=c.execute('SELECT * FROM quiz WHERE user_id=?',(uid,)).fetchone()
        if not r:return None
        return {'score':r['score'],'total':len(QUIZ),'attempts':r['attempts'],'answers':json.loads(r['answers']),'explanations':[{'correct':q['correct'],'why':q['why']} for q in QUIZ]}
    def dispatch(self,method):
        try:self.route(method)
        except APIError as e:self.respond(e.status,{'error':e.message})
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as e:
            import traceback;traceback.print_exc();self.respond(500,{'error':'Ошибка сервера. Изменения не подтверждены.'})
    def do_GET(self):self.dispatch('GET')
    def do_POST(self):self.dispatch('POST')
LOGIN_ATTEMPTS={};SECURE=os.environ.get('COURSE_SECURE_COOKIE')=='1'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['serve','init-demo','add-user','backup'],default='serve',nargs='?');p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8000);p.add_argument('--email');p.add_argument('--name');p.add_argument('--role',choices=['student','teacher'],default='student');p.add_argument('--output');a=p.parse_args();setup()
    if a.command=='init-demo':
        for name,email,role in [('Ведущий','teacher@demo.local','teacher'),('Участник 1','student1@demo.local','student'),('Участник 2','student2@demo.local','student')]:
            password=secrets.token_urlsafe(12)
            try:add_user(email,name,role,password);print(email,password)
            except sqlite3.IntegrityError:print(email,'уже существует')
    elif a.command=='add-user':
        import getpass
        if not a.email or not a.name:p.error('Укажите --email и --name')
        password=getpass.getpass('Пароль (не менее 12 знаков): ')
        if len(password)<12:p.error('Пароль слишком короткий')
        add_user(a.email,a.name,a.role,password)
    elif a.command=='backup':
        if not a.output:p.error('Укажите --output')
        with db() as c:
            dest=sqlite3.connect(a.output);c.backup(dest);dest.close()
    else:
        print(f'http://{a.host}:{a.port}',flush=True);ThreadingHTTPServer((a.host,a.port),Handler).serve_forever()
