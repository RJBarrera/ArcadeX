import os
import tempfile
from pathlib import Path
from contextlib import contextmanager
from uuid import uuid4

# Isolated local test DB; no access to production credentials.
_test_dir = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = f'sqlite:///{Path(_test_dir.name) / "test.db"}'
os.environ['JWT_SECRET'] = 'test-secret-not-for-production-' + str(uuid4())
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.main import app
from app.db import SessionLocal, engine
from app.models import Organization, User
from app.security import hash_password
import pytest

@pytest.fixture(scope='module')
def seeded():
    command.upgrade(Config('alembic.ini'), 'head')
    ids=[]
    with SessionLocal() as db:
        for n in (1,2):
            org=Organization(name=f'Empresa {n}')
            db.add(org);db.flush()
            db.add(User(organization_id=org.id, name=f'Admin {n}', email=f'owner{n}@example.com', password_hash=hash_password('valid-password-123'), role='owner'))
            ids.append(str(org.id))
        db.commit()
    yield ids
    engine.dispose()

client=TestClient(app)

def login(n=1):
    response=client.post('/auth/login',json={'email':f'owner{n}@example.com','password':'valid-password-123'})
    assert response.status_code==200,response.text
    return {'Authorization':'Bearer '+response.json()['access_token']}

def test_health():
    assert client.get('/health').json()['status']=='ok'

def test_reject_bad_login(seeded):
    assert client.post('/auth/login',json={'email':'owner1@example.com','password':'wrong'}).status_code==401
    assert client.post('/auth/login',json={'email':'unknown@example.com','password':'wrong'}).status_code==401

def test_protected_routes(seeded):
    assert client.get('/auth/me').status_code==401
    assert client.get('/dashboard',headers={'Authorization':'Bearer invalid'}).status_code==401

def test_identity_isolation(seeded):
    for n in (1,2):
        headers=login(n)
        me=client.get('/auth/me',headers=headers).json()
        assert me['organization']['id']==seeded[n-1]
        data=client.get('/dashboard',headers=headers).json()
        assert data['organization_id']==seeded[n-1]
        assert data['metrics'] is None
        assert 'password_hash' not in me

def test_suspended_company_invalidates_existing_token(seeded):
    from uuid import UUID
    headers=login(2)
    with SessionLocal() as db:
        org=db.get(Organization,UUID(seeded[1]));org.active=False;db.commit()
    assert client.get('/auth/me',headers=headers).status_code==401
    assert client.post('/auth/login',json={'email':'owner2@example.com','password':'valid-password-123'}).status_code==401
