import os
import json,time,base64,urllib.request,urllib.parse,threading
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding
from pathlib import Path
CREDS=Path(os.environ.get('COURSE_GOOGLE_CREDS',str(Path(__file__).parent/'secrets/google-service.json')))
BOOKS=json.loads(os.environ.get('COURSE_GOOGLE_BOOKS','{}'))
TAB='Данные платформы'; MARK='ai-course-platform:v1'; lock=threading.Lock(); cache={'token':'','expires':0}
def b64(b):return base64.urlsafe_b64encode(b).rstrip(b'=')
def token():
 if cache['expires']>time.time()+60:return cache['token']
 c=json.loads(CREDS.read_text());now=int(time.time());header=b64(json.dumps({'alg':'RS256','typ':'JWT'}).encode());claim=b64(json.dumps({'iss':c['client_email'],'scope':'https://www.googleapis.com/auth/spreadsheets','aud':'https://oauth2.googleapis.com/token','iat':now,'exp':now+3600}).encode());msg=header+b'.'+claim;key=serialization.load_pem_private_key(c['private_key'].encode(),password=None);jwt=msg+b'.'+b64(key.sign(msg,padding.PKCS1v15(),hashes.SHA256()));data=urllib.parse.urlencode({'grant_type':'urn:ietf:params:oauth:grant-type:jwt-bearer','assertion':jwt.decode()}).encode();r=json.load(urllib.request.urlopen(urllib.request.Request('https://oauth2.googleapis.com/token',data=data),timeout=15));cache.update(token=r['access_token'],expires=now+int(r['expires_in']));return cache['token']
def call(book,path='',method='GET',body=None):
 url='https://sheets.googleapis.com/v4/spreadsheets/'+book+path;data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None;req=urllib.request.Request(url,data=data,method=method,headers={'Authorization':'Bearer '+token(),'Content-Type':'application/json'});return json.load(urllib.request.urlopen(req,timeout=20))
def metadata(email):
 book=BOOKS[email];return call(book,'?fields=properties(title),sheets(properties(title,sheetId))')
def write(email,module,revision,body,status,fields,title,lesson):
 book=BOOKS.get(email.lower())
 if not book:return ('not_configured','Личная таблица не привязана к этому аккаунту')
 with lock:
  meta=metadata(email.lower());tabs=meta.get('sheets',[]);tab=next((x for x in tabs if x['properties']['title']==TAB),None)
  if not tab:
   call(book,':batchUpdate','POST',{'requests':[{'addSheet':{'properties':{'title':TAB,'gridProperties':{'rowCount':1000,'columnCount':10}}}}]})
   initial=[[MARK,'Email','Занятие','Модуль','Название','ID поля','Поле','Ответ','Версия','Состояние']]
   r=urllib.parse.quote("'"+TAB+"'!A1:J1",safe='');call(book,'/values/'+r+'?valueInputOption=RAW','PUT',{'values':initial})
  rng=urllib.parse.quote("'"+TAB+"'!A1:J1000",safe='');rows=call(book,'/values/'+rng).get('values',[])
  if not rows or rows[0][0]!=MARK:raise ValueError('Existing tab is not managed by the platform')
  bykey={(r[1],r[3],r[5]):i+1 for i,r in enumerate(rows[1:],1) if len(r)>5};nextrow=max(2,len(rows)+1);batch=[];expected=[]
  for field,label in fields.items():
   value=str(body.get(field,''));key=(email.lower(),module,field);index=bykey.get(key)
   if index is None:index=nextrow;nextrow+=1
   row=['',email.lower(),str(lesson),module,title,field,label,value,str(revision),status];batch.append({'range':"'"+TAB+"'!A"+str(index)+':J'+str(index),'values':[row]});expected.append((index,row))
  if nextrow>1001:raise ValueError('Sheet is full')
  call(book,'/values:batchUpdate','POST',{'valueInputOption':'RAW','data':batch})
  verify=call(book,'/values/'+rng).get('values',[])
  for index,row in expected:
   got=verify[index-1] if len(verify)>=index else [];got=(got+['']*10)[:10]
   if got!=row:raise ValueError('Readback mismatch in '+module+' field '+row[5])
  return ('synced','Записано и проверено в Google Sheets')
