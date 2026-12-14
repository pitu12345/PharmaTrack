"""Isolated demo-mode HTTP integration test. No external services required."""
import os,sys,tempfile,io
from pathlib import Path
from PIL import Image
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as temp:
    os.environ['PHARMATRACK_DEMO']='1';os.environ['DATABASE_URL']='sqlite:///'+temp+'/test.db';os.environ.pop('GROQ_API_KEY',None);os.environ.pop('FALLBACK_KEY',None)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    from main import app
    with TestClient(app) as c:
        def call(method,path,role=None,code=200,**kwargs):
            r=c.request(method,'/api'+path,headers={'Authorization':'Bearer '+tokens[role]} if role else {},**kwargs);assert r.status_code==code,(path,r.status_code,r.text);return r
        tokens={}
        for role,password in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('qa','DemoQuality!2026'),('warehouse','DemoWarehouse!2026')]:
            x=call('POST','/login',json={'username':role,'password':password}).json();tokens[role]=x['token']
        call('GET','/health');call('GET','/shipments',code=401);call('GET','/customers','driver',403);call('POST','/login',code=401,json={'username':'admin','password':'wrong'})
        sh=call('GET','/shipments','driver').json()[0];sid=sh['id'];prefix=f'/shipments/{sid}'
        def post(p,data,role='driver',code=200):return call('POST',prefix+'/'+p,role,code,json=data).json()
        post('arrive',{'lat':26.1445,'lon':91.7362,'accuracy':12});post('scan',{'code':'wrong'},code=400)
        for i in [1,2]:post('scan',{'code':sh['invoice']+'-C'+str(i)})
        image=io.BytesIO();Image.new('RGB',(100,100),'green').save(image,'PNG');raw=image.getvalue()
        e=call('POST',prefix+'/evidence/photo','driver',files={'file':('photo.png',raw,'image/png')}).json();assert call('GET','/evidence/'+str(e['id']),'qa').headers['content-type']=='image/jpeg'
        otp=post('otp',{})['demo_code'];rec={'method':'otp','recipient':'Demo recipient','condition':'good','quantities':{str(l['id']):l['qty'] for l in sh['lines']},'otp':('000000' if otp!='000000' else '111111')};post('complete',rec,code=400);rec['otp']=otp;assert post('complete',rec)['status']=='verified';post('complete',rec,code=400)
        assert call('GET',prefix+'/audit','qa').json()['valid']
        customers=call('GET','/customers','admin').json();users=call('GET','/users','admin').json();driver=next(x for x in users if x['role']=='driver')
        manifest={'invoice':'TEST-02','customer_id':customers[0]['id'],'driver_id':driver['id'],'cartons':1,'lines':[{'product':'Medicine test','batch':'TEST','expiry':'2031-01-01','qty':15}]}
        s=call('POST','/shipments','warehouse',201,json=manifest).json();call('POST','/shipments','warehouse',409,json=manifest);prefix=f"/shipments/{s['id']}";post('dispatch',{},'warehouse');post('arrive',{});l=s['lines'][0];rec={'method':'refusal','recipient':'','condition':'partial','quantities':{str(l['id']):5},'notes':'Customer declined acknowledgement'};assert post('complete',rec)['status']=='review';post('review',{'decision':'verified','reference':'Cannot verify refusal'},'qa',400);assert post('review',{'decision':'provisional','reference':'Pending confirmation'},'qa')['status']=='provisional';assert post('return',{'quantities':{str(l['id']):10},'reference':'Quarantine bay Q1'},'warehouse')['lines'][0]['returned']==10;post('return',{'quantities':{str(l['id']):1},'reference':'Over-return'},'warehouse',400)
        assert call('GET','/batches?batch=TEST','qa').json()[0]['id']==s['id'];assert 'TEST-02' in call('GET','/export','warehouse').text;assert call('POST','/ai','qa',json={'topic':'operations'}).json()['provider']=='Local rules';call('POST','/ai','driver',403,json={'topic':'operations'});call('POST','/logout','driver');call('GET','/shipments','driver',401)
        print('PASS: login for four roles, invalid login, unauthenticated access, role restrictions, carton validation, encrypted evidence retrieval, OTP negative and positive, verified receipt, replay rejection, audit integrity, manifest creation and duplicate protection, refusal, QA review restrictions, quarantine limits, batch lookup, CSV, AI fallback, logout.')
