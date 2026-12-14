"""Offline provider simulation. No real SMS or credentials used."""
import os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import httpx
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'mc.db').as_posix(),MESSAGE_CENTRAL_AUTH_TOKEN='mock-only',MESSAGE_CENTRAL_DAILY_LIMIT='10')
 sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
 import main as m
 # Pre-upgrade DB, with all existing data but no new SMS tables.
 m.Base.metadata.create_all(m.engine,tables=[t for t in m.Base.metadata.sorted_tables if not t.name.startswith('message_central_')])
 with m.SessionLocal() as db:m.seed(db)
 with TestClient(m.app) as c:
  h={}
  def login(name,pwd):
   r=c.post('/api/login',json={'username':name,'password':pwd});assert r.status_code==200,r.text;h[name]={'Authorization':'Bearer '+r.json()['token']}
  login('admin','DemoAdmin!2026');login('driver','DemoDriver!2026')
  def req(method,path,role='admin',code=200,**kw):
   r=c.request(method,'/api'+path,headers=h[role],**kw);assert r.status_code==code,(path,r.status_code,r.text);return r.json()
  old=req('GET','/shipments','driver')[0];assert old['invoice']=='BM-DEMO-1001'
  req('POST','/users',code=201,json={'username':'other','password':'AnotherDriver!2026','role':'driver'});login('other','AnotherDriver!2026')
  cid=req('POST','/customers',code=201,json={'name':'Test customer','phone':'9876543210','address':'Test address'})['id']
  def new(inv):
   sh=req('POST','/shipments',code=201,json={'invoice':inv,'customer_id':cid,'driver_id':old['driver_id'],'cartons':1,'lines':[{'product':'Test','batch':'MC-B','expiry':'2035-01-01','qty':2}]});p=f"/shipments/{sh['id']}"
   req('POST',p+'/dispatch',json={});req('POST',p+'/arrive','driver',json={});b={'method':'message_central','recipient':'Tester','condition':'good','notes':'test','quantities':{str(sh['lines'][0]['id']):2}}
   return p,b
  p,b=new('MC-TEST-1');p2,b2=new('MC-TEST-2')
  seq=[0]; calls=[]; wrong_phone=[False]
  def provider(method,url,**kw):
   assert kw['headers']['authToken']=='mock-only' and kw['follow_redirects'] is False
   q=kw['params'];calls.append((method,url,q))
   if method=='POST':
    assert q=={'countryCode':'91','flowType':'SMS','mobileNumber':'9876543210','otpLength':6};seq[0]+=1
    data={'responseCode':'200','verificationId':str(1000+seq[0]),'mobileNumber':'9876543210','timeout':'60'}
   else:
    if q['code']!='654321':return httpx.Response(200,json={'responseCode':702,'data':{'verificationStatus':'FAILED'}})
    data={'responseCode':'200','verificationId':q['verificationId'],'mobileNumber':'9876543211' if wrong_phone[0] else '9876543210','verificationStatus':'VERIFICATION_COMPLETED'}
   return httpx.Response(200,json={'responseCode':200,'data':data})
  with patch.object(m.httpx,'request',side_effect=provider):
   req('POST',p+'/otp','driver',410,json={});req('POST',p+'/phone-email/start','driver',410,json={**b,'method':'phone_email'})
   req('POST',p+'/complete','driver',410,json={**b,'method':'otp','otp':'123456'})
   req('POST',p+'/complete','driver',410,json={**b,'method':'phone_email'})
   req('POST',p+'/complete','driver',400,json={**b,'otp':'654321'})
   req('POST',p+'/message-central/send','other',404,json=b)
   r=req('POST',p+'/message-central/send','driver',json=b);assert 'demo_code' not in r and 'verificationId' not in r and r['expires_in']<=60
   a=r['attempt'];req('POST',p+'/message-central/send','driver',429,json=b)
   req('POST',p2+'/complete','driver',400,json={**b2,'mc_attempt':a,'otp':'654321'})
   req('POST',p+'/complete','driver',400,json={**b,'mc_attempt':a,'otp':'654321','recipient':'changed'})
   req('POST',p+'/complete','driver',400,json={**b,'mc_attempt':a,'otp':'111111'})
   r=req('POST',p+'/complete','driver',json={**b,'mc_attempt':a,'otp':'654321'});assert r['status']=='review' and r['method']=='message_central'
   req('POST',p+'/complete','driver',400,json={**b,'mc_attempt':a,'otp':'654321'})
   req('POST',p+'/review','driver',403,json={'decision':'verified','reference':'Checked evidence'})
   req('POST',p+'/review',json={'decision':'verified','reference':'Checked evidence'})
   r=req('POST',p2+'/message-central/send','driver',json=b2);a2=r['attempt'];wrong_phone[0]=True
   req('POST',p2+'/complete','driver',400,json={**b2,'mc_attempt':a2,'otp':'654321'});wrong_phone[0]=False
   req('POST',p2+'/complete','driver',400,json={**b2,'mc_attempt':a2,'otp':'654321'})
   p3,b3=new('MC-TEST-3');r=req('POST',p3+'/message-central/send','driver',json=b3);a3=r['attempt']
   with m.SessionLocal() as db: db.get(m.MessageCentralAttempt,a3).expires=m.epoch()-1;db.commit()
   req('POST',p3+'/complete','driver',400,json={**b3,'mc_attempt':a3,'otp':'654321'})
   p4,b4=new('MC-TEST-4');req('POST',p4+'/message-central/send','driver',429,json=b4)
   assert seq[0]==3 and req('GET',p+'/audit')['valid']
   # More than 10 sends in the same rolling day, despite legacy env setting of 10.
   # Age existing reservations past the per-phone cooldown (but not past 24 hours).
   for i in range(5,13):
    with m.SessionLocal() as db:
     db.execute(m.update(m.MessageCentralAttempt).values(created=m.epoch()-601));db.commit()
    px,bx=new(f'MC-TEST-{i}');req('POST',px+'/message-central/send','driver',json=bx)
   assert seq[0]==11
   with m.SessionLocal() as db:
    assert db.scalar(m.select(m.func.count(m.MessageCentralAttempt.id)).where(m.MessageCentralAttempt.created>m.epoch()-86400))==11
   print('PASS: 11 SMS requests in one rolling day, obsolete daily limit ignored; per-phone cooldown preserved.')
  print('PASS: additive schema, actual registered number from DB, no demo OTP, old methods blocked, cross-driver and cross-shipment access, changed receipt rejected, wrong OTP rejected, provider success, admin-only review, replay rejected, mismatched number rejected, expiry, throttling and audit.')
