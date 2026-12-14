"""Mock provider tests; no actual customer data or API key used."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import httpx
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(PHARMATRACK_DEMO='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'test.db').as_posix())
    os.environ.pop('GEOAPIFY_API_KEY',None)
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
    import main as m
    with TestClient(m.app) as c:
        h={}
        for role,pwd in [('admin','DemoAdmin!2026'),('driver','DemoDriver!2026'),('warehouse','DemoWarehouse!2026')]:
            r=c.post('/api/login',json={'username':role,'password':pwd});assert r.status_code==200,r.text;h[role]={'Authorization':'Bearer '+r.json()['token']}
        def geocode(role='admin',code=200,body=None):
            r=c.post('/api/customers/geocode',headers=h[role],json=body or {'address':'Fictional building, Guwahati, Assam'})
            assert r.status_code==code,(r.status_code,r.text);return r.json()
        geocode(code=503);geocode('driver',403)
        os.environ['GEOAPIFY_API_KEY']='mock-key'
        def mock(url,**kw):
            assert url=='https://api.geoapify.com/v1/geocode/search'
            assert kw['params']=={'text':'Fictional building, Guwahati, Assam','format':'json','filter':'countrycode:in','lang':'en','limit':5,'apiKey':'mock-key'}
            return httpx.Response(200,json={'results':[{'country_code':'in','lat':26.1,'lon':91.7,'formatted':'Fictional building','result_type':'building','rank':{'confidence':.95},'datasource':{'attribution':'© OpenStreetMap contributors'}},{'country_code':'in','lat':26.2,'lon':91.8,'formatted':'Fictional city result','result_type':'city','rank':{'confidence':1}},{'country_code':'in','lat':27,'lon':92,'formatted':'Low confidence','result_type':'building','rank':{'confidence':.2}},{'country_code':'us','lat':26,'lon':92,'formatted':'Wrong country'},{'country_code':'in','lat':999,'lon':91,'formatted':'Bad coordinate'}]})
        with patch.object(m.httpx,'get',side_effect=mock):
            for role in ('admin','warehouse'):
                results=geocode(role)['results'];assert len(results)==3 and results[0]['precise'] and not results[1]['precise'] and not results[2]['precise'];assert results[0]['attribution']=='© OpenStreetMap contributors'
            geocode('driver',403)
        with patch.object(m.httpx,'get',return_value=httpx.Response(200,json={'results':[]})): assert geocode()['results']==[]
        with patch.object(m.httpx,'get',return_value=httpx.Response(429)):geocode(code=429)
        with patch.object(m.httpx,'get',return_value=httpx.Response(401)): assert 'mock-key' not in str(geocode(code=502))
        with patch.object(m.httpx,'get',side_effect=httpx.ReadTimeout('mock timeout')):geocode(code=502)
        b={'name':'Fictional business','phone':'9876543210','address':'Fictional address'}
        for coords,status in [({'lat':26.1},400),({'lat':99,'lon':91.7},422),({},201),({'lat':26.1,'lon':91.7,'location_attribution':'© OpenStreetMap contributors','location_kind':'building'},201)]:
            r=c.post('/api/customers',headers=h['admin'],json=b|coords);assert r.status_code==status,r.text
        rows=c.get('/api/customers',headers=h['admin']).json();assert any(x['lat']=='26.1' and x['lon']=='91.7' and x['location_kind']=='building' for x in rows);assert any(x['name']==b['name'] and x['lat'] is None and x['lon'] is None for x in rows)
        print('PASS: geocoding authorization, address-only provider request, precise vs approximate, low confidence, invalid coordinates, wrong country, no result, missing key, provider errors, saved coordinates & attribution, optional blank coordinates.')
