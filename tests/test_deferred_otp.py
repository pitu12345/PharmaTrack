"""Offline tests. No real SMS requests or customer data."""
import os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import httpx
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'deferred.db').as_posix())
 os.environ.pop('MESSAGE_CENTRAL_AUTH_TOKEN',None)
 sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
 import main as m
 with TestClient(m.app) as c:
  h={}
  for role,pwd in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('warehouse','DemoWarehouse!2026')]:
   r=c.post('/api/login',json={'username':role,'password':pwd});assert r.status_code==200,r.text;h[role]={'Authorization':'Bearer '+r.json()['token']}
  def req(method,path,role='admin',code=200,**kw):
   r=c.request(method,'/api'+path,headers=h[role],**kw);assert r.status_code==code,(path,r.status_code,r.text);return r.json()
  old=req('GET','/shipments','driver')[0]
  cid=req('POST','/customers',code=201,json={'name':'Test only','phone':'9876543210','address':'Test address'})['id']
  def new(inv):
   sh=req('POST','/shipments',code=201,json={'invoice':inv,'customer_id':cid,'driver_id':old['driver_id'],'cartons':1,'lines':[{'product':'Test','batch':'B','expiry':'2035-01-01','qty':2}]});p=f"/shipments/{sh['id']}"
   req('POST',p+'/dispatch',json={});req('POST',p+'/arrive','driver',json={})
   b={'method':'otp_pending','recipient':'Test recipient','condition':'good','notes':'Customer unavailable for OTP','quantities':{str(sh['lines'][0]['id']):2}}
   return p,b
  p,b=new('DEFER-1');p2,b2=new('DEFER-2')
  with patch.object(m.httpx,'request',side_effect=AssertionError('No provider request during deferred submission')):
   req('POST',p+'/complete','driver',400,json={**b,'notes':''})
   sh=req('POST',p+'/complete','driver',json=b);assert sh['status']=='review' and sh['otp_status']=='pending' and sh['lines'][0]['received']==2
   req('POST',p2+'/complete','driver',json=b2)
   assert req('GET',p,'driver')['otp_status']=='pending'
   assert any(x['id']==sh['id'] and x['otp_status']=='pending' for x in req('GET','/shipments?review_only=true'))
   decision={'decision':'verified','reference':'Receipt evidence independently reviewed'}
   req('POST',p+'/review',code=400,json=decision)
   req('POST',p+'/message-central/admin-send',code=503,json={})
   req('POST',p+'/review',json={'decision':'provisional','reference':'OTP still pending'})
  for role in ('driver','warehouse'):
   req('POST',p+'/message-central/admin-send',role,403,json={})
   req('POST',p+'/message-central/admin-verify',role,403,json={'mc_attempt':'invalid','otp':'654321'})
  os.environ['MESSAGE_CENTRAL_AUTH_TOKEN']='mock-only'
  seq=[0]; wrong=[False]
  def provider(method,url,**kw):
   q=kw['params'];assert kw['headers']['authToken']=='mock-only'
   if method=='POST':
    assert q['mobileNumber']=='9876543210';seq[0]+=1
    data={'verificationId':str(9000+seq[0]),'mobileNumber':'9876543210','timeout':60}
   else:
    if q['code']!='654321':return httpx.Response(200,json={'responseCode':702,'data':{'verificationStatus':'FAILED'}})
    data={'verificationId':q['verificationId'],'mobileNumber':'9876543211' if wrong[0] else '9876543210','verificationStatus':'VERIFICATION_COMPLETED'}
   return httpx.Response(200,json={'responseCode':200,'data':data})
  with patch.object(m.httpx,'request',side_effect=provider):
   a=req('POST',p+'/message-central/admin-send',json={})['attempt']
   verify={'mc_attempt':a,'otp':'654321'}
   req('POST',p2+'/message-central/admin-verify',code=400,json=verify)
   req('POST',p+'/message-central/admin-verify',code=400,json={**verify,'otp':'111111'})
   assert req('GET',p)['otp_status']=='pending'
   sh=req('POST',p+'/message-central/admin-verify',json=verify);assert sh['otp_status']=='verified' and sh['status']=='review' and sh['method']=='mc_admin_verified' and sh['notes']==b['notes'] and sh['recipient']==b['recipient']
   req('POST',p+'/message-central/admin-verify',code=400,json=verify)
   req('POST',p+'/message-central/admin-send',code=400,json={})
   assert req('POST',p+'/review',json=decision)['status']=='verified'
   a2=req('POST',p2+'/message-central/admin-send',json={})['attempt'];wrong[0]=True
   req('POST',p2+'/message-central/admin-verify',code=400,json={'mc_attempt':a2,'otp':'654321'})
   assert req('GET',p2)['otp_status']=='pending'
   req('POST',p2+'/review',code=400,json=decision)
   audit=req('GET',p+'/audit');assert audit['valid'] and any(e['event']=='otp_deferred' and e['actor']=='driver' for e in audit['events']) and any(e['event']=='deferred_otp_verified' and e['actor']=='admin' for e in audit['events'])
  print('PASS: deferred submit without configured SMS, reason mandatory, pending queue, blocked approval, admin-only OTP, cross-shipment rejection, wrong code/phone rejection, replay blocked, saved receipt preserved, verified OTP still requires admin approval, audit.')
