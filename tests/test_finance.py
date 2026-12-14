"""Isolated SQLite demonstration: additive upgrade and independent finance decisions."""
import os, sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'finance.db').as_posix())
    os.environ.pop('ADMIN_PASSWORD',None)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import main as m
    # Simulate pre-finance schema and existing data, then start upgraded app.
    old=[t for t in m.Base.metadata.sorted_tables if t.name not in ('shipment_finance','shipment_collections','shipment_credit_notes','collection_reconciliation')]
    m.Base.metadata.create_all(m.engine,tables=old)
    with m.SessionLocal() as s:m.seed(s)
    with TestClient(m.app) as c:
        h={}
        for role,pwd in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('warehouse','DemoWarehouse!2026')]:
            r=c.post('/api/login',json={'username':role,'password':pwd});assert r.status_code==200,r.text
            h[role]={'Authorization':'Bearer '+r.json()['token']}
        def req(method,path,role='admin',code=200,**kw):
            r=c.request(method,'/api'+path,headers=h[role],**kw);assert r.status_code==code,(path,r.status_code,r.text);return r.json()
        sh=req('GET','/shipments','driver')[0];p=f"/shipments/{sh['id']}";assert sh['finance'] is None and len(sh['lines'])==2
        invoice={'gross':2500000,'discount':100000,'tax':288000,'terms':'credit','reference':'ERP-TEST-001'}
        req('POST',p+'/finance','driver',403,json=invoice);req('POST',p+'/finance','warehouse',403,json=invoice)
        req('POST',p+'/finance',code=400,json={**invoice,'discount':2600000})
        req('POST',p+'/finance',code=422,json={**invoice,'gross':0.5})
        f=req('POST',p+'/finance',json=invoice)['finance'];assert f['total']==2688000 and f['due']==2688000
        req('POST',p+'/finance',code=409,json=invoice)
        payment={'amount':1000000,'method':'upi','reference':'UPI-123'}
        req('POST',p+'/collection','driver',400,json=payment)
        req('POST',p+'/arrive','driver',json={})
        req('POST',p+'/collection','warehouse',403,json=payment)
        f=req('POST',p+'/collection','driver',json=payment)['finance'];assert f['pending']==1000000 and f['approved']==0 and f['due']==2688000
        cid=f['collections'][0]['id'];rev=f'/collection/{cid}/review'
        req('POST',p+'/collection','driver',409,json=payment)
        req('POST',p+'/collection','driver',400,json={**payment,'reference':'OVERPAY','amount':1688001})
        req('POST',p+rev,'driver',403,json={'decision':'approved','note':'Confirmed funds'})
        r=req('POST',p+rev,json={'decision':'approved','note':'Confirmed funds in bank','external_reference':'BANK-123'});assert r['finance']['due']==1688000 and r['status']=='arrived'
        req('POST',p+rev,code=409,json={'decision':'approved','note':'Confirmed funds in bank','external_reference':'BANK-123'})
        f=req('POST',p+'/collection','driver',json={'amount':10000,'method':'cash','reference':'CASH-123'})['finance'];cid2=f['collections'][-1]['id']
        f=req('POST',p+f'/collection/{cid2}/review',json={'decision':'rejected','note':'Cash not handed over'})['finance'];assert f['pending']==0 and f['due']==1688000
        credit={'amount':200000,'reference':'CN-123','reason':'ERP credit for returned goods'}
        req('POST',p+'/credit',code=400,json=credit)
        q={str(l['id']):l['qty'] for l in sh['lines']};first=next(iter(q));q[first]-=2
        r=req('POST',p+'/complete','driver',json={'method':'office','recipient':'Test recipient','condition':'partial','quantities':q,'notes':'Office confirmation requested'});assert r['status']=='review' and r['finance']['accepted_value'] is None
        req('POST',p+'/return','warehouse',json={'quantities':{first:2},'reference':'QUAR-123'})
        req('POST',p+'/credit','driver',403,json=credit)
        f=req('POST',p+'/credit',json=credit)['finance'];assert f['credit']==200000 and f['due']==1488000
        req('POST',p+'/credit',code=409,json=credit)
        req('GET','/finance/summary','driver',403)
        summ=req('GET','/finance/summary');assert summ['due']==1488000 and summ['approved']==1000000
        r=c.get('/api/finance/export',headers=h['admin']);assert r.status_code==200 and '14880.00' in r.text
        assert req('GET',p+'/audit')['valid']
        # New manifest saves invoice values atomically. Missing amounts remain unknown for old/API records.
        new={'invoice':'FIN-NEW','customer_id':sh['customer_id'],'driver_id':sh['driver_id'],'cartons':1,'lines':[{'product':'Sample','batch':'NEW','expiry':'2035-01-01','qty':1}],'finance':invoice}
        r=req('POST','/shipments','warehouse',201,json=new);assert r['finance']['total']==2688000
        req('POST','/shipments','warehouse',400,json={**new,'invoice':'BAD-FIN','finance':{**invoice,'discount':2600000}})
        assert not any(x['invoice']=='BAD-FIN' for x in req('GET','/shipments'))
        print('PASS: additive migration preserves old shipments; exact paise; role restrictions; immutable invoice; pending/approved/rejected payments; duplicate/overpayment checks; return credit; independent delivery status; summary/CSV; atomic creation; audit integrity.')
