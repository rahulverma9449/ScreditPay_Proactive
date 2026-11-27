import os, csv, io, uuid, hashlib, secrets
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, Depends, HTTPException, Response, Request
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, DateTime, ForeignKey, select, UniqueConstraint, Boolean
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
import jwt
from reportlab.pdfgen import canvas
from openpyxl import Workbook, load_workbook

URL=os.getenv('DATABASE_URL','sqlite:///./screditpay.db')
SECRET=os.getenv('JWT_SECRET','local-demo-only-change-this-secret-123456789')
if os.getenv('APP_MODE','sandbox')!='sandbox': raise RuntimeError('Real money mode is not implemented')
engine=create_engine(URL,connect_args={'check_same_thread':False} if URL.startswith('sqlite') else {})
class Base(DeclarativeBase): pass
def uid(): return str(uuid.uuid4())
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
class User(Base):
    __tablename__='users'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    email:Mapped[str]=mapped_column(String(254),unique=True)
    password:Mapped[str]=mapped_column(String(255))
    name:Mapped[str]=mapped_column(String(100))
    role:Mapped[str]=mapped_column(String(20),default='customer')
    limit:Mapped[int]=mapped_column(Integer,default=5000000)
    outstanding:Mapped[int]=mapped_column(Integer,default=0)
    budget:Mapped[int]=mapped_column(Integer,default=2000000)
class Merchant(Base):
    __tablename__='merchants'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    name:Mapped[str]=mapped_column(String(100),unique=True)
    category:Mapped[str]=mapped_column(String(50))
    approved:Mapped[bool]=mapped_column(Boolean,default=False)
    owner:Mapped[str|None]=mapped_column(String(36),ForeignKey('users.id'),nullable=True)
class Tx(Base):
    __tablename__='transactions'
    __table_args__=(UniqueConstraint('user_id','key'),)
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
    key:Mapped[str]=mapped_column(String(100))
    kind:Mapped[str]=mapped_column(String(20))
    merchant:Mapped[str]=mapped_column(String(100))
    category:Mapped[str]=mapped_column(String(50))
    amount:Mapped[int]=mapped_column(Integer)
    created:Mapped[datetime]=mapped_column(DateTime,default=now)
    reference:Mapped[str|None]=mapped_column(String(36),nullable=True)
class Journal(Base):
    __tablename__='journal_lines'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    tx_id:Mapped[str]=mapped_column(ForeignKey('transactions.id'))
    account:Mapped[str]=mapped_column(String(100))
    signed_amount:Mapped[int]=mapped_column(Integer)
class Refresh(Base):
    __tablename__='refresh_sessions'
    digest:Mapped[str]=mapped_column(String(64),primary_key=True)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
    expires:Mapped[datetime]=mapped_column(DateTime)
class Expense(Base):
    __tablename__='expenses'
    __table_args__=(UniqueConstraint('user_id','fingerprint'),)
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
    description:Mapped[str]=mapped_column(String(200))
    amount:Mapped[int]=mapped_column(Integer)
    fingerprint:Mapped[str]=mapped_column(String(64))
class Ticket(Base):
    __tablename__='tickets'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
    message:Mapped[str]=mapped_column(String(2000))
    status:Mapped[str]=mapped_column(String(20),default='open')
Base.metadata.create_all(engine)
class Passwords:
    def __init__(self): self.impl=PasswordHasher()
    def hash(self, value): return self.impl.hash(value)
    def verify(self, value, encoded):
        try: return self.impl.verify(encoded,value)
        except (VerificationError, InvalidHashError): return False
passwords=Passwords()
with Session(engine) as s:
    for name,cat in [('Blinkit','Groceries'),('Swiggy','Food'),('Zomato','Food'),('Zepto','Groceries'),('BigBasket','Groceries'),('Demo Pharmacy','Health'),('Demo Electricity','Utilities')]:
        if not s.scalar(select(Merchant).where(Merchant.name==name)): s.add(Merchant(name=name,category=cat,approved=True))
    email=os.getenv('ADMIN_EMAIL'); pw=os.getenv('ADMIN_PASSWORD')
    if email and pw and not s.scalar(select(User).where(User.email==email)): s.add(User(email=email,password=passwords.hash(pw),name='Administrator',role='admin',limit=0))
    s.commit()
