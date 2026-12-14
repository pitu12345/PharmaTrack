"""Exercise new contact, generated reference and payment evidence on existing schema."""
import os, sys, tempfile, io
from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'legacy.db').as_posix())
    os.environ.pop('ADMIN_PASSWORD',None)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import main as m
    # Old installation has finance tables already; only reconciliation table is new.
    m.Base.metadata.create_all(m.engine,tables=[t for t in m.Base.metadata.sorted_tables if t.name!='collection_reconciliation'])
    with m.SessionLocal() as s:
        m.seed(s)
        sh=s.scalar(m.select(m.Shipment));s.add(m.ShipmentFinance(shipment_id=sh.id,gross=10000000,discount=1000000,tax=1080000,terms='collection',reference='ERP-TEST-003'))
        s.add(m.Collection(shipment_id=sh.id,amount=1000,method='cash',reference='OLD-CASH',actor='driver',created=m.now(),status='pending'));s.commit()
    with TestClient(m.app) as c:
        h={}
        def login(role,pwd):
            r=c.post('/api/login',json={'username':role,'password':pwd});assert r.status_code==200,r.text
            h[role]={'Authorization':'Bearer '+r.json()['token']}
        for role,pwd in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('warehouse','DemoWarehouse!2026')]:login(role,pwd)
        def req(method,path,role='admin',code=200,**kw):
            r=c.request(method,'/api'+path,headers=h[role],**kw);assert r.status_code==code,(path,r.status_code,r.text);return r.json()
        sh=req('GET','/shipments','driver')[0];p=f"/shipments/{sh['id']}"
        assert 'customer_phone' not in sh and sh['finance']['total']==10080000
        assert sh['finance']['collections'][0]['reference']=='OLD-CASH'
        assert req('GET',p,'driver')['customer_phone']=='+919000000000'
        req('POST','/users',code=201,json={'username':'otherdriver','password':'AnotherDriver!2026','role':'driver'})
        login('otherdriver','AnotherDriver!2026');assert not req('GET','/shipments','otherdriver')
        req('GET',p,'otherdriver',404);req('GET','/customers','driver',403)
        req('POST',p+'/arrive','driver',json={})
        f=req('POST',p+'/collection','driver',json={'amount':500000,'method':'upi'})['finance'];x=f['collections'][-1];cid=x['id']
        assert x['reference'].startswith('COL-') and f['due']==10080000 and f['pending']==501000 and 'external_reference' not in x
        path=p+f'/collection/{cid}'
        req('POST',path+'/review','driver',403,json={'decision':'approved','note':'test note','external_reference':'UPI-TEST'})
        req('POST',path+'/review',code=400,json={'decision':'approved','note':'test note'})
        buf=io.BytesIO();Image.new('RGB',(200,100),'white').save(buf,'PNG');img=buf.getvalue()
        req('POST',path+'/evidence','otherdriver',404,files={'file':('p.png',img,'image/png')})
        req('POST',path+'/evidence','driver',400,files={'file':('p.png',b'bad','image/png')})
        r=req('POST',path+'/evidence','driver',files={'file':('p.png',img,'image/png')});eid=r['finance']['collections'][-1]['payment_evidence_id'];assert r['evidence'][-1]['kind']=='payment'
        req('POST',path+'/evidence','driver',409,files={'file':('p.png',img,'image/png')})
        assert c.get(f'/api/evidence/{eid}',headers=h['driver']).status_code==403
        assert c.get(f'/api/evidence/{eid}/preview',headers=h['driver']).status_code==200
        assert c.get(f'/api/evidence/{eid}',headers=h['admin']).status_code==200
        f=req('POST',path+'/review',json={'decision':'approved','note':'Cleared in bank','external_reference':'upi-test'})['finance'];assert f['due']==9580000 and f['collections'][-1]['external_reference']=='UPI-TEST'
        assert 'external_reference' not in req('GET',p,'driver')['finance']['collections'][-1]
        f=req('POST',p+'/collection','driver',json={'amount':200000,'method':'upi'})['finance'];cid2=f['collections'][-1]['id'];assert f['collections'][-1]['reference']!=x['reference']
        req('POST',p+f'/collection/{cid2}/review',code=409,json={'decision':'approved','note':'Cleared in bank','external_reference':'UPI-TEST'})
        # Existing legacy cash collection can still be approved without a bank reference.
        f=req('POST',p+f"/collection/{f['collections'][0]['id']}/review",json={'decision':'approved','note':'Cash handed over'})['finance'];assert f['due']==9579000
        assert req('GET',p+'/audit')['valid']
        print('PASS: additive upgrade, legacy cash record, assigned driver contact, cross-driver restrictions, server references, payment image linkage, preview/download permissions, admin actual reference required, duplicate external reference, pending/approved balance, audit.')
