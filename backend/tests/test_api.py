import os, tempfile
os.environ['DATABASE_URL']='sqlite:///'+tempfile.mktemp(suffix='.db')
from fastapi.testclient import TestClient
from app.main import app

def test_account_lifecycle():
    with TestClient(app) as c:
        r=c.post('/api/v1/auth/register',json={'email':'test@example.test','password':'longpassword123','name':'Test'}); assert r.status_code==200,r.text
        h={'Authorization':'Bearer '+r.json()['access_token']}
        m=c.get('/api/v1/me',headers=h); assert m.json()['available']==5000000
        assert c.get('/api/v1/admin',headers=h).status_code==403
        assert c.post('/api/v1/expenses/import',headers=h,json={'rows':[{'description':'Milk','amount':10000}]}).json()['added']==1
        assert c.get('/api/v1/me',headers=h).json()['available']==5000000
        assert c.get('/api/v1/export/pdf',headers=h).content.startswith(b'%PDF')
        assert c.get('/api/v1/export/xlsx',headers=h).content.startswith(b'PK')
        assert c.post('/api/v1/auth/refresh').status_code==200
        assert c.post('/api/v1/auth/logout').status_code==200
        assert c.post('/api/v1/auth/refresh').status_code==401

def test_unauthenticated():
    assert TestClient(app).get('/api/v1/me').status_code==401