app=FastAPI(title='Screditpay Sandbox',version='1.0.0')
app.add_middleware(CORSMiddleware,allow_origins=os.getenv('CORS_ORIGINS','http://localhost:5173').split(','),allow_credentials=True,allow_methods=['GET','POST'],allow_headers=['Authorization','Content-Type'])
def db():
    with Session(engine) as s: yield s
bearer=OAuth2PasswordBearer(tokenUrl='/api/v1/auth/login')
def current(token:str=Depends(bearer),s:Session=Depends(db)):
    try:
        p=jwt.decode(token,SECRET,algorithms=['HS256'],options={'require':['exp','sub','typ']}); assert p['typ']=='access'
        u=s.get(User,p['sub']); assert u
        return u
    except Exception: raise HTTPException(401,'Invalid or expired session')
def digest(v): return hashlib.sha256(v.encode()).hexdigest()
def issue(u,s,response):
    raw=secrets.token_urlsafe(48); s.add(Refresh(digest=digest(raw),user_id=u.id,expires=now()+timedelta(days=14))); s.commit()
    response.set_cookie('refresh',raw,httponly=True,secure=os.getenv('SECURE_COOKIE')=='1',samesite='strict',max_age=1209600,path='/api/v1/auth')
    return {'access_token':jwt.encode({'sub':u.id,'typ':'access','exp':now()+timedelta(minutes=15)},SECRET,algorithm='HS256'),'token_type':'bearer'}
