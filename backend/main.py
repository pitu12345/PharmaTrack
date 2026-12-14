import os, secrets, hashlib, hmac, json, base64, math, io, csv, datetime as dt
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Response, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine, String, Integer, Boolean, Text, LargeBinary, ForeignKey, select, func, UniqueConstraint, BigInteger, update
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session, sessionmaker
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field, ConfigDict
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from PIL import Image, ImageDraw, ImageFont
import httpx
import logging
# Provider validation uses a GET query containing an OTP; never log outbound URLs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
import re
from urllib.parse import urlencode, urlsplit

DEMO=os.getenv('PHARMATRACK_DEMO')=='1'
DB=os.getenv('DATABASE_URL') or ('sqlite:///./demo.db' if DEMO else '')
SECRET=os.getenv('APP_SECRET','demo-only-secret-never-production' if DEMO else '')
if not DB or (not DEMO and (not DB.startswith('postgresql+psycopg://') or len(SECRET)<32)):
    raise RuntimeError('Production requires PostgreSQL DATABASE_URL and a random APP_SECRET (32+ characters)')
if DEMO and not DB.startswith('sqlite:'): raise RuntimeError('Demo must use SQLite')
engine=create_engine(DB, pool_pre_ping=True, connect_args={'check_same_thread':False} if DB.startswith('sqlite') else {})
SessionLocal=sessionmaker(engine,expire_on_commit=False)
ph=PasswordHasher(); dummy=ph.hash(secrets.token_hex(20)); cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(('evidence:'+SECRET).encode()).digest()))
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id:Mapped[int]=mapped_column(primary_key=True); username:Mapped[str]=mapped_column(String(64),unique=True); password:Mapped[str]=mapped_column(Text); role:Mapped[str]=mapped_column(String(20)); active:Mapped[bool]=mapped_column(Boolean,default=True)
class Token(Base):
    __tablename__='sessions'
    id:Mapped[str]=mapped_column(String(64),primary_key=True); user_id:Mapped[int]=mapped_column(ForeignKey('users.id')); expires:Mapped[int]=mapped_column(Integer)
class Limit(Base):
    __tablename__='login_limits'
    key:Mapped[str]=mapped_column(String(64),primary_key=True); count:Mapped[int]=mapped_column(Integer); until:Mapped[int]=mapped_column(Integer)
class Customer(Base):
    __tablename__='customers'
    id:Mapped[int]=mapped_column(primary_key=True); name:Mapped[str]=mapped_column(String(160)); phone:Mapped[str]=mapped_column(String(32)); address:Mapped[str]=mapped_column(Text); lat:Mapped[str|None]=mapped_column(String(32)); lon:Mapped[str|None]=mapped_column(String(32))
class CustomerLocationSource(Base):
    __tablename__='customer_location_sources'
    customer_id:Mapped[int]=mapped_column(ForeignKey('customers.id'),primary_key=True)
    attribution:Mapped[str]=mapped_column(String(300))
    kind:Mapped[str]=mapped_column(String(32))
class Shipment(Base):
    __tablename__='shipments'
    id:Mapped[int]=mapped_column(primary_key=True); invoice:Mapped[str]=mapped_column(String(80),unique=True); customer_id:Mapped[int]=mapped_column(ForeignKey('customers.id')); driver_id:Mapped[int]=mapped_column(ForeignKey('users.id'),index=True); cartons:Mapped[int]=mapped_column(Integer); status:Mapped[str]=mapped_column(String(32),index=True,default='created'); created:Mapped[str]=mapped_column(String(40)); arrival:Mapped[str|None]=mapped_column(String(40)); lat:Mapped[str|None]=mapped_column(String(32)); lon:Mapped[str|None]=mapped_column(String(32)); accuracy:Mapped[int|None]=mapped_column(Integer); scans:Mapped[str]=mapped_column(Text,default='[]'); method:Mapped[str|None]=mapped_column(String(24)); recipient:Mapped[str|None]=mapped_column(String(160)); notes:Mapped[str|None]=mapped_column(Text); condition:Mapped[str|None]=mapped_column(String(24)); otp_hash:Mapped[str|None]=mapped_column(String(64)); otp_until:Mapped[int]=mapped_column(Integer,default=0); otp_attempts:Mapped[int]=mapped_column(Integer,default=0); otp_sent:Mapped[int]=mapped_column(Integer,default=0); review_ref:Mapped[str|None]=mapped_column(Text)
class PhoneEmailAttempt(Base):
    __tablename__='phone_email_attempts'
    id:Mapped[str]=mapped_column(String(64),primary_key=True)
    shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),index=True)
    driver_id:Mapped[int]=mapped_column(ForeignKey('users.id'))
    phone_digest:Mapped[str]=mapped_column(String(64))
    receipt_digest:Mapped[str]=mapped_column(String(64))
    created:Mapped[int]=mapped_column(Integer)
    expires:Mapped[int]=mapped_column(Integer)
    token_digest:Mapped[str|None]=mapped_column(String(64),unique=True)
    consumed:Mapped[bool]=mapped_column(Boolean,default=False)

class MessageCentralAttempt(Base):
    __tablename__='message_central_attempts'
    id:Mapped[str]=mapped_column(String(64),primary_key=True)
    shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),index=True)
    driver_id:Mapped[int]=mapped_column(ForeignKey('users.id'),index=True)
    phone_digest:Mapped[str]=mapped_column(String(64),index=True)
    receipt_digest:Mapped[str]=mapped_column(String(64))
    provider_id:Mapped[str|None]=mapped_column(String(100),unique=True)
    created:Mapped[int]=mapped_column(Integer,index=True)
    expires:Mapped[int]=mapped_column(Integer)
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    consumed:Mapped[bool]=mapped_column(Boolean,default=False)
class MessageCentralLock(Base):
    __tablename__='message_central_lock'
    id:Mapped[int]=mapped_column(primary_key=True)
    revision:Mapped[int]=mapped_column(Integer,default=0)

class Line(Base):
    __tablename__='lines'
    id:Mapped[int]=mapped_column(primary_key=True); shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),index=True); product:Mapped[str]=mapped_column(String(160)); batch:Mapped[str]=mapped_column(String(100),index=True); expiry:Mapped[str]=mapped_column(String(10)); qty:Mapped[int]=mapped_column(Integer); received:Mapped[int|None]=mapped_column(Integer); returned:Mapped[int]=mapped_column(Integer,default=0)
class Evidence(Base):
    __tablename__='evidence'
    id:Mapped[int]=mapped_column(primary_key=True); shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),index=True); kind:Mapped[str]=mapped_column(String(24)); digest:Mapped[str]=mapped_column(String(64),index=True); data:Mapped[bytes]=mapped_column(LargeBinary); created:Mapped[str]=mapped_column(String(40))
class ShipmentFinance(Base):
    __tablename__='shipment_finance'
    shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),primary_key=True)
    gross:Mapped[int]=mapped_column(BigInteger)
    discount:Mapped[int]=mapped_column(BigInteger)
    tax:Mapped[int]=mapped_column(BigInteger)
    terms:Mapped[str]=mapped_column(String(16))
    reference:Mapped[str]=mapped_column(Text)
    revision:Mapped[int]=mapped_column(Integer,default=0)
