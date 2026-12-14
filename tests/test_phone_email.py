"""Mock-provider integration tests. No real SMS or external HTTP calls."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
import httpx
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as temp:
    os.environ.update(PHARMATRACK_DEMO='1', DATABASE_URL='sqlite:///'+temp+'/test.db')
    os.environ.pop('PHONE_EMAIL_CLIENT_ID',None)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import main as m
    with TestClient(m.app) as c:
        tokens={}
        def call(method,path,role=None,code=200,**kw):
            r=c.request(method,'/api'+path,headers={'Authorization':'Bearer '+tokens[role]} if role else {},**kw)
            assert r.status_code==code,(path,r.status_code,r.text)
            return r.json()
        for role,pw in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('qa','DemoQuality!2026')]:
            tokens[role]=call('POST','/login',json={'username':role,'password':pw})['token']
        sh=call('GET','/shipments','driver')[0];prefix=f"/shipments/{sh['id']}"
        call('POST',prefix+'/arrive','driver',json={})
        b={'method':'phone_email','recipient':'Authorized customer','condition':'good','quantities':{str(l['id']):l['qty'] for l in sh['lines']}}
        start=prefix+'/phone-email/start';complete=prefix+'/complete'
        call('POST',start,'driver',503,json=b)
        os.environ.update(PHONE_EMAIL_CLIENT_ID='mock-client',PHONE_EMAIL_APP_ORIGIN='http://127.0.0.1:5173')
        call('POST',start,'admin',403,json=b);call('POST',start,code=401,json=b)
        a=call('POST',start,'driver',json=b)
        query=parse_qs(urlsplit(a['url']).query)
        assert query['client_id']==['mock-client'] and query['redirect_url']==['http://127.0.0.1:5173/phone-email-return.html']
        call('POST',complete,'driver',400,json=b)
        proof={**b,'phone_email_state':a['state'],'phone_email_token':'mismatch'}
        call('POST',complete,'driver',400,json={**proof,'recipient':'Changed'})
        def provider(phone,status=200):
            return httpx.Response(200,json={'status':status,'country_code':'+91','phone_no':phone},request=httpx.Request('POST','https://eapi.phone.email/getuser'))
        with patch.object(m.httpx,'post',return_value=provider('9876543210')) as mocked:
            call('POST',complete,'driver',400,json=proof)
            assert mocked.call_args.args[0]=='https://eapi.phone.email/getuser'
            assert mocked.call_args.kwargs['files']['client_id']==(None,'mock-client')
        call('POST',complete,'driver',400,json=proof)
        a=call('POST',start,'driver',json=b);proof={**b,'phone_email_state':a['state'],'phone_email_token':'valid-token'}
        with patch.object(m.httpx,'post',return_value=provider('9000000000',401)):
            call('POST',complete,'driver',400,json=proof)
        with patch.object(m.httpx,'post',side_effect=httpx.ConnectError('mock timeout')):
            call('POST',complete,'driver',503,json=proof)
        with patch.object(m.httpx,'post',return_value=provider('9000000000')):
            assert call('POST',complete,'driver',json=proof)['status']=='review'
        call('POST',complete,'driver',400,json=proof)
        assert call('GET',prefix+'/audit','qa')['valid']
        assert call('POST',prefix+'/review','qa',json={'decision':'verified','reference':'Independent customer receipt confirmation'})['status']=='verified'
        # New shipment: old token cannot be used again, and expired attempts fail closed.
        customer=call('GET','/customers','admin')[0];driver=next(x for x in call('GET','/users','admin') if x['role']=='driver')
        sh2=call('POST','/shipments','admin',201,json={'invoice':'PE-02','customer_id':customer['id'],'driver_id':driver['id'],'cartons':1,'lines':[{'product':'Test','batch':'PE','expiry':'2031-01-01','qty':1}]})
        prefix=f"/shipments/{sh2['id']}";start=prefix+'/phone-email/start';complete=prefix+'/complete'
        call('POST',prefix+'/dispatch','admin',json={});call('POST',prefix+'/arrive','driver',json={})
        b={**b,'quantities':{str(sh2['lines'][0]['id']):1}}
        a=call('POST',start,'driver',json=b)
        call('POST',complete,'driver',409,json={**b,'phone_email_state':a['state'],'phone_email_token':'valid-token'})
        with m.SessionLocal() as db:
            obj=db.get(m.PhoneEmailAttempt,a['state']);obj.expires=m.epoch()-1;db.commit()
        call('POST',complete,'driver',400,json={**b,'phone_email_state':a['state'],'phone_email_token':'fresh'})
        call('POST',start,'driver',json=b);call('POST',start,'driver',json=b);call('POST',start,'driver',429,json=b)
        print('PASS: disabled provider, role restrictions, clean redirect URL, missing proof, changed receipt, phone mismatch, token rejection, provider outage, successful matching, QA review, audit integrity, replay across shipments, expiration and retry limits.')
