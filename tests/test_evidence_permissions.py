"""Isolated demo DB: driver uploads, office reads, driver preview permitted, originals denied."""
import io, os, sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'test.db').as_posix())
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import main as m
    with TestClient(m.app) as client:
        # Simulate a pre-upgrade QA account; fresh demo no longer seeds QA.
        with m.SessionLocal() as db:
            db.add(m.User(username='qa',password=m.ph.hash('DemoQuality!2026'),role='qa',active=True));db.commit()
        auth={}
        for role,password in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('warehouse','DemoWarehouse!2026'),('qa','DemoQuality!2026')]:
            r=client.post('/api/login',json={'username':role,'password':password});assert r.status_code==200,r.text
            auth[role]={'Authorization':'Bearer '+r.json()['token']}
        r=client.post('/api/users',headers=auth['admin'],json={'username':'otherdriver','password':'AnotherDriver!2026','role':'driver'});assert r.status_code==201,r.text
        r=client.post('/api/login',json={'username':'otherdriver','password':'AnotherDriver!2026'});assert r.status_code==200,r.text
        other={'Authorization':'Bearer '+r.json()['token']}
        sh=client.get('/api/shipments',headers=auth['driver']).json()[0]
        path=f"/api/shipments/{sh['id']}"
        r=client.post(path+'/arrive',headers=auth['driver'],json={});assert r.status_code==200,r.text
        for kind in ('photo','signature','challan'):
            buf=io.BytesIO();Image.new('RGB',(1800,1200),'white').save(buf,'JPEG')
            r=client.post(path+'/evidence/'+kind,headers=auth['driver'],files={'file':('test.jpg',buf.getvalue(),'image/jpeg')});assert r.status_code==200,r.text
            eid=r.json()['id'];url=f'/api/evidence/{eid}'
            assert client.get(url,headers=auth['driver']).status_code==403
            assert client.get('/api/evidence/999999',headers=auth['driver']).status_code==403
            assert client.get(url).status_code==401
            preview=client.get(url+'/preview',headers=auth['driver']);assert preview.status_code==200,preview.text
            assert preview.headers['content-disposition']=='inline' and 'no-store' in preview.headers['cache-control']
            im=Image.open(io.BytesIO(preview.content));assert im.size==(960,692),im.size
            assert im.getpixel((4,im.height-4))[0]<60 # dark footer
            assert client.get(url+'/preview',headers=other).status_code==404
            assert client.get(url+'/preview').status_code==401
            assert client.get('/api/evidence/999999/preview',headers=auth['driver']).status_code==404
            for role in ('admin','warehouse','qa'):
                r=client.get(url,headers=auth[role]);assert r.status_code==200,r.text
                assert r.headers['content-type']=='image/jpeg' and 'no-store' in r.headers['cache-control']
                assert r.content.startswith(b'\xff\xd8') and r.content!=preview.content
                assert Image.open(io.BytesIO(r.content)).size==(1800,1200)
                assert client.get(url+'/preview',headers=auth[role]).status_code==403
        r=client.get(path,headers=auth['driver']);assert r.status_code==200 and len(r.json()['evidence'])==3
        print('PASS: driver uploads all evidence types, can read metadata, can retrieve watermarked reduced preview only; original download, cross-driver and unauthenticated requests denied; office originals preserved.')