class Collection(Base):
    __tablename__='shipment_collections'
    __table_args__=(UniqueConstraint('shipment_id','reference'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),index=True)
    amount:Mapped[int]=mapped_column(BigInteger)
    method:Mapped[str]=mapped_column(String(16))
    reference:Mapped[str]=mapped_column(String(120))
    actor:Mapped[str]=mapped_column(String(64))
    created:Mapped[str]=mapped_column(String(40))
    status:Mapped[str]=mapped_column(String(16),default='pending')
    reviewed_by:Mapped[str|None]=mapped_column(String(64))
    reviewed_at:Mapped[str|None]=mapped_column(String(40))
    review_note:Mapped[str|None]=mapped_column(Text)
class CollectionReconciliation(Base):
    # Additive table: keep all previous collections and their original references intact.
    __tablename__='collection_reconciliation'
    __table_args__=(UniqueConstraint('method','external_reference'),)
    collection_id:Mapped[int]=mapped_column(ForeignKey('shipment_collections.id'),primary_key=True)
    method:Mapped[str]=mapped_column(String(16))
    external_reference:Mapped[str|None]=mapped_column(String(120))
    evidence_id:Mapped[int|None]=mapped_column(ForeignKey('evidence.id'),unique=True)

class CreditNote(Base):
    __tablename__='shipment_credit_notes'
    __table_args__=(UniqueConstraint('shipment_id','reference'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    shipment_id:Mapped[int]=mapped_column(ForeignKey('shipments.id'),index=True)
    amount:Mapped[int]=mapped_column(BigInteger)
    reference:Mapped[str]=mapped_column(String(120))
    actor:Mapped[str]=mapped_column(String(64))
    created:Mapped[str]=mapped_column(String(40))
    reason:Mapped[str]=mapped_column(Text)

class Audit(Base):
    __tablename__='audit'
    id:Mapped[int]=mapped_column(primary_key=True); shipment_id:Mapped[int|None]=mapped_column(ForeignKey('shipments.id'),index=True); actor:Mapped[str]=mapped_column(String(64)); event:Mapped[str]=mapped_column(String(80)); at:Mapped[str]=mapped_column(String(40)); detail:Mapped[str]=mapped_column(Text); previous:Mapped[str]=mapped_column(String(64)); digest:Mapped[str]=mapped_column(String(64))

def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def epoch(): return int(dt.datetime.now(dt.timezone.utc).timestamp())
def sha(s): return hashlib.sha256(s.encode() if isinstance(s,str) else s).hexdigest()
def mac(s): return hmac.new(SECRET.encode(),s.encode(),hashlib.sha256).hexdigest()
def fail(msg,code=400): raise HTTPException(code,msg)
def db():
    with SessionLocal() as s:
        try: yield s
        except: s.rollback(); raise

def record(s,u,event,shipment=None,detail=''):
    # Shipment row is locked by mutations; audit is chained separately per shipment.
    sid=shipment.id if shipment else None
    prev=s.scalar(select(Audit).where(Audit.shipment_id==sid).order_by(Audit.id.desc()).limit(1)); p=prev.digest if prev else '0'*64
    at=now(); actor=u.username if u else 'system'; body=json.dumps([sid,actor,event,at,detail,p],separators=(',',':'))
    s.add(Audit(shipment_id=sid,actor=actor,event=event,at=at,detail=detail,previous=p,digest=mac(body)))

def seed(s):
    if s.scalar(select(func.count(User.id))): return
    pwd=os.getenv('ADMIN_PASSWORD','DemoAdmin!2026' if DEMO else '')
    if len(pwd)<14: raise RuntimeError('Set ADMIN_PASSWORD to a unique password of at least 14 characters')
    s.add(User(username='admin',password=ph.hash(pwd),role='admin',active=True))
    if DEMO:
        s.add_all([User(username='driver',password=ph.hash('DemoDriver!2026'),role='driver',active=True),User(username='warehouse',password=ph.hash('DemoWarehouse!2026'),role='warehouse',active=True)])
        s.flush(); driver=s.scalar(select(User).where(User.username=='driver')); c=Customer(name='ABC Medical Store (demo)',phone='9000000000',address='Guwahati · fictional customer',lat='26.1445',lon='91.7362'); s.add(c);s.flush()
        sh=Shipment(invoice='BM-DEMO-1001',customer_id=c.id,driver_id=driver.id,cartons=2,status='dispatched',created=now());s.add(sh);s.flush()
        s.add_all([Line(shipment_id=sh.id,product='Sample medicine A',batch='DEMO-A',expiry='2030-01-01',qty=20),Line(shipment_id=sh.id,product='Sample medicine B',batch='DEMO-B',expiry='2030-01-01',qty=10)]);record(s,None,'demo_created',sh)
    s.commit()
@asynccontextmanager
async def life(app):
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        seed(s)
        if not s.get(MessageCentralLock,1):
            s.add(MessageCentralLock(id=1,revision=0))
            try:s.commit()
            except IntegrityError:s.rollback()
    yield
app=FastAPI(title='PharmaTrack Nexus API',version='3.2.0',lifespan=life,docs_url='/api/docs' if DEMO else None,redoc_url=None,openapi_url='/api/openapi.json' if DEMO else None)
@app.middleware('http')
async def headers(req,call_next):
    r=await call_next(req);r.headers['X-Content-Type-Options']='nosniff';r.headers['Cache-Control']='no-store';r.headers['Referrer-Policy']='no-referrer';return r
bearer=HTTPBearer(auto_error=False)
def auth(t:HTTPAuthorizationCredentials|None=Depends(bearer),s:Session=Depends(db)):
    if not t: fail('Sign in required',401)
    session=s.get(Token,sha(t.credentials));u=s.get(User,session.user_id) if session and session.expires>epoch() else None
    if not u or not u.active: fail('Session expired',401)
    return u

def permit(u,*roles):
    if u.role not in roles: fail('Access denied',403)

def shipment(s,u,id,lock=False):
    q=select(Shipment).where(Shipment.id==id); sh=s.scalar(q.with_for_update() if lock else q)
    if not sh or (u.role=='driver' and sh.driver_id!=u.id): fail('Shipment not found',404)
    return sh

def lines(s,sh): return list(s.scalars(select(Line).where(Line.shipment_id==sh.id).order_by(Line.id)))
def evid(s,sh): return list(s.scalars(select(Evidence).where(Evidence.shipment_id==sh.id)))
def indian_phone(value):
    # Customer records can contain a national number or +91 international number.
    v=str(value).strip()
    if re.fullmatch(r'[6-9][0-9]{9}',v):return '+91'+v
    if re.fullmatch(r'\+?91[6-9][0-9]{9}',v):return '+'+v.lstrip('+')
    return None

def pe_config():
    cid=os.getenv('PHONE_EMAIL_CLIENT_ID','').strip()
    origin=os.getenv('PHONE_EMAIL_APP_ORIGIN','http://127.0.0.1:5173' if DEMO else '').strip().rstrip('/')
    try:
        u=urlsplit(origin)
        valid=bool(u.hostname and not u.username and not u.password and not u.path and not u.query and not u.fragment and (u.scheme=='https' or (DEMO and u.scheme=='http' and u.hostname in ('localhost','127.0.0.1'))))
    except ValueError:valid=False
    return (cid,origin) if cid and valid else None

# All monetary values are integer INR paise. No floating-point accounting.
class InvoiceFinance(BaseModel):
    model_config=ConfigDict(extra='forbid')
    gross:int=Field(ge=0,le=100_000_000_000,strict=True)
    discount:int=Field(0,ge=0,le=100_000_000_000,strict=True)
    tax:int=Field(0,ge=0,le=100_000_000_000,strict=True)
    terms:Literal['collection','credit','prepaid']='collection'
    reference:str=Field(min_length=3,max_length=1000)
class CollectionInput(BaseModel):
    amount:int=Field(gt=0,le=100_000_000_000,strict=True)
    method:Literal['cash','upi','cheque','bank']
    reference:str|None=Field(None,min_length=3,max_length=120) # legacy clients only
class CollectionReview(BaseModel):
    decision:Literal['approved','rejected']
    note:str=Field(min_length=5,max_length=1000)
    external_reference:str|None=Field(None,max_length=120)
class CreditInput(BaseModel):
    amount:int=Field(gt=0,le=100_000_000_000,strict=True)
    reference:str=Field(min_length=3,max_length=120)
    reason:str=Field(min_length=5,max_length=1000)
def invoice_total(f):return f.gross-f.discount+f.tax

def finance_view(s,sh,details=True,viewer=None):
    f=s.get(ShipmentFinance,sh.id)
    if not f:return None
    ps=list(s.scalars(select(Collection).where(Collection.shipment_id==sh.id).order_by(Collection.id)))
    cs=list(s.scalars(select(CreditNote).where(CreditNote.shipment_id==sh.id).order_by(CreditNote.id)))
    total=invoice_total(f); credited=sum(c.amount for c in cs); approved=sum(x.amount for x in ps if x.status=='approved');pending=sum(x.amount for x in ps if x.status=='pending');net=total-credited;due=net-approved
    status='settled' if due==0 else 'partially_paid' if approved else 'unpaid'
    if pending:status='collection_under_review'
    # Reported receipt is not a posted credit or tax invoice.
    accepted=total if sh.status=='verified' and all(l.received==l.qty for l in lines(s,sh)) else None
    result=dict(gross=f.gross,discount=f.discount,tax=f.tax,total=total,terms=f.terms,reference=f.reference,credit=credited,net=net,approved=approved,pending=pending,due=due,available=due-pending,status=status,accepted_value=accepted)
    if details:
        reconciliations={r.collection_id:r for r in s.scalars(select(CollectionReconciliation).where(CollectionReconciliation.collection_id.in_([x.id for x in ps])))} if ps else {}
        collections=[]
        for x in ps:
            row={k:getattr(x,k) for k in ['id','amount','method','reference','actor','created','status','reviewed_by','reviewed_at','review_note']}
            r=reconciliations.get(x.id)
            row['payment_evidence_id']=r.evidence_id if r else None
            if viewer and viewer.role=='admin':row['external_reference']=r.external_reference if r else None
            collections.append(row)
        result.update(collections=collections,credits=[{k:getattr(x,k) for k in ['id','amount','reference','actor','created','reason']} for x in cs])
    return result

def set_invoice(s,u,sh,b):
    if b.discount>b.gross or invoice_total(b)>100_000_000_000 or not b.reference.strip():fail('Invalid invoice amounts or reference')
    f=s.get(ShipmentFinance,sh.id)
    if f:fail('Invoice amounts already recorded; use accounting correction outside this system',409)
    s.add(ShipmentFinance(shipment_id=sh.id,**b.model_dump()));s.flush()
    record(s,u,'invoice_value_recorded',sh,json.dumps(b.model_dump(),sort_keys=True))

def lock_finance(s,sh):
    # A write to the parent finance row serializes all money mutations on SQLite and PostgreSQL.
    r=s.execute(update(ShipmentFinance).where(ShipmentFinance.shipment_id==sh.id).values(revision=ShipmentFinance.revision+1))
    if not r.rowcount:fail('Invoice amount not recorded')
    return finance_view(s,sh)

def reference_text(value):
    result=value.strip()
    if len(result)<3:fail('Valid reference required')
    return result

def otp_status(sh):
    if sh.method=='otp_pending':return 'pending'
    if sh.method in ('message_central','mc_admin_verified'):return 'verified'
    if sh.method in ('otp','phone_email'):return 'legacy_unconfirmed'
    return 'not_recorded'

def view(s,sh,u=None,contact=False):
    c=s.get(Customer,sh.customer_id)
    return {k:getattr(sh,k) for k in ['id','invoice','customer_id','driver_id','cartons','status','created','arrival','lat','lon','accuracy','method','recipient','notes','condition','review_ref']}|{'customer':c.name,'address':c.address,**({'customer_phone':indian_phone(c.phone) or c.phone} if contact and u and (u.role in ('admin','warehouse') or (u.role=='driver' and sh.driver_id==u.id)) else {}),'phone_email_enabled':False,'otp_status':otp_status(sh),'message_central_enabled':bool(mc_token() and indian_phone(c.phone)),'customer_phone_masked':('••••••'+indian_phone(c.phone)[-4:]) if indian_phone(c.phone) else 'Unavailable','scans':json.loads(sh.scans),'lines':[{k:getattr(l,k) for k in ['id','product','batch','expiry','qty','received','returned']} for l in lines(s,sh)],'finance':finance_view(s,sh,viewer=u),'evidence':[{'id':e.id,'kind':e.kind,'digest':e.digest,'created':e.created} for e in evid(s,sh)]}
class Login(BaseModel): username:str=Field(max_length=64); password:str=Field(max_length=256)
@app.post('/api/login')
def login(b:Login,request:Request,s:Session=Depends(db)):
    key=sha('login:'+b.username.lower()); lim=s.scalar(select(Limit).where(Limit.key==key).with_for_update()); n=epoch()
    if lim and lim.until>n and lim.count>=8: fail('Too many attempts; retry later',429)
    u=s.scalar(select(User).where(User.username==b.username)); ok=False
    try: ok=ph.verify(u.password if u else dummy,b.password)
    except Exception: pass
    if not u or not u.active or not ok:
        if not lim: lim=Limit(key=key,count=0,until=n+900);s.add(lim)
        if lim.until<=n: lim.count=0;lim.until=n+900
        lim.count+=1;s.commit();fail('Invalid credentials',401)
    if lim: s.delete(lim)
    token=secrets.token_urlsafe(40);s.add(Token(id=sha(token),user_id=u.id,expires=n+8*3600));s.commit();return {'token':token,'user':{'id':u.id,'username':u.username,'role':u.role},'demo':DEMO}
@app.post('/api/logout')
def logout(t:HTTPAuthorizationCredentials=Depends(bearer),u:User=Depends(auth),s:Session=Depends(db)):
    token=s.get(Token,sha(t.credentials));s.delete(token);s.commit();return {'ok':True}
@app.get('/api/health')
def health(s:Session=Depends(db)): s.execute(select(1));return {'status':'ok','demo':DEMO}
class UserInput(BaseModel): username:str=Field(min_length=3,max_length=64,pattern=r'^[a-zA-Z0-9_.-]+$');password:str=Field(min_length=14,max_length=256);role:Literal['driver','warehouse','admin']
@app.get('/api/users')
def users(u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse');return [{'id':x.id,'username':x.username,'role':x.role,'active':x.active} for x in s.scalars(select(User).order_by(User.username))]
@app.post('/api/users',status_code=201)
def new_user(b:UserInput,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');x=User(username=b.username,password=ph.hash(b.password),role=b.role,active=True);s.add(x)
    try:s.commit()
    except IntegrityError:fail('Username already exists',409)
    return {'id':x.id}
class CustomerInput(BaseModel): name:str=Field(min_length=2,max_length=160);phone:str=Field(pattern=r'^\+?[0-9]{10,15}$');address:str=Field(min_length=3,max_length=1000);lat:float|None=Field(None,ge=-90,le=90);lon:float|None=Field(None,ge=-180,le=180);location_attribution:str|None=Field(None,max_length=300);location_kind:str|None=Field(None,max_length=32)
class CustomerGeocodeInput(BaseModel):
    address:str=Field(min_length=3,max_length=1000)

@app.post('/api/customers/geocode')
def customer_geocode(b:CustomerGeocodeInput,u:User=Depends(auth)):
    permit(u,'admin','warehouse')
    key=os.getenv('GEOAPIFY_API_KEY','').strip()
    if not key: fail('Address lookup is not configured. Enter coordinates manually or save without a location.',503)
    address=b.address.strip()
    if len(address)<3: fail('Enter a complete business address')
    # Send only the address, not customer name, phone, shipment or user details.
    try:
        r=httpx.get('https://api.geoapify.com/v1/geocode/search',params={'text':address,'format':'json','filter':'countrycode:in','lang':'en','limit':5,'apiKey':key},timeout=10,follow_redirects=False)
        if r.status_code==429: fail('Geocoding quota or rate limit reached. Try later or use manual coordinates.',429)
        if r.status_code!=200: fail('Address lookup provider unavailable. Check configuration or use manual coordinates.',502)
        payload=r.json()
        if not isinstance(payload,dict) or not isinstance(payload.get('results'),list): fail('Invalid address lookup response',502)
    except (httpx.HTTPError,ValueError):
        fail('Address lookup unavailable. Try again or use manual coordinates.',502)
    results=[]
    for x in payload['results'][:5]:
        if not isinstance(x,dict) or x.get('country_code')!='in': continue
        try:
            lat,lon=float(x['lat']),float(x['lon'])
            rank=x.get('rank') or {}
            confidence=float(rank.get('confidence',0))
            if not all(map(math.isfinite,(lat,lon,confidence))) or not -90<=lat<=90 or not -180<=lon<=180 or not 0<=confidence<=1: continue
            label=str(x.get('formatted') or '').strip()[:1000]
            if not label: continue
            kind=str(x.get('result_type','unknown'))[:32]
            source=x.get('datasource') or {}
            results.append({'lat':lat,'lon':lon,'label':label,'kind':kind,'confidence':confidence,'precise':kind in ('building','amenity') and confidence>=0.8,'attribution':str(source.get('attribution') or 'Geoapify / OpenStreetMap')[:300]})
        except (KeyError,TypeError,ValueError,AttributeError): continue
    return {'results':results}

@app.get('/api/customers')
def customers(u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse','qa')
    return [{k:getattr(c,k) for k in ['id','name','phone','address','lat','lon']}|{'location_attribution':src.attribution if src else None,'location_kind':src.kind if src else None} for c,src in s.execute(select(Customer,CustomerLocationSource).outerjoin(CustomerLocationSource,CustomerLocationSource.customer_id==Customer.id).order_by(Customer.name))]
@app.post('/api/customers',status_code=201)
def new_customer(b:CustomerInput,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse')
    if (b.lat is None)!=(b.lon is None): fail('Enter both latitude and longitude, or leave both blank')
    if b.lat is not None and not all(map(math.isfinite,(b.lat,b.lon))): fail('Invalid coordinates')
    d=b.model_dump(exclude={'location_attribution','location_kind'});d.update(lat=str(b.lat) if b.lat is not None else None,lon=str(b.lon) if b.lon is not None else None);c=Customer(**d);s.add(c);s.flush()
    if b.lat is not None and b.location_attribution:
        s.add(CustomerLocationSource(customer_id=c.id,attribution=b.location_attribution,kind=b.location_kind or 'unknown'))
    s.commit();return {'id':c.id}
class Product(BaseModel): product:str=Field(min_length=1,max_length=160);batch:str=Field(min_length=1,max_length=100);expiry:dt.date;qty:int=Field(gt=0,le=1000000)
class Manifest(BaseModel): invoice:str=Field(min_length=1,max_length=80,pattern=r'^[a-zA-Z0-9_/-]+$');customer_id:int;driver_id:int;cartons:int=Field(ge=1,le=1000);lines:list[Product]=Field(min_length=1,max_length=100);finance:InvoiceFinance|None=None
@app.post('/api/shipments',status_code=201)
def create(b:Manifest,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse');driver=s.get(User,b.driver_id)
    if not s.get(Customer,b.customer_id) or not driver or driver.role!='driver' or not driver.active: fail('Invalid customer or driver')
    if any(l.expiry<=dt.date.today() for l in b.lines):fail('Expired products cannot be dispatched')
    sh=Shipment(**b.model_dump(exclude={'lines','finance'}),status='created',created=now());s.add(sh)
    try:s.flush()
    except IntegrityError:fail('Duplicate invoice',409)
    for l in b.lines:s.add(Line(shipment_id=sh.id,**l.model_dump(exclude={'expiry'}),expiry=str(l.expiry)))
    record(s,u,'manifest_created',sh)
    if b.finance:set_invoice(s,u,sh,b.finance)
    s.commit();return view(s,sh,u,contact=True)
@app.post('/api/shipments/{id}/finance')
def add_finance(id:int,b:InvoiceFinance,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse');sh=shipment(s,u,id,True)
    if sh.status!='created':permit(u,'admin')
    try:set_invoice(s,u,sh,b);s.commit()
    except IntegrityError:fail('Invoice amount already recorded',409)
    return view(s,sh,u,contact=True)
@app.post('/api/shipments/{id}/collection')
def add_collection(id:int,b:CollectionInput,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','driver');sh=shipment(s,u,id,True)
    if sh.status not in ['arrived','review','provisional','verified','disputed']:fail('Delivery must have arrived')
    f=lock_finance(s,sh);ref=reference_text(b.reference) if b.reference is not None else 'COL-'+secrets.token_hex(12).upper()
    if b.amount>f['available']:fail('Amount exceeds available invoice balance')
    if s.scalar(select(Collection.id).where(Collection.shipment_id==id,Collection.reference==ref)):fail('Collection reference already recorded',409)
    x=Collection(shipment_id=id,amount=b.amount,method=b.method,reference=ref,actor=u.username,created=now(),status='pending');s.add(x);s.flush()
    s.add(CollectionReconciliation(collection_id=x.id,method=x.method));record(s,u,'collection_reported',sh,json.dumps({'id':x.id,'amount':x.amount,'method':x.method,'reference':ref}));s.commit();return view(s,sh,u,contact=True)
@app.post('/api/shipments/{id}/collection/{cid}/review')
def review_collection(id:int,cid:int,b:CollectionReview,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');sh=shipment(s,u,id,True);lock_finance(s,sh)
    x=s.get(Collection,cid)
    if not x or x.shipment_id!=id:fail('Collection not found',404)
    if x.status!='pending':fail('Collection already reviewed',409)
    if len(b.note.strip())<5:fail('Review note required')
    ext=(b.external_reference or '').strip().upper()
    if b.decision=='approved' and x.method!='cash' and len(ext)<3:fail('Enter the actual cleared payment reference before approval')
    if ext and len(ext)<3:fail('Payment reference must contain at least 3 characters')
    r=s.get(CollectionReconciliation,cid)
    if not r:r=CollectionReconciliation(collection_id=cid,method=x.method);s.add(r)
    if b.decision=='approved' and ext:
        if s.scalar(select(CollectionReconciliation.collection_id).where(CollectionReconciliation.method==x.method,CollectionReconciliation.external_reference==ext,CollectionReconciliation.collection_id!=cid)):fail('Payment reference already reconciled',409)
        r.external_reference=ext
    x.status=b.decision;x.reviewed_by=u.username;x.reviewed_at=now();x.review_note=b.note
    record(s,u,'collection_'+b.decision,sh,json.dumps({'id':cid,'amount':x.amount,'note':b.note,'external_reference':r.external_reference}))
    try:s.commit()
    except IntegrityError:s.rollback();fail('Payment reference already reconciled',409)
    return view(s,sh,u,contact=True)
@app.post('/api/shipments/{id}/credit')
def add_credit(id:int,b:CreditInput,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');sh=shipment(s,u,id,True)
    if sh.status not in ['review','provisional','disputed','verified','failed'] or not any(l.returned>0 for l in lines(s,sh)):fail('Recorded quarantine return required before credit entry')
    f=lock_finance(s,sh);ref=reference_text(b.reference)
    if len(b.reason.strip())<5:fail('Credit reason required')
    if b.amount>f['available']:fail('Credit exceeds unreserved balance; refund/accounting adjustment must be handled in ERP')
    if s.scalar(select(CreditNote.id).where(CreditNote.shipment_id==id,CreditNote.reference==ref)):fail('Credit reference already recorded',409)
    x=CreditNote(shipment_id=id,amount=b.amount,reference=ref,reason=b.reason,actor=u.username,created=now());s.add(x);s.flush()
    record(s,u,'erp_credit_recorded',sh,json.dumps({'id':x.id,'amount':x.amount,'reference':ref,'reason':b.reason}));s.commit();return view(s,sh,u,contact=True)
@app.get('/api/finance/summary')
def finance_summary(u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');tot=dict(invoice=0,dispatched=0,verified=0,approved=0,pending=0,credit=0,due=0,disputed=0,missing=0)
    dispatched_ids=set(s.scalars(select(Audit.shipment_id).where(Audit.event.in_(['dispatched','demo_created']))))
    for sh in s.scalars(select(Shipment)):
        f=finance_view(s,sh,False)
        if not f:tot['missing']+=1;continue
        tot['invoice']+=f['total']
        if sh.id in dispatched_ids:tot['dispatched']+=f['total']
        if sh.status=='verified':tot['verified']+=f['total']
        if sh.status=='disputed':tot['disputed']+=f['total']
        for k in ['approved','pending','credit','due']:tot[k]+=f[k]
    return tot
@app.get('/api/finance/export')
def finance_export(u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');out=io.StringIO();w=csv.writer(out);w.writerow(['invoice','delivery_status','currency','invoice_amount','approved_erp_credit','confirmed_collection','pending_collection','invoice_balance','payment_status'])
    for sh in s.scalars(select(Shipment).order_by(Shipment.id)):
        f=finance_view(s,sh,False);inv="'"+sh.invoice if sh.invoice.startswith(('=','+','-','@')) else sh.invoice
        amounts=[f[k] for k in ['total','credit','approved','pending','due']] if f else []
        w.writerow([inv,sh.status,'INR']+([f'{v//100}.{v%100:02d}' for v in amounts]+[f['status']] if f else ['']*5+['not_recorded']))
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=finance-reconciliation.csv'})

@app.get('/api/shipments')
def list_shipments(limit:int=100,offset:int=0,review_only:bool=False,u:User=Depends(auth),s:Session=Depends(db)):
    q=select(Shipment);q=q.where(Shipment.driver_id==u.id) if u.role=='driver' else q
    if review_only:
        permit(u,'admin');q=q.where(Shipment.status.in_(['review','provisional']))
    return [view(s,x,u) for x in s.scalars(q.order_by(Shipment.id.desc()).limit(max(1,min(200,limit))).offset(max(0,offset)))]
@app.get('/api/shipments/{id}')
def get_sh(id:int,u:User=Depends(auth),s:Session=Depends(db)):return view(s,shipment(s,u,id),u,contact=True)
@app.post('/api/shipments/{id}/dispatch')
def dispatch(id:int,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse');sh=shipment(s,u,id,True)
    if sh.status!='created' or any(l.expiry<=str(dt.date.today()) for l in lines(s,sh)): fail('Cannot dispatch this shipment')
    sh.status='dispatched';record(s,u,'dispatched',sh);s.commit();return view(s,sh,u,contact=True)
class Arrival(BaseModel): lat:float|None=Field(None,ge=-90,le=90);lon:float|None=Field(None,ge=-180,le=180);accuracy:int|None=Field(None,ge=0,le=100000)
@app.post('/api/shipments/{id}/arrive')
def arrive(id:int,b:Arrival,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');sh=shipment(s,u,id,True)
    if sh.status!='dispatched':fail('Shipment is not dispatched')
    sh.status='arrived';sh.arrival=now();sh.lat=str(b.lat) if b.lat is not None else None;sh.lon=str(b.lon) if b.lon is not None else None;sh.accuracy=b.accuracy;record(s,u,'arrived',sh);s.commit();return view(s,sh,u,contact=True)
class Scan(BaseModel): code:str=Field(max_length=100)
@app.post('/api/shipments/{id}/scan')
def scan(id:int,b:Scan,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');sh=shipment(s,u,id,True)
    if sh.status!='arrived':fail('Arrival required')
    if b.code not in {f'{sh.invoice}-C{i}' for i in range(1,sh.cartons+1)}:fail('Carton does not belong to shipment')
    scans=set(json.loads(sh.scans));scans.add(b.code);sh.scans=json.dumps(sorted(scans));record(s,u,'carton_scanned',sh,b.code);s.commit();return view(s,sh,u,contact=True)
@app.post('/api/shipments/{id}/evidence/{kind}')
async def upload(id:int,kind:Literal['photo','signature','challan'],file:UploadFile=File(...),u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');sh=shipment(s,u,id,True)
    if sh.status!='arrived':fail('Arrival required')
    if len([e for e in evid(s,sh) if e.kind!='payment'])>=12:fail('Evidence limit reached')
    raw=await file.read(5*1024*1024+1)
    if len(raw)>5*1024*1024:fail('Image exceeds 5 MB',413)
    try:
        im=Image.open(io.BytesIO(raw));assert im.format in ['JPEG','PNG','WEBP'] and 0<im.width*im.height<=16000000;im.load();out=io.BytesIO();im.convert('RGB').save(out,'JPEG',quality=90);clean=out.getvalue()
    except Exception:fail('Invalid image')
    digest=sha(clean);duplicate=s.scalar(select(Evidence.id).where(Evidence.digest==digest,Evidence.shipment_id!=sh.id,Evidence.kind!='payment'));e=Evidence(shipment_id=sh.id,kind=kind,digest=digest,data=cipher.encrypt(clean),created=now());s.add(e);record(s,u,'evidence_uploaded',sh,kind+(' duplicate_other_shipment' if duplicate else ''));s.commit();return {'id':e.id,'digest':digest,'duplicate':bool(duplicate)}
@app.post('/api/shipments/{id}/collection/{cid}/evidence')
async def collection_evidence(id:int,cid:int,file:UploadFile=File(...),u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','driver');sh=shipment(s,u,id,True);lock_finance(s,sh)
    x=s.get(Collection,cid)
    if not x or x.shipment_id!=id:fail('Collection not found',404)
    if x.status!='pending':fail('Only pending collections accept payment evidence')
    if u.role=='driver' and x.actor!=u.username:fail('Access denied',403)
    r=s.get(CollectionReconciliation,cid)
    if not r:r=CollectionReconciliation(collection_id=cid,method=x.method);s.add(r)
    if r.evidence_id:fail('Payment evidence already attached',409)
    raw=await file.read(5*1024*1024+1)
    if len(raw)>5*1024*1024:fail('Image exceeds 5 MB',413)
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ['JPEG','PNG','WEBP'] or not 0<im.width*im.height<=16000000:raise ValueError('Invalid image')
            im.load();out=io.BytesIO();im.convert('RGB').save(out,'JPEG',quality=90);clean=out.getvalue()
    except Exception:fail('Invalid image')
    e=Evidence(shipment_id=id,kind='payment',digest=sha(clean),data=cipher.encrypt(clean),created=now());s.add(e);s.flush();r.evidence_id=e.id
    record(s,u,'payment_evidence_attached',sh,json.dumps({'collection_id':cid,'evidence_id':e.id}));s.commit();return view(s,sh,u,contact=True)
@app.get('/api/evidence/{id}')
def download(id:int,u:User=Depends(auth),s:Session=Depends(db)):
    # Original evidence files are restricted to office staff.
    permit(u,'admin','qa','warehouse')
    e=s.get(Evidence,id)
    if not e:fail('Not found',404)
    shipment(s,u,e.shipment_id);raw=cipher.decrypt(e.data)
    if sha(raw)!=e.digest:fail('Evidence integrity error',500)
    return Response(raw,media_type='image/jpeg',headers={'Cache-Control':'private, no-store'})
@app.get('/api/evidence/{id}/preview')
def preview_evidence(id:int,u:User=Depends(auth),s:Session=Depends(db)):
    # Never return the original image bytes from this driver-only endpoint.
    permit(u,'driver')
    e=s.get(Evidence,id)
    if not e:fail('Not found',404)
    shipment(s,u,e.shipment_id)
    try:
        raw=cipher.decrypt(e.data)
        if not hmac.compare_digest(sha(raw),e.digest):fail('Evidence integrity error',500)
        with Image.open(io.BytesIO(raw)) as source:
            if not 0<source.width*source.height<=16000000:fail('Invalid stored image',500)
            image=source.convert('RGB')
        image.thumbnail((960,640),Image.Resampling.LANCZOS)
        # A separate, smaller derivative, visibly personalized to the viewer.
        width=max(320,image.width); height=max(100,image.height)
        canvas=Image.new('RGB',(width,height+52),'white')
        canvas.paste(image,((width-image.width)//2,(height-image.height)//2))
        draw=ImageDraw.Draw(canvas)
        font=ImageFont.load_default(size=14)
        draw.rectangle((0,height,width,height+52),fill='#164c49')
        draw.text((10,height+5),'DRIVER PREVIEW ONLY',font=font,fill='white')
        draw.text((10,height+26),f'User #{u.id} | Evidence #{e.id}',font=font,fill='white')
        # Mark the picture itself too, so simply cropping the footer is insufficient.
        overlay=Image.new('RGBA',canvas.size,(0,0,0,0))
        mark=ImageDraw.Draw(overlay)
        label=f'PREVIEW | DRIVER {u.id}'
        box=mark.textbbox((0,0),label,font=font)
        tw=box[2]-box[0]; x=max(0,(width-tw)//2); y=max(0,height//2-10)
        mark.rectangle((max(0,x-8),y-3,min(width,x+tw+8),y+21),fill=(0,45,43,100))
        mark.text((x,y),label,font=font,fill=(255,255,255,220),stroke_width=1,stroke_fill=(0,40,38,160))
        result=Image.alpha_composite(canvas.convert('RGBA'),overlay).convert('RGB')
        out=io.BytesIO();result.save(out,'JPEG',quality=76,optimize=True)
    except HTTPException:raise
    except Exception:fail('Evidence preview unavailable',500)
    return Response(out.getvalue(),media_type='image/jpeg',headers={'Cache-Control':'private, no-store','Content-Disposition':'inline'})
def mc_token():
    return os.getenv('MESSAGE_CENTRAL_AUTH_TOKEN','').strip()

def mc_request(method,path,params):
    token=mc_token()
    if not token:fail('Message Central not configured; use signature or challan',503)
    try:
        r=httpx.request(method,'https://cpaas.messagecentral.com'+path,params=params,headers={'authToken':token,'Accept':'application/json'},timeout=10,follow_redirects=False)
        # Never echo provider bodies, OTPs, URLs or credentials to clients or logs.
        if r.status_code in (401,403):fail('Message Central credentials rejected; contact admin',503)
        if r.status_code==429:fail('Message Central rate limit; retry later',429)
        if r.status_code>=500 or 300<=r.status_code<400:fail('Message Central unavailable; retry later',503)
        result=r.json()
        if not isinstance(result,dict):fail('Invalid Message Central response',503)
        if not 200<=r.status_code<300:return {'responseCode':r.status_code}
        return result
    except (httpx.HTTPError,ValueError):fail('Message Central unavailable; retry later',503)

def mc_success(result):
    data=result.get('data')
    return data if str(result.get('responseCode'))=='200' and isinstance(data,dict) and str(data.get('responseCode','200'))=='200' else None

@app.post('/api/shipments/{id}/otp')
def otp(id:int,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');shipment(s,u,id);fail('Legacy OTP disabled; use Message Central or signed evidence',410)

class Receipt(BaseModel): method:Literal['otp','phone_email','message_central','otp_pending','signature','challan','office','refusal'];recipient:str=Field(max_length=160);condition:Literal['good','partial','damaged','rejected'];quantities:dict[int,int];otp:str=Field('',max_length=10);notes:str=Field('',max_length=2000);phone_email_state:str=Field('',max_length=64);phone_email_token:str=Field('',max_length=4096);mc_attempt:str=Field('',max_length=64)

def mc_digest(b):
    return mac('mc-receipt:'+json.dumps(b.model_dump(include={'method','recipient','condition','quantities','notes'}),sort_keys=True,separators=(',',':')))

@app.post('/api/shipments/{id}/phone-email/start')
def phone_email_start(id:int,b:Receipt,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');shipment(s,u,id);fail('Phone.Email disabled; fresh shipment OTP required',410)

@app.post('/api/shipments/{id}/message-central/send')
def message_central_send(id:int,b:Receipt,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');sh=shipment(s,u,id,True)
    if sh.status!='arrived' or b.method!='message_central':fail('Arrival and Message Central receipt required')
    return send_mc(s,u,sh,b)

def send_mc(s,u,sh,b):
    id=sh.id
    if not mc_token():fail('Message Central not configured; contact admin',503)
    ls=lines(s,sh)
    if not b.recipient.strip() or set(b.quantities)!={l.id for l in ls} or any(not 0<=b.quantities[l.id]<=l.qty for l in ls):fail('Enter recipient and valid received quantities first')
    if (b.condition=='good' and any(b.quantities[l.id]!=l.qty for l in ls)) or (b.condition=='rejected' and any(b.quantities.values())):fail('Receipt condition does not match quantities')
    phone=indian_phone(s.get(Customer,sh.customer_id).phone)
    if not phone:fail('Valid registered Indian mobile required')
    # Prevent accidental SMS to the built-in fictional demo customer.
    if DEMO and s.get(Customer,sh.customer_id).name=='ABC Medical Store (demo)':fail('Use a test customer with your own active mobile number')
    n=epoch();digest=mac('mc-phone:'+phone)
    # Serialize reservations across workers, including SQLite, before checking quotas.
    s.execute(update(MessageCentralLock).where(MessageCentralLock.id==1).values(revision=MessageCentralLock.revision+1))
    recent=lambda *args:s.scalar(select(func.count(MessageCentralAttempt.id)).where(*args))
    if recent(MessageCentralAttempt.shipment_id==id,MessageCentralAttempt.created>n-60):fail('Wait 60 seconds before requesting another OTP',429)
    if recent(MessageCentralAttempt.phone_digest==digest,MessageCentralAttempt.created>n-600)>=3 or recent(MessageCentralAttempt.shipment_id==id,MessageCentralAttempt.created>n-600)>=3:fail('OTP request limit reached; retry later',429)
    s.execute(update(MessageCentralAttempt).where(MessageCentralAttempt.shipment_id==id,MessageCentralAttempt.consumed==False).values(consumed=True))
    attempt=MessageCentralAttempt(id=secrets.token_urlsafe(32),shipment_id=id,driver_id=u.id,phone_digest=digest,receipt_digest=mc_digest(b),created=n,expires=n+300,attempts=0,consumed=False)
    s.add(attempt);record(s,u,'mc_send_requested',sh);s.commit()
    # Reservation persists even when a provider call times out (it may have sent an SMS).
    result=mc_request('POST','/verification/v3/send',{'countryCode':'91','flowType':'SMS','mobileNumber':phone[3:],'otpLength':6})
    data=mc_success(result)
    if not data:fail('SMS request rejected; check Message Central credits and account',503)
    vid=str(data.get('verificationId',''))
    if not re.fullmatch(r'[0-9]{1,100}',vid) or indian_phone(data.get('mobileNumber',''))!=phone:fail('Unexpected SMS provider response',503)
    # Honor provider timeout when present, never allow more than five minutes.
    try:ttl=max(1,min(300,int(data.get('timeout',300))))
    except (ValueError,TypeError):ttl=300
    attempt=s.get(MessageCentralAttempt,attempt.id,populate_existing=True)
    if attempt.consumed:fail('OTP request superseded; request a fresh code',409)
    attempt.provider_id=vid;attempt.expires=min(attempt.created+300,epoch()+ttl)
    try:record(s,u,'mc_sms_requested',sh);s.commit()
    except IntegrityError:fail('Provider verification ID already used; request a fresh OTP',409)
    return {'attempt':attempt.id,'sent':True,'expires_in':max(0,attempt.expires-epoch()),'masked_phone':'••••••'+phone[-4:]}

def validate_mc(s,u,sh,b):
    if not mc_token():fail('Message Central not configured',503)
    if not re.fullmatch(r'[0-9]{6}',b.otp):fail('Enter the six-digit SMS OTP')
    a=s.scalar(select(MessageCentralAttempt).where(MessageCentralAttempt.id==b.mc_attempt).with_for_update())
    if not a or a.shipment_id!=sh.id or a.driver_id!=u.id or a.consumed or not a.provider_id or a.expires<=epoch() or a.attempts>=5:fail('OTP expired, locked or invalid; request a fresh OTP')
    phone=indian_phone(s.get(Customer,sh.customer_id).phone)
    if not phone or not hmac.compare_digest(a.phone_digest,mac('mc-phone:'+phone)) or not hmac.compare_digest(a.receipt_digest,mc_digest(b)):fail('Receipt or registered phone changed; request a fresh OTP')
    # Claim a validation attempt atomically before calling provider; hold write lock until completion.
    claimed=s.execute(update(MessageCentralAttempt).where(MessageCentralAttempt.id==a.id,MessageCentralAttempt.consumed==False,MessageCentralAttempt.attempts<5,MessageCentralAttempt.expires>epoch()).values(attempts=MessageCentralAttempt.attempts+1))
    if claimed.rowcount!=1:fail('OTP no longer active; request a fresh OTP')
    try:result=mc_request('GET','/verification/v3/validateOtp',{'verificationId':a.provider_id,'code':b.otp})
    except HTTPException:
        record(s,u,'mc_validation_unavailable',sh);s.commit();raise
    data=mc_success(result)
    if not data or data.get('verificationStatus')!='VERIFICATION_COMPLETED':
        record(s,u,'mc_otp_rejected',sh);s.commit();fail('OTP not verified; check the SMS code or request a fresh OTP')
    # Require provider confirmation for the same ID and same phone.
    if str(data.get('verificationId',data.get('verficationId','')))!=a.provider_id or indian_phone(data.get('mobileNumber',''))!=phone or a.expires<=epoch():
        a.consumed=True;record(s,u,'mc_response_mismatch',sh);s.commit();fail('Provider verification does not match this shipment; request a fresh OTP')
    a.consumed=True;record(s,u,'mc_otp_verified',sh,'Fresh provider OTP verified; administrator review required')

@app.post('/api/shipments/{id}/complete')
def complete(id:int,b:Receipt,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'driver');sh=shipment(s,u,id,True);ls=lines(s,sh);es=evid(s,sh)
    if sh.status!='arrived':fail('Arrival required')
    if set(b.quantities)!={l.id for l in ls} or any(not 0<=b.quantities[l.id]<=l.qty for l in ls):fail('Invalid line quantities')
    if b.method in ('otp','phone_email'):fail('Legacy verification disabled; use Message Central or signed evidence',410)
    if b.method in ['signature','challan'] and not any(e.kind==b.method for e in es):fail('Required evidence missing')
    if b.method!='refusal' and not b.recipient.strip():fail('Recipient name required')
    if b.method in ['office','refusal','otp_pending'] and not b.notes.strip():fail('Explanation required')
    full=all(b.quantities[l.id]==l.qty for l in ls); complete_scan=len(json.loads(sh.scans))==sh.cartons
    if b.condition=='good' and not full:fail('Short quantities require partial/damaged/rejected condition')
    if b.condition=='rejected' and any(b.quantities.values()):fail('Rejected delivery cannot have accepted quantities')
    if b.method=='message_central':validate_mc(s,u,sh,b)
    # A deferred submission is never OTP proof. Retire any outstanding driver challenge.
    if b.method=='otp_pending':
        s.execute(update(MessageCentralAttempt).where(MessageCentralAttempt.shipment_id==id,MessageCentralAttempt.consumed==False).values(consumed=True))
        record(s,u,'otp_deferred',sh,'Driver submitted without OTP; administrator verification pending')
    for l in ls:l.received=b.quantities[l.id]
    sh.method=b.method;sh.recipient=b.recipient;sh.condition=b.condition;sh.notes=b.notes;sh.otp_hash=None
    # OTP proves acknowledgement, not actual product condition. Conservative review for missing or anomalous evidence.
    c=s.get(Customer,sh.customer_id);near=False
    if None not in (c.lat,c.lon,sh.lat,sh.lon,sh.accuracy):
        a,b1,c1,d=map(math.radians,map(float,[c.lat,c.lon,sh.lat,sh.lon]));v=math.sin((c1-a)/2)**2+math.cos(a)*math.cos(c1)*math.sin((d-b1)/2)**2;near=6371000*2*math.asin(min(1,math.sqrt(v)))<=250 and sh.accuracy<=100
    dup=any(s.scalar(select(Evidence.id).where(Evidence.digest==e.digest,Evidence.shipment_id!=id,Evidence.kind!='payment')) for e in es if e.kind!='payment')
    sh.status='review'
    record(s,u,'receipt_submitted',sh,sh.status);s.commit();return view(s,sh,u,contact=True)
def pending_receipt(s,sh):
    if sh.method!='otp_pending' or sh.status not in ('review','provisional'):
        fail('Shipment is not awaiting deferred OTP verification')
    return Receipt(method='message_central',recipient=sh.recipient or '',condition=sh.condition,
                   quantities={l.id:l.received for l in lines(s,sh)},notes=sh.notes or '')

@app.post('/api/shipments/{id}/message-central/admin-send')
def admin_mc_send(id:int,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');sh=shipment(s,u,id,True)
    # Reconstruct from the saved receipt; the administrator cannot change receipt data here.
    s.execute(update(MessageCentralLock).where(MessageCentralLock.id==1).values(revision=MessageCentralLock.revision+1))
    s.refresh(sh)
    return send_mc(s,u,sh,pending_receipt(s,sh))

class DeferredOTP(BaseModel):
    mc_attempt:str=Field(min_length=1,max_length=64)
    otp:str=Field(pattern=r'^[0-9]{6}$')

@app.post('/api/shipments/{id}/message-central/admin-verify')
def admin_mc_verify(id:int,b:DeferredOTP,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');sh=shipment(s,u,id,True)
    # Serialize the deferred verification and review state transitions on SQLite as well.
    s.execute(update(MessageCentralLock).where(MessageCentralLock.id==1).values(revision=MessageCentralLock.revision+1))
    s.refresh(sh)
    saved=pending_receipt(s,sh).model_copy(update={'mc_attempt':b.mc_attempt,'otp':b.otp})
    validate_mc(s,u,sh,saved)
    sh.method='mc_admin_verified';sh.status='review'
    record(s,u,'deferred_otp_verified',sh,'Administrator verified fresh SMS for saved receipt; final delivery review still required')
    s.commit();return view(s,sh,u,contact=True)

class Review(BaseModel): decision:Literal['verified','provisional','disputed'];reference:str=Field(min_length=5,max_length=2000)
@app.post('/api/shipments/{id}/review')
def review(id:int,b:Review,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin');sh=shipment(s,u,id,True)
    s.execute(update(MessageCentralLock).where(MessageCentralLock.id==1).values(revision=MessageCentralLock.revision+1))
    s.refresh(sh)
    if sh.status not in ['review','provisional']:fail('Not awaiting review')
    if b.decision=='verified' and sh.method=='otp_pending':fail('OTP verification pending; complete fresh administrator SMS verification first')
    if b.decision=='verified' and (sh.method=='refusal' or sh.condition!='good' or any(l.received!=l.qty for l in lines(s,sh))):fail('No full customer acknowledgement; cannot mark verified')
    sh.status=b.decision;sh.review_ref=b.reference;record(s,u,'review_'+b.decision,sh,b.reference);s.commit();return view(s,sh,u,contact=True)
class Reason(BaseModel): reason:str=Field(min_length=5,max_length=1000)
@app.post('/api/shipments/{id}/fail')
def failed(id:int,b:Reason,u:User=Depends(auth),s:Session=Depends(db)):
    sh=shipment(s,u,id,True)
    if sh.status not in ['created','dispatched','arrived']:fail('Cannot fail completed delivery')
    if u.role not in ['driver','admin','warehouse']:fail('Access denied',403)
    sh.status='failed';sh.notes=b.reason;record(s,u,'failed',sh,b.reason);s.commit();return view(s,sh,u,contact=True)
class Return(BaseModel): quantities:dict[int,int];reference:str=Field(min_length=5,max_length=1000)
@app.post('/api/shipments/{id}/return')
def returns(id:int,b:Return,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse');sh=shipment(s,u,id,True)
    if sh.status not in ['failed','review','provisional','disputed','verified']:fail('Delivery not closed')
    ls={l.id:l for l in lines(s,sh)}
    if not b.quantities or any(k not in ls or n<0 or n>ls[k].qty-(ls[k].received or 0)-ls[k].returned for k,n in b.quantities.items()) or sum(b.quantities.values())<=0:fail('Invalid return quantity')
    for k,n in b.quantities.items():ls[k].returned+=n
    record(s,u,'quarantine_intake',sh,b.reference);s.commit();return view(s,sh,u,contact=True)
@app.get('/api/shipments/{id}/audit')
def audit(id:int,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','qa','warehouse');shipment(s,u,id);rows=list(s.scalars(select(Audit).where(Audit.shipment_id==id).order_by(Audit.id)));p='0'*64;valid=True
    for a in rows:
        valid=valid and a.previous==p and hmac.compare_digest(a.digest,mac(json.dumps([id,a.actor,a.event,a.at,a.detail,p],separators=(',',':'))));p=a.digest
    return {'valid':valid,'events':[{k:getattr(a,k) for k in ['id','actor','event','at','detail','digest']} for a in rows]}
@app.get('/api/batches')
def batches(batch:str,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','qa','warehouse');return [view(s,x,u) for x in s.scalars(select(Shipment).where(Shipment.id.in_(select(Line.shipment_id).where(Line.batch==batch))).limit(200))]
@app.get('/api/export')
def export(u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','warehouse','qa');out=io.StringIO();w=csv.writer(out);w.writerow(['invoice','customer','status','product','batch','expiry','dispatched','received','quarantine','otp_status'])
    def safe(v):return "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v
    for sh,l,c in s.execute(select(Shipment,Line,Customer).join(Line,Line.shipment_id==Shipment.id).join(Customer,Customer.id==Shipment.customer_id)):
        w.writerow([safe(v) for v in [sh.invoice,c.name,sh.status,l.product,l.batch,l.expiry,l.qty,l.received,l.returned,otp_status(sh)]])
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=erp-deliveries.csv'})
@app.get('/api/metrics')
def metrics(u:User=Depends(auth),s:Session=Depends(db)):
    q=select(Shipment.status,func.count()).group_by(Shipment.status);q=q.where(Shipment.driver_id==u.id) if u.role=='driver' else q;counts=dict(s.execute(q).all());return {'counts':counts,'total':sum(counts.values()),'demo':DEMO,'ai_configured':bool(os.getenv('GROQ_API_KEY'))}
class AIInput(BaseModel): topic:Literal['operations','exceptions','quality','dispatch']
@app.post('/api/ai')
def ai(b:AIInput,u:User=Depends(auth),s:Session=Depends(db)):
    permit(u,'admin','qa','warehouse');m=metrics(u,s);counts=m['counts'];prompt=f'Provide short operational recommendations for topic {b.topic}. Aggregate shipment counts: {json.dumps(counts)}. Do not certify quality or receipt. Do not invent facts.'
    for name,url,key,model in [('Groq','https://api.groq.com/openai/v1/chat/completions',os.getenv('GROQ_API_KEY'),os.getenv('GROQ_MODEL','openai/gpt-oss-20b')),('Secondary',os.getenv('FALLBACK_URL',''),os.getenv('FALLBACK_KEY'),os.getenv('FALLBACK_MODEL',''))]:
        if not key or not url.startswith('https://') or not model:continue
        try:
            r=httpx.post(url,headers={'Authorization':'Bearer '+key},json={'model':model,'messages':[{'role':'system','content':'You are an advisory pharmaceutical logistics assistant. Use only aggregate information provided.'},{'role':'user','content':prompt}],'max_tokens':500},timeout=15);r.raise_for_status();return {'provider':name,'text':r.json()['choices'][0]['message']['content']}
        except (httpx.HTTPError,KeyError,ValueError,IndexError,TypeError):continue
    return {'provider':'Local rules','text':f"Review {counts.get('review',0)} pending exceptions; follow up {counts.get('dispatched',0)} dispatched shipments; check {counts.get('failed',0)} failed deliveries. Preserve all proof and quarantine returns. No automatic quality certification."}