class Register(BaseModel):
    email:str=Field(min_length=5,max_length=254,pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$'); password:str=Field(min_length=10,max_length=128); name:str=Field(min_length=1,max_length=100)
class Login(BaseModel): email:str; password:str
@app.get('/health')
def health(): return {'status':'ok','mode':'sandbox'}
@app.post('/api/v1/auth/register')
def register(p:Register,response:Response,s:Session=Depends(db)):
    if s.scalar(select(User).where(User.email==p.email.lower())): raise HTTPException(409,'Email already registered')
    u=User(email=p.email.lower(),password=passwords.hash(p.password),name=p.name); s.add(u); s.commit(); return issue(u,s,response)
@app.post('/api/v1/auth/login')
def login(p:Login,response:Response,s:Session=Depends(db)):
    u=s.scalar(select(User).where(User.email==p.email.lower()))
    if not u or not passwords.verify(p.password,u.password): raise HTTPException(401,'Invalid credentials')
    return issue(u,s,response)
@app.post('/api/v1/auth/refresh')
def refresh(request:Request,response:Response,s:Session=Depends(db)):
    token=request.cookies.get('refresh',''); r=s.scalar(select(Refresh).where(Refresh.digest==digest(token)).with_for_update())
    if not r or r.expires<now(): raise HTTPException(401,'Session expired')
    u=s.get(User,r.user_id); s.delete(r); s.flush(); return issue(u,s,response)
@app.post('/api/v1/auth/logout')
def logout(request:Request,response:Response,s:Session=Depends(db)):
    r=s.get(Refresh,digest(request.cookies.get('refresh','')))
    if r: s.delete(r); s.commit()
    response.delete_cookie('refresh',path='/api/v1/auth'); return {'ok':True}
def txdict(t): return {'id':t.id,'kind':t.kind,'merchant':t.merchant,'category':t.category,'amount':t.amount,'created':t.created.isoformat(),'reference':t.reference,'status':'sandbox_success'}
@app.get('/api/v1/me')
def me(u:User=Depends(current)): return {'name':u.name,'email':u.email,'role':u.role,'limit':u.limit,'outstanding':u.outstanding,'available':u.limit-u.outstanding,'budget':u.budget,'mode':'sandbox'}
@app.get('/api/v1/merchants')
def merchants(u:User=Depends(current),s:Session=Depends(db)): return [{'id':m.id,'name':m.name,'category':m.category,'approved':m.approved} for m in s.scalars(select(Merchant).where(Merchant.approved==True))]
class MerchantInput(BaseModel): name:str=Field(min_length=2,max_length=100); category:str=Field(pattern='^(Groceries|Food|Health|Utilities|Household|Personal)$')
@app.post('/api/v1/merchants/register')
def merchant_register(p:MerchantInput,u:User=Depends(current),s:Session=Depends(db)):
    if s.scalar(select(Merchant).where(Merchant.name==p.name)): raise HTTPException(409,'Name already exists')
    m=Merchant(name=p.name,category=p.category,owner=u.id); s.add(m); s.commit(); return {'id':m.id,'status':'pending'}
class Money(BaseModel): amount:int=Field(gt=0,le=5000000,strict=True); key:str=Field(min_length=8,max_length=100)
class Purchase(Money): merchant_id:str
class Refund(Money): transaction_id:str
def lock(s,u):
    if URL.startswith('sqlite'): raise HTTPException(503,'Use PostgreSQL for financial operations (row locking required)')
    return s.scalar(select(User).where(User.id==u.id).with_for_update().execution_options(populate_existing=True))
def record(s,u,p,kind,merchant,category,reference=None):
    old=s.scalar(select(Tx).where(Tx.user_id==u.id,Tx.key==p.key))
    if old:
        if (old.kind,old.amount,old.merchant,old.reference)!=(kind,p.amount,merchant,reference): raise HTTPException(409,'Idempotency key reused with different payload')
        return txdict(old)
    delta=p.amount if kind=='purchase' else -p.amount
    if not 0<=u.outstanding+delta<=u.limit: raise HTTPException(400,'Insufficient available credit or excessive repayment/refund')
    u.outstanding+=delta; t=Tx(user_id=u.id,key=p.key,kind=kind,merchant=merchant,category=category,amount=p.amount,reference=reference); s.add(t); s.flush()
    s.add_all([Journal(tx_id=t.id,account='customer_receivable',signed_amount=delta),Journal(tx_id=t.id,account='sandbox_clearing',signed_amount=-delta)]); s.commit(); return txdict(t)
@app.post('/api/v1/payments')
def purchase(p:Purchase,u:User=Depends(current),s:Session=Depends(db)):
    u=lock(s,u); m=s.get(Merchant,p.merchant_id)
    if not m or not m.approved: raise HTTPException(400,'Merchant not eligible')
    return record(s,u,p,'purchase',m.name,m.category,m.id)
@app.post('/api/v1/repayments')
def repay(p:Money,u:User=Depends(current),s:Session=Depends(db)): return record(s,lock(s,u),p,'repayment','Screditpay','Repayment')
@app.post('/api/v1/refunds')
def refund(p:Refund,u:User=Depends(current),s:Session=Depends(db)):
    u=lock(s,u); t=s.get(Tx,p.transaction_id)
    if not t or t.user_id!=u.id or t.kind!='purchase': raise HTTPException(404,'Purchase not found')
    old=s.scalar(select(Tx).where(Tx.user_id==u.id,Tx.key==p.key))
    if old: return record(s,u,p,'refund',t.merchant,t.category,t.id)
    refunded=sum(x.amount for x in s.scalars(select(Tx).where(Tx.kind=='refund',Tx.reference==t.id)))
    if refunded+p.amount>t.amount: raise HTTPException(400,'Refund exceeds purchase')
    return record(s,u,p,'refund',t.merchant,t.category,t.id)
def history_rows(s,u): return list(s.scalars(select(Tx).where(Tx.user_id==u.id).order_by(Tx.created.desc())))
@app.get('/api/v1/history')
def history(u:User=Depends(current),s:Session=Depends(db)): return [txdict(t) for t in history_rows(s,u)]
@app.get('/api/v1/billing')
def billing(u:User=Depends(current),s:Session=Depends(db)):
    n=now(); nextmonth=(n.replace(day=28)+timedelta(days=4)).replace(day=1); rows=[t for t in history_rows(s,u) if t.created.year==n.year and t.created.month==n.month]
    return {'month':n.strftime('%Y-%m'),'due_date':nextmonth.replace(day=7).date().isoformat(),'outstanding':u.outstanding,'purchases':sum(t.amount for t in rows if t.kind=='purchase'),'repayments':sum(t.amount for t in rows if t.kind=='repayment'),'refunds':sum(t.amount for t in rows if t.kind=='refund')}
@app.get('/api/v1/export/{format}')
def export(format:str,u:User=Depends(current),s:Session=Depends(db)):
    rows=[['Reference','Type','Merchant','Category','Amount INR','Date']]+[[t.id,t.kind,t.merchant,t.category,f'{t.amount/100:.2f}',t.created.isoformat()] for t in history_rows(s,u)]
    if format=='csv':
        b=io.StringIO(); csv.writer(b).writerows([[(' '+str(v)) if str(v).startswith(('=','+','-','@')) else v for v in r] for r in rows]); data=b.getvalue().encode(); mime='text/csv'
    elif format=='xlsx':
        b=io.BytesIO(); w=Workbook(); ws=w.active
        for r in rows: ws.append([(' '+str(v)) if str(v).startswith(('=','+','-','@')) else v for v in r])
        w.save(b); data=b.getvalue(); mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif format=='pdf':
        b=io.BytesIO(); c=canvas.Canvas(b); y=790
        for line in ['SCREDITPAY - SANDBOX STATEMENT (NOT A TAX INVOICE)',f'Account: {u.email}',f'Outstanding INR {u.outstanding/100:.2f}']+[' | '.join(r[1:5])+' | '+r[5][:10] for r in rows[1:]]:
            if y<50: c.showPage(); y=790
            c.drawString(35,y,line[:105]); y-=20
        c.save(); data=b.getvalue(); mime='application/pdf'
    else: raise HTTPException(400,'Unsupported format')
    return Response(data,media_type=mime,headers={'Content-Disposition':f'attachment; filename="screditpay.{format}"'})
class ExpenseInput(BaseModel): description:str=Field(min_length=1,max_length=200); amount:int=Field(gt=0,le=100000000,strict=True)
class ImportInput(BaseModel): rows:list[ExpenseInput]=Field(max_length=1000)
@app.post('/api/v1/expenses/import')
def import_expenses(p:ImportInput,u:User=Depends(current),s:Session=Depends(db)):
    added=0
    for r in p.rows:
        f=digest(f'{r.description.strip()}:{r.amount}')
        if not s.scalar(select(Expense).where(Expense.user_id==u.id,Expense.fingerprint==f)):
            s.add(Expense(user_id=u.id,description=r.description,amount=r.amount,fingerprint=f)); s.flush(); added+=1
    s.commit(); return {'added':added,'skipped':len(p.rows)-added}
@app.get('/api/v1/expenses')
def expenses(u:User=Depends(current),s:Session=Depends(db)): return [{'id':e.id,'description':e.description,'amount':e.amount} for e in s.scalars(select(Expense).where(Expense.user_id==u.id))]
class Budget(BaseModel): amount:int=Field(ge=0,le=5000000,strict=True)
@app.post('/api/v1/budget')
def budget(p:Budget,u:User=Depends(current),s:Session=Depends(db)): u.budget=p.amount; s.commit(); return {'budget':u.budget}
class Support(BaseModel): message:str=Field(min_length=5,max_length=2000)
@app.post('/api/v1/support')
def support(p:Support,u:User=Depends(current),s:Session=Depends(db)):
    t=Ticket(user_id=u.id,message=p.message); s.add(t); s.commit(); return {'id':t.id,'status':t.status}
@app.get('/api/v1/admin')
def admin(u:User=Depends(current),s:Session=Depends(db)):
    if u.role!='admin': raise HTTPException(403,'Admin only')
    users=list(s.scalars(select(User))); return {'customers':len(users),'outstanding':sum(x.outstanding for x in users),'merchants':[{'id':m.id,'name':m.name,'approved':m.approved} for m in s.scalars(select(Merchant))]}
@app.post('/api/v1/admin/merchants/{mid}/approve')
def approve(mid:str,u:User=Depends(current),s:Session=Depends(db)):
    if u.role!='admin': raise HTTPException(403,'Admin only')
    m=s.get(Merchant,mid)
    if not m: raise HTTPException(404,'Not found')
    m.approved=True; s.commit(); return {'approved':True}

# Optional Google OIDC. No provider credentials are included in this repository.
from urllib.parse import urlencode
import base64
import httpx
from fastapi.responses import RedirectResponse
GOOGLE_ID=os.getenv('GOOGLE_CLIENT_ID','')
GOOGLE_SECRET=os.getenv('GOOGLE_CLIENT_SECRET','')
GOOGLE_CALLBACK=os.getenv('GOOGLE_CALLBACK','http://localhost:8000/api/v1/auth/google/callback')
FRONTEND=os.getenv('FRONTEND_URL','http://localhost:5173')
@app.get('/api/v1/auth/providers')
def providers(): return {'google':bool(GOOGLE_ID and GOOGLE_SECRET)}
@app.get('/api/v1/auth/google')
def google_start():
    if not GOOGLE_ID or not GOOGLE_SECRET: raise HTTPException(503,'Google OAuth is not configured')
    verifier=secrets.token_urlsafe(48); state=secrets.token_urlsafe(32); nonce=secrets.token_urlsafe(32)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    cookie=jwt.encode({'state':state,'verifier':verifier,'nonce':nonce,'exp':now()+timedelta(minutes=5),'typ':'oauth'},SECRET,algorithm='HS256')
    r=RedirectResponse('https://accounts.google.com/o/oauth2/v2/auth?'+urlencode({'client_id':GOOGLE_ID,'redirect_uri':GOOGLE_CALLBACK,'response_type':'code','scope':'openid email profile','state':state,'nonce':nonce,'code_challenge':challenge,'code_challenge_method':'S256'}))
    r.set_cookie('oauth_state',cookie,httponly=True,samesite='lax',secure=os.getenv('SECURE_COOKIE')=='1',max_age=300,path='/api/v1/auth/google'); return r
@app.get('/api/v1/auth/google/callback')
def google_callback(request:Request,code:str,state:str,s:Session=Depends(db)):
    if not GOOGLE_ID or not GOOGLE_SECRET: raise HTTPException(503,'Google OAuth not configured')
    try:
        p=jwt.decode(request.cookies.get('oauth_state',''),SECRET,algorithms=['HS256']); assert p['typ']=='oauth' and secrets.compare_digest(p['state'],state)
        with httpx.Client(timeout=15) as client:
            r=client.post('https://oauth2.googleapis.com/token',data={'code':code,'client_id':GOOGLE_ID,'client_secret':GOOGLE_SECRET,'redirect_uri':GOOGLE_CALLBACK,'grant_type':'authorization_code','code_verifier':p['verifier']}); r.raise_for_status(); tokens=r.json()
            jwks=client.get('https://www.googleapis.com/oauth2/v3/certs'); jwks.raise_for_status()
            kid=jwt.get_unverified_header(tokens['id_token'])['kid']; key=next(k for k in jwks.json()['keys'] if k['kid']==kid)
            info=jwt.decode(tokens['id_token'],jwt.PyJWK.from_dict(key).key,algorithms=['RS256'],audience=GOOGLE_ID,issuer=['https://accounts.google.com','accounts.google.com']); assert info['nonce']==p['nonce'] and info['email_verified'] is True
    except Exception: raise HTTPException(401,'OAuth verification failed')
    # Do not implicitly attach an external identity to a password account.
    identity='google:'+info['sub']; email=identity+'@oauth.invalid'
    u=s.scalar(select(User).where(User.email==email))
    if not u: u=User(email=email,name=info.get('name','Google user')[:100],password=passwords.hash(secrets.token_urlsafe(48))); s.add(u); s.commit()
    response=RedirectResponse(FRONTEND,status_code=303); issue(u,s,response); response.delete_cookie('oauth_state',path='/api/v1/auth/google'); return response
