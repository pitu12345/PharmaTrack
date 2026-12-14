"""Isolated demo database: only admins can perform pending delivery review."""
import os,sys,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'test.db').as_posix())
    os.environ.pop('ADMIN_PASSWORD',None)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import main as m
    with TestClient(m.app) as c:
        with m.SessionLocal() as db:
            assert not db.scalar(m.select(m.User).where(m.User.role=='qa'))
            db.add(m.User(username='legacyqa',password=m.ph.hash('LegacyQuality!2026'),role='qa',active=True));db.commit()
        headers={}
        for role,pwd in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('warehouse','DemoWarehouse!2026'),('legacyqa','LegacyQuality!2026')]:
            r=c.post('/api/login',json={'username':role,'password':pwd});assert r.status_code==200,r.text
            headers[role]={'Authorization':'Bearer '+r.json()['token']}
        def req(method,path,role='admin',code=200,**kw):
            r=c.request(method,'/api'+path,headers=headers[role],**kw);assert r.status_code==code,(path,r.status_code,r.text);return r.json()
        req('POST','/users',code=422,json={'username':'newqa','password':'NewQuality!2026','role':'qa'})
        sh=req('GET','/shipments','driver')[0];p=f"/shipments/{sh['id']}"
        assert req('GET','/shipments?review_only=true')==[]
        req('POST',p+'/arrive','driver',json={})
        q={str(l['id']):l['qty'] for l in sh['lines']}
        b={'method':'office','recipient':'Test recipient','condition':'good','quantities':q,'notes':'Office confirmation requested'}
        assert req('POST',p+'/complete','driver',json=b)['status']=='review'
        assert [x['id'] for x in req('GET','/shipments?review_only=true')]==[sh['id']]
        decision={'decision':'verified','reference':'Independent office confirmation received and reviewed'}
        for role in ('driver','warehouse','legacyqa'):
            req('GET','/shipments?review_only=true',role,403)
            req('POST',p+'/review',role,403,json=decision)
        assert req('POST',p+'/review',json=decision)['status']=='verified'
        assert req('GET','/shipments?review_only=true')==[]
        req('POST',p+'/review',code=400,json=decision)
        audit=req('GET',p+'/audit');assert audit['valid'] and any(e['actor']=='admin' and e['event']=='review_verified' for e in audit['events'])
        print('PASS: no new QA accounts; admin-only filtered queue and review, legacy QA/driver/warehouse denied, verified shipment removed, repeat approval rejected, audit actor recorded.')
