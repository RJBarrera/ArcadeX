import os
import tempfile
from pathlib import Path
from contextlib import contextmanager
from uuid import UUID, uuid4

# Isolated local test DB; no access to production credentials.
_test_dir = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = f'sqlite:///{Path(_test_dir.name) / "test.db"}'
os.environ['JWT_SECRET'] = 'test-secret-not-for-production-' + str(uuid4())
os.environ['ORS_API_KEY'] = ''
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event
from app.main import app
from app.db import SessionLocal, engine
from app.models import Organization, User
from app.security import hash_password
import pytest

@event.listens_for(engine, 'connect')
def enable_sqlite_foreign_keys(connection, _):
    connection.execute('PRAGMA foreign_keys=ON')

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


@pytest.fixture
def financial_setup(seeded):
    with SessionLocal() as db:
        org = Organization(name='Empresa financiera')
        db.add(org)
        db.flush()
        email = f'{uuid4()}@example.com'
        db.add(User(organization_id=org.id, name='Operador', email=email, password_hash=hash_password('valid-password-123')))
        db.commit()
    token = client.post('/auth/login', json={'email': email, 'password': 'valid-password-123'}).json()['access_token']
    headers = {'Authorization': f'Bearer {token}'}
    kind = client.post('/catalogs/machine-types', headers=headers, json={'code': 'F', 'name': 'Arcade'}).json()
    location = client.post('/catalogs/locations', headers=headers, json={'code': 'L', 'name': 'Local financiero', 'commission_percent': '10'}).json()
    machine = client.post('/catalogs/machines', headers=headers, json={'code': '0001', 'machine_type_id': kind['id']}).json()
    assert client.post(f"/catalogs/machines/{machine['id']}/assignment", headers=headers, json={'location_id': location['id']}).status_code == 201
    return headers, location, machine


def _financial_collection(headers, location, machine, amount, key=None):
    payload = {'idempotency_key': str(key or uuid4()), 'machine_id': machine['id'],
               'location_id': location['id'], 'amount': amount}
    response = client.post('/finance/collections', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return payload, response.json()


def test_financial_cuts_idempotency_refunds_and_reversal(financial_setup):
    headers, location, machine = financial_setup
    payload, item = _financial_collection(headers, location, machine, '0.05')
    assert item['commission_amount'] == '0.01'
    assert item['company_amount'] == '0.04'
    assert client.post('/finance/collections', headers=headers, json=payload).json()['id'] == item['id']
    assert client.post('/finance/collections', headers=headers, json={**payload, 'amount': '1.00'}).status_code == 409
    _, zero = _financial_collection(headers, location, machine, '0.00')
    assert zero['amount'] == '0.00' and zero['commission_amount'] == '0.00' and zero['commission_status'] == 'zero'
    _, fractional = _financial_collection(headers, location, machine, '0.30')
    assert fractional['commission_amount'] == '0.03' and fractional['company_amount'] == '0.27'
    pay = {'idempotency_key': str(uuid4()), 'method': 'efectivo', 'cash_source': 'collected',
           'allocations': [{'commission_id': item['commission_id'], 'amount': '0.01'}]}
    response = client.post('/finance/payments', headers=headers, json=pay)
    assert response.status_code == 201, response.text
    payment = response.json()
    assert client.get('/finance/commissions', headers=headers, params={'status': 'paid'}).json()['total'] == 1
    assert client.get('/finance/commissions', headers=headers, params={'status': 'zero'}).json()['total'] == 1
    assert client.post('/finance/payments', headers=headers, json=pay).json()['id'] == payment['id']
    assert client.post('/finance/payments', headers=headers, json={**pay, 'idempotency_key': str(uuid4())}).status_code == 422
    reversal = {'idempotency_key': str(uuid4()), 'reason': 'Corrección'}
    assert client.post(f"/finance/collections/{item['id']}/reverse", headers=headers, json=reversal).status_code == 409
    refund = {'idempotency_key': str(uuid4()), 'allocation_id': payment['allocations'][0]['id'],
              'amount': '0.01', 'method': 'efectivo', 'cash_destination': 'collected', 'reason': 'Devolución'}
    assert client.post('/finance/refunds', headers=headers, json=refund).status_code == 201
    assert client.post('/finance/refunds', headers=headers, json={**refund, 'idempotency_key': str(uuid4())}).status_code == 422
    assert client.post(f"/finance/collections/{item['id']}/reverse", headers=headers, json=reversal).status_code == 201
    assert client.get('/finance/commissions', headers=headers, params={'status': 'cancelled'}).json()['total'] == 1
    listed = client.get('/finance/collections', headers=headers).json()['items']
    assert next(row for row in listed if row['id'] == item['id'])['commission_status'] == 'cancelled'
    assert client.get('/finance/collections', headers=login(2)).json()['total'] == 0


def test_financial_batch_rolls_back_and_checks_tenant(financial_setup):
    headers, location, machine = financial_setup
    first = {'idempotency_key': str(uuid4()), 'machine_id': machine['id'], 'location_id': location['id'], 'amount': '8'}
    second = {**first, 'idempotency_key': str(uuid4()), 'machine_id': str(uuid4())}
    result = client.post('/finance/collections/batch', headers=headers, json={'items': [first, second]})
    assert result.status_code == 404
    assert client.get('/finance/collections', headers=headers).json()['total'] == 0
    assert client.post('/finance/collections', headers=login(2), json=first).status_code == 404


def test_financial_closure_balances_and_immutability(financial_setup, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from app.finance_models import DailyClosure, DailyClosureItem

    headers, location, machine = financial_setup
    today = datetime.now(timezone.utc).astimezone(ZoneInfo('America/Mazatlan')).date().isoformat()
    _, item = _financial_collection(headers, location, machine, '100.00')
    stale = client.get('/finance/closures/preview', headers=headers, params={'business_date': today}).json()
    category = client.post('/finance/expense-categories', headers=headers, json={'name': 'Combustible'}).json()
    for amount, source in [('3.00', 'collected'), ('2.00', 'other')]:
        response = client.post('/finance/expenses', headers=headers, json={
            'idempotency_key': str(uuid4()), 'category_id': category['id'], 'concept': 'Gasto',
            'amount': amount, 'method': 'efectivo', 'cash_source': source, 'business_date': today,
        })
        assert response.status_code == 201, response.text
    payment = client.post('/finance/payments', headers=headers, json={
        'idempotency_key': str(uuid4()), 'method': 'efectivo', 'cash_source': 'collected',
        'allocations': [{'commission_id': item['commission_id'], 'amount': '4.00'}],
    })
    assert payment.status_code == 201, payment.text
    payment_other = client.post('/finance/payments', headers=headers, json={
        'idempotency_key': str(uuid4()), 'method': 'transferencia', 'cash_source': 'other',
        'allocations': [{'commission_id': item['commission_id'], 'amount': '2.00'}],
    })
    assert payment_other.status_code == 201, payment_other.text
    assert client.get('/finance/commissions', headers=headers, params={'status': 'partial'}).json()['total'] == 1
    close = {'idempotency_key': str(uuid4()), 'business_date': today, 'counted_cash': '92.00', 'preview_hash': stale['preview_hash']}
    assert client.post('/finance/closures', headers=headers, json=close).status_code == 409
    preview = client.get('/finance/closures/preview', headers=headers, params={'business_date': today}).json()
    snapshot = preview['snapshot']
    assert snapshot['expected_cash'] == '93.00'
    assert snapshot['operational_result'] == '85.00'
    assert snapshot['commissions_pending'] == '4.00'
    dashboard = client.get('/finance/dashboard', headers=headers)
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()['collected_today'] == '100.00'
    assert dashboard.json()['commissions_pending'] == '4.00'
    assert dashboard.json()['operational_result_today'] == '85.00'
    close['preview_hash'] = preview['preview_hash']
    response = client.post('/finance/closures', headers=headers, json=close)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result['snapshot']['cash_difference'] == '-1.00'
    assert client.post('/finance/closures', headers=headers, json=close).json()['id'] == result['id']
    assert client.post('/finance/closures', headers=headers, json={**close, 'idempotency_key': str(uuid4())}).status_code == 409
    denied = {'idempotency_key': str(uuid4()), 'machine_id': machine['id'], 'location_id': location['id'], 'amount': '1'}
    assert client.post('/finance/collections', headers=headers, json=denied).status_code == 409
    assert client.get('/finance/closures', headers=login(2)).json()['total'] == 0
    assert client.get('/finance/closures', headers=headers).json()['items'][0]['snapshot'] == result['snapshot']
    assert client.get('/finance/payments', headers=headers, params={'machine_id': machine['id']}).json()['total'] == 2
    assert client.get('/finance/closures', headers=headers, params={'location_id': location['id']}).json()['total'] == 1
    with SessionLocal() as db:
        db.connection().exec_driver_sql('PRAGMA foreign_keys=ON')
        original = db.scalar(select(DailyClosure).where(DailyClosure.id == UUID(result['id'])))
        values = {column.name: getattr(original, column.name) for column in DailyClosure.__table__.columns}
        values.update(id=uuid4(), idempotency_key=uuid4(), business_date=original.business_date - timedelta(days=365))
        another = DailyClosure(**values)
        db.add(another)
        db.flush()
        db.add(DailyClosureItem(organization_id=original.organization_id, closure_id=another.id,
                                collection_id=UUID(item['id'])))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    import app.finance as finance
    real_datetime = datetime
    future = real_datetime.now(timezone.utc) + timedelta(days=1)

    class Tomorrow(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return future.astimezone(tz) if tz else future.replace(tzinfo=None)

    monkeypatch.setattr(finance, 'datetime', Tomorrow)
    refund = client.post('/finance/refunds', headers=headers, json={
        'idempotency_key': str(uuid4()), 'allocation_id': payment.json()['allocations'][0]['id'],
        'amount': '4.00', 'method': 'efectivo', 'cash_destination': 'collected', 'reason': 'Devolución',
    })
    assert refund.status_code == 201, refund.text
    refund_other = client.post('/finance/refunds', headers=headers, json={
        'idempotency_key': str(uuid4()), 'allocation_id': payment_other.json()['allocations'][0]['id'],
        'amount': '2.00', 'method': 'transferencia', 'cash_destination': 'other', 'reason': 'Devolución',
    })
    assert refund_other.status_code == 201, refund_other.text
    correction = client.post(f"/finance/collections/{item['id']}/reverse", headers=headers, json={
        'idempotency_key': str(uuid4()), 'reason': 'Corrección posterior',
    })
    assert correction.status_code == 201, correction.text
    next_day = future.astimezone(ZoneInfo('America/Mazatlan')).date().isoformat()
    adjusted = client.get('/finance/closures/preview', headers=headers, params={'business_date': next_day}).json()['snapshot']
    assert adjusted['expected_cash'] == '-96.00'
    assert adjusted['commissions_generated'] == '-10.00'
    assert client.get('/finance/closures', headers=headers).json()['items'][0]['snapshot'] == result['snapshot']


def test_financial_visit_and_assignment_history(financial_setup):
    headers, location, machine = financial_setup
    update = client.put(f"/catalogs/locations/{location['id']}", headers=headers, json={
        'code': 'L', 'name': 'Local financiero', 'commission_percent': '10', 'latitude': 23.2, 'longitude': -106.4,
    })
    assert update.status_code == 200, update.text
    route = client.post('/routes', headers=headers, json={'code': 'R', 'name': 'Ruta', 'location_ids': [location['id']]})
    assert route.status_code == 201, route.text
    run = client.post(f"/routes/{route.json()['id']}/start", headers=headers).json()
    visit = run['visits'][0]
    machines_url = f"/finance/visits/{visit['id']}/machines"
    assert client.get(machines_url, headers=headers).json()['items'][0]['state'] == 'pending'
    review_url = f"/finance/visits/{visit['id']}/reviews"
    review = client.post(review_url, headers=headers, json={'machine_id': machine['id']})
    assert review.status_code == 201
    assert client.post(review_url, headers=headers, json={'machine_id': machine['id']}).json()['id'] == review.json()['id']
    assert client.get(machines_url, headers=headers).json()['items'][0]['state'] == 'reviewed'
    visit_url = f"/routes/runs/{run['id']}/visits/{visit['id']}"
    assert client.post(visit_url, headers=headers, json={'action': 'skipped', 'skip_reason': 'Cerrado'}).status_code == 200
    body = {'idempotency_key': str(uuid4()), 'machine_id': machine['id'], 'location_id': location['id'],
            'visit_id': visit['id'], 'amount': '0.00'}
    assert client.post('/finance/collections', headers=headers, json=body).status_code == 422
    assert client.post(visit_url, headers=headers, json={'action': 'recovered'}).status_code == 200
    cut = client.post('/finance/collections', headers=headers, json=body)
    assert cut.status_code == 201, cut.text
    assert client.get(machines_url, headers=headers).json()['items'][0]['state'] == 'collected'
    destination = client.post('/catalogs/locations', headers=headers, json={
        'code': 'N', 'name': 'Nueva ubicación', 'commission_percent': '50',
    }).json()
    assert client.post(f"/catalogs/machines/{machine['id']}/transfer", headers=headers, json={'location_id': destination['id']}).status_code == 200
    historical = client.get('/finance/collections', headers=headers).json()['items'][0]
    assert historical['location_name'] == 'Local financiero' and historical['commission_percent'] == '10.00'
    assert client.post('/finance/collections', headers=headers, json={**body, 'idempotency_key': str(uuid4())}).status_code == 422
    assert client.get(machines_url, headers=login(2)).status_code == 404


def test_financial_database_rejects_mismatched_assignment(financial_setup):
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from app.finance_models import Collection

    headers, location, machine = financial_setup
    _, cut = _financial_collection(headers, location, machine, '1.00')
    destination = client.post('/catalogs/locations', headers=headers, json={
        'code': 'NEW', 'name': 'Otro establecimiento', 'commission_percent': '10',
    }).json()
    with SessionLocal() as db:
        db.connection().exec_driver_sql('PRAGMA foreign_keys=ON')
        original = db.scalar(select(Collection).where(Collection.id == UUID(cut['id'])))
        values = {column.name: getattr(original, column.name) for column in Collection.__table__.columns}
        values.update(id=uuid4(), idempotency_key=uuid4(), location_id=UUID(destination['id']))
        db.add(Collection(**values))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_financial_business_date_uses_organization_timezone(financial_setup, monkeypatch):
    from datetime import datetime, timezone
    import app.finance as finance
    fixed = datetime(2026, 1, 1, 6, 30, tzinfo=timezone.utc)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)

    monkeypatch.setattr(finance, 'datetime', FixedClock)
    headers, location, machine = financial_setup
    _, item = _financial_collection(headers, location, machine, '1.00')
    assert item['business_date'] == '2025-12-31'
    assert item['timezone'] == 'America/Mazatlan'
    preview = client.get('/finance/closures/preview', headers=headers, params={'business_date':'2025-12-31'}).json()
    closed = client.post('/finance/closures', headers=headers, json={
        'idempotency_key':str(uuid4()), 'business_date':'2025-12-31',
        'counted_cash':'1.00', 'preview_hash':preview['preview_hash'],
    })
    assert closed.status_code == 201, closed.text
    assert client.put('/organization/timezone', headers=headers, json={'timezone':'America/Cancun'}).status_code == 200
    assert client.get('/finance/dashboard', headers=headers).json()['business_date'] == '2026-01-01'
    assert client.get('/finance/closures', headers=headers).json()['items'][0]['timezone'] == 'America/Mazatlan'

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
    assert client.get('/catalogs/machines').status_code==401

def test_identity_isolation(seeded):
    for n in (1,2):
        headers=login(n)
        me=client.get('/auth/me',headers=headers).json()
        assert me['organization']['id']==seeded[n-1]
        data=client.get('/dashboard',headers=headers).json()
        assert data['organization_id']==seeded[n-1]
        assert data['metrics']['active_machines']==0
        assert data['metrics']['active_locations']==0
        assert 'password_hash' not in me


def test_organization_timezone_is_validated_and_isolated(seeded):
    headers1, headers2 = login(1), login(2)
    assert client.put('/organization/timezone', json={'timezone': 'America/Tijuana'}).status_code == 401
    assert client.get('/auth/me', headers=headers1).json()['organization']['timezone'] == 'America/Mazatlan'
    assert client.put('/organization/timezone', headers=headers1, json={'timezone': 'Invalid/Place'}).status_code == 422
    assert client.put('/organization/timezone', headers=headers1, json={'timezone': '../etc/passwd'}).status_code == 422
    assert client.put('/organization/timezone', headers=headers1, json={'timezone': 'America/Tijuana', 'organization_id': seeded[1]}).status_code == 422
    response = client.put('/organization/timezone', headers=headers1, json={'timezone': 'America/Tijuana'})
    assert response.status_code == 200, response.text
    assert client.get('/auth/me', headers=headers1).json()['organization']['timezone'] == 'America/Tijuana'
    assert client.get('/auth/me', headers=headers2).json()['organization']['timezone'] == 'America/Mazatlan'
    assert client.put('/organization/timezone', headers=headers1, json={'timezone': 'America/Mazatlan'}).status_code == 200


def test_catalogs_are_tenant_scoped_and_keep_manual_codes(seeded):
    headers1=login(1)
    headers2=login(2)
    zone=client.post('/catalogs/zones',headers=headers1,json={'code':'001','name':'Centro'})
    assert zone.status_code==201,zone.text
    assert zone.json()['code']=='001'
    assert client.post('/catalogs/zones',headers=headers1,json={'code':'001','name':'Duplicada'}).status_code==409
    assert client.post('/catalogs/zones',headers=headers1,json={'code':'z-02','name':'Occidente'}).status_code==201
    assert client.post('/catalogs/zones',headers=headers1,json={'code':'Z-02','name':'Código repetido'}).status_code==409
    other_zone=client.post('/catalogs/zones',headers=headers2,json={'code':'001','name':'Otra empresa'})
    assert other_zone.status_code==201,other_zone.text
    other_type=client.post('/catalogs/machine-types',headers=headers2,json={'code':'TYPE-01','name':'Tipo externo'})
    assert other_type.status_code==201,other_type.text
    assert client.post('/catalogs/locations',headers=headers1,json={
        'code':'LOC-01','name':'Local','zone_id':other_zone.json()['id'],'commission_percent':0
    }).status_code==422
    assert client.post('/catalogs/machines',headers=headers1,json={
        'code':'M-01','machine_type_id':other_type.json()['id']
    }).status_code==422
    assert client.get('/catalogs/zones',headers=headers1,params={'search':'CENTRO'}).json()['total']==1
    assert client.get(f"/catalogs/zones/{zone.json()['id']}",headers=headers2).status_code==404
    assert client.patch(f"/catalogs/zones/{zone.json()['id']}",headers=headers2,json={'active':False}).status_code==404
    updated=client.put(f"/catalogs/zones/{zone.json()['id']}",headers=headers1,json={
        'code':'001','name':'Centro actualizado','description':'Zona principal'
    })
    assert updated.status_code==200,updated.text
    assert updated.json()['name']=='Centro actualizado'


def test_location_validation_and_dependency_reactivation(seeded):
    headers=login(1)
    zone=client.post('/catalogs/zones',headers=headers,json={'code':'Z-01','name':'Norte'}).json()
    invalid_pair=client.post('/catalogs/locations',headers=headers,json={
        'code':'LOC-01','name':'Local','zone_id':zone['id'],'latitude':19.4,
        'commission_percent':5
    })
    assert invalid_pair.status_code==422
    invalid_commission=client.post('/catalogs/locations',headers=headers,json={
        'code':'LOC-02','name':'Local','commission_percent':100.01
    })
    assert invalid_commission.status_code==422
    location=client.post('/catalogs/locations',headers=headers,json={
        'code':'0007','name':'Local Centro','zone_id':zone['id'],'latitude':19.432608,
        'longitude':-99.133209,'commission_percent':100
    })
    assert location.status_code==201,location.text
    assert location.json()['code']=='0007'
    assert location.json()['commission_percent']==100
    assert client.get('/catalogs/locations',headers=headers,params={'zone_id':zone['id']}).json()['total']==1
    edited=client.put(f"/catalogs/locations/{location.json()['id']}",headers=headers,json={
        'code':'0007','name':'Local Centro','zone_id':zone['id'],'latitude':19.432608,
        'longitude':-99.133209,'commission_percent':99.5
    })
    assert edited.status_code==200,edited.text
    assert edited.json()['commission_percent']==99.5
    assert client.patch(f"/catalogs/zones/{zone['id']}",headers=headers,json={'active':False}).status_code==409
    assert client.patch(f"/catalogs/locations/{location.json()['id']}",headers=headers,json={'active':False}).status_code==200
    assert client.patch(f"/catalogs/zones/{zone['id']}",headers=headers,json={'active':False}).status_code==200
    assert client.patch(f"/catalogs/locations/{location.json()['id']}",headers=headers,json={'active':True}).status_code==422
    assert client.patch(f"/catalogs/zones/{zone['id']}",headers=headers,json={'active':True}).status_code==200
    assert client.patch(f"/catalogs/locations/{location.json()['id']}",headers=headers,json={'active':True}).status_code==200


def test_machine_assignment_transfer_withdrawal_and_real_metrics(seeded):
    headers=login(1)
    machine_type=client.post('/catalogs/machine-types',headers=headers,json={
        'code':'TYPE-01','name':'Redemption'
    }).json()
    location1=client.post('/catalogs/locations',headers=headers,json={
        'code':'LOC-01','name':'Centro','commission_percent':10
    }).json()
    location2=client.post('/catalogs/locations',headers=headers,json={
        'code':'LOC-02','name':'Norte','commission_percent':0
    }).json()
    machine=client.post('/catalogs/machines',headers=headers,json={
        'code':'0001','machine_type_id':machine_type['id']
    })
    assert machine.status_code==201,machine.text
    machine=machine.json()
    assert machine['operational_status']=='operational'
    assert machine['current_assignment'] is None
    assert client.get('/catalogs/machines',headers=headers,params={
        'search':'0001','operational_status':'operational','machine_type_id':machine_type['id']
    }).json()['total']==1
    assert client.put(f"/catalogs/machines/{machine['id']}",headers=headers,json={
        'code':'0001','machine_type_id':machine_type['id'],'operational_status':'maintenance'
    }).json()['operational_status']=='maintenance'
    assert client.get('/catalogs/machines',headers=headers,params={
        'operational_status':'maintenance'
    }).json()['total']==1
    assert client.put(f"/catalogs/machines/{machine['id']}",headers=headers,json={
        'code':'0001','machine_type_id':machine_type['id'],'operational_status':'unknown'
    }).status_code==422
    machine=client.put(f"/catalogs/machines/{machine['id']}",headers=headers,json={
        'code':'0001','machine_type_id':machine_type['id'],'operational_status':'operational'
    }).json()
    assert client.patch(f"/catalogs/machine-types/{machine_type['id']}",headers=headers,json={'active':False}).status_code==409

    assigned=client.post(f"/catalogs/machines/{machine['id']}/assignment",headers=headers,json={
        'location_id':location1['id']
    })
    assert assigned.status_code==201,assigned.text
    assert client.patch(f"/catalogs/locations/{location1['id']}",headers=headers,json={'active':False}).status_code==409
    assert client.post(f"/catalogs/machines/{machine['id']}/assignment",headers=headers,json={
        'location_id':location2['id']
    }).status_code==409

    transferred=client.post(f"/catalogs/machines/{machine['id']}/transfer",headers=headers,json={
        'location_id':location2['id']
    })
    assert transferred.status_code==200,transferred.text
    history=client.get(f"/catalogs/machines/{machine['id']}/assignments",headers=headers).json()['items']
    assert len(history)==2
    assert next(item for item in history if item['end_reason']=='transfer')['location_id']==location1['id']
    assert client.post(f"/catalogs/machines/{machine['id']}/withdraw",headers=headers).status_code==200
    current=client.get(f"/catalogs/machines/{machine['id']}",headers=headers).json()
    assert current['current_assignment'] is None
    assert current['active'] is True
    assert client.patch(f"/catalogs/machines/{machine['id']}",headers=headers,json={'active':False}).status_code==200
    assert client.patch(f"/catalogs/machines/{machine['id']}",headers=headers,json={'active':True}).status_code==200

    dashboard=client.get('/dashboard',headers=headers).json()['metrics']
    assert dashboard['active_machines']==1
    assert dashboard['operational_machines']==1
    assert dashboard['unassigned_machines']==1
    assert dashboard['active_locations']==3


def test_maps_filters_counts_transfers_and_tenant_isolation(seeded):
    from app.models import Location
    with SessionLocal() as db:
        org=Organization(name='Empresa mapa')
        other=Organization(name='Empresa mapa externa')
        db.add_all([org,other]);db.flush()
        db.add_all([
            User(organization_id=org.id,name='Mapa',email='map@example.com',password_hash=hash_password('valid-password-123')),
            User(organization_id=other.id,name='Externo',email='other-map@example.com',password_hash=hash_password('valid-password-123')),
        ])
        db.add_all([Location(organization_id=org.id,code=f'BULK-{n:03}',name='Sin coordenadas',commission_percent=0) for n in range(101)])
        db.add(Location(organization_id=other.id,code='SECRET',name='Otro negocio',commission_percent=0))
        db.commit()
    def headers(email):
        response=client.post('/auth/login',json={'email':email,'password':'valid-password-123'})
        assert response.status_code==200
        return {'Authorization':'Bearer '+response.json()['access_token']}
    h=headers('map@example.com')
    assert client.get('/maps/locations').status_code==401
    assert client.get('/maps/locations',headers=headers('other-map@example.com')).json()['metrics']['active_locations']==1
    zone=client.post('/catalogs/zones',headers=h,json={'code':'Z','name':'Zona'}).json()
    kind=client.post('/catalogs/machine-types',headers=h,json={'code':'T','name':'Arcade'}).json()
    loc=client.post('/catalogs/locations',headers=h,json={
        'code':'MAP','name':'Local mapa','zone_id':zone['id'],'latitude':19.4,'longitude':-99.1,'commission_percent':5
    }).json()
    target=client.post('/catalogs/locations',headers=h,json={'code':'NEXT','name':'Destino','commission_percent':0}).json()
    m1=client.post('/catalogs/machines',headers=h,json={'code':'A-01','machine_type_id':kind['id']}).json()
    m2=client.post('/catalogs/machines',headers=h,json={
        'code':'A-02','machine_type_id':kind['id'],'operational_status':'maintenance'
    }).json()
    assert client.post(f"/catalogs/machines/{m1['id']}/assignment",headers=h,json={'location_id':loc['id']}).status_code==201
    assert client.post(f"/catalogs/machines/{m2['id']}/assignment",headers=h,json={'location_id':loc['id']}).status_code==201
    unassigned=client.post('/catalogs/machines',headers=h,json={'code':'FREE','machine_type_id':kind['id']})
    assert unassigned.status_code==201
    data=client.get('/maps/locations',headers=h).json()
    assert len(data['items'])==103
    assert data['metrics']['geolocated_locations']==1
    assert data['metrics']['pending_locations']==102
    assert data['metrics']['installed_machines']==2
    assert data['metrics']['unassigned_machines']==1
    assert all(item['code']!='SECRET' for item in data['items'])
    filtered=client.get('/maps/locations',headers=h,params={
        'search':'A-02','zone_id':zone['id'],'machine_type_id':kind['id'],'operational_status':'maintenance'
    }).json()['items']
    assert len(filtered)==1 and filtered[0]['id']==loc['id']
    assert filtered[0]['total_machines']==2 and filtered[0]['filtered_machines']==1
    assert filtered[0]['matched_machine_ids']==[m2['id']]
    assert client.get('/maps/locations',headers=h,params={'operational_status':'invalid'}).status_code==422
    assert client.post(f"/catalogs/machines/{m2['id']}/transfer",headers=h,json={'location_id':target['id']}).status_code==200
    moved=client.get('/maps/locations',headers=h,params={'search':'A-02'}).json()['items']
    assert len(moved)==1 and moved[0]['id']==target['id']
    assert client.post(f"/catalogs/machines/{m2['id']}/withdraw",headers=h).status_code==200
    assert client.get('/maps/locations',headers=h).json()['metrics']['unassigned_machines']==2
    assert client.patch(f"/catalogs/locations/{target['id']}",headers=h,json={'active':False}).status_code==200
    assert all(item['id']!=target['id'] for item in client.get('/maps/locations',headers=h).json()['items'])


def test_routes_snapshot_state_transitions_and_isolation(seeded, monkeypatch):
    headers=login(1)
    other=login(2)
    locations=[]
    for index,code in enumerate(('RTE-A','RTE-B')):
        response=client.post('/catalogs/locations',headers=headers,json={
            'code':code,'name':code,'latitude':19.4+index*0.01,'longitude':-99.1,'commission_percent':0
        })
        assert response.status_code==201,response.text
        locations.append(response.json())
    ids=[loc['id'] for loc in locations]
    payload={'code':'ROUTE-01','name':'Ruta uno','location_ids':ids}
    assert client.post('/routes',headers=headers,json={**payload,'location_ids':[]}).status_code==422
    assert client.post('/routes',headers=headers,json={**payload,'location_ids':[ids[0],ids[0]]}).status_code==422
    assert client.post('/routes',headers=other,json=payload).status_code==422
    unlocated=client.post('/catalogs/locations',headers=headers,json={'code':'RTE-NOGPS','name':'Sin GPS','commission_percent':0}).json()
    assert client.post('/routes',headers=headers,json={**payload,'location_ids':[unlocated['id']]}).status_code==422
    created=client.post('/routes',headers=headers,json=payload)
    assert created.status_code==201,created.text
    route=created.json()
    assert client.get(f"/routes/{route['id']}",headers=other).status_code==404
    duplicate=client.post('/routes',headers=headers,json=payload)
    assert duplicate.status_code==409,duplicate.text
    other_route=client.post('/routes',headers=headers,json={**payload,'code':'ROUTE-02'})
    assert other_route.status_code==201
    assert client.put(f"/routes/{route['id']}",headers=headers,json={**payload,'code':'ROUTE-02','location_ids':ids[::-1]}).status_code==409
    assert [stop['location_id'] for stop in client.get(f"/routes/{route['id']}",headers=headers).json()['stops']]==ids
    run=client.post(f"/routes/{route['id']}/start",headers=headers)
    assert run.status_code==201,run.text
    run=run.json()
    dashboard=client.get('/dashboard',headers=headers).json()['metrics']
    assert dashboard['runs_in_progress']==1 and dashboard['pending_visits']==2
    assert client.post(f"/routes/{route['id']}/start",headers=headers).status_code==409
    updated=client.put(f"/routes/{route['id']}",headers=headers,json={**payload,'name':'Ruta nueva','location_ids':ids[::-1]})
    assert updated.status_code==200,updated.text
    changed_location=client.put(f"/catalogs/locations/{ids[0]}",headers=headers,json={
        'code':'RTE-A','name':'Local modificado','latitude':20.1,'longitude':-99.1,'commission_percent':0
    })
    assert changed_location.status_code==200
    historical=client.get(f"/routes/runs/{run['id']}",headers=headers).json()
    assert historical['route_name']=='Ruta uno'
    assert [visit['location_id'] for visit in historical['visits']]==ids
    assert historical['visits'][0]['name']=='RTE-A' and float(historical['visits'][0]['latitude'])==19.4
    assert client.post(f"/routes/runs/{run['id']}/finish?action=complete",headers=headers).status_code==409
    first,second=run['visits']
    url=f"/routes/runs/{run['id']}/visits/{first['id']}"
    assert client.post(url,headers=headers,json={'action':'skipped'}).status_code==422
    assert client.post(url,headers=headers,json={'action':'skipped','skip_reason':'Cerrado'}).status_code==200
    assert client.post(url,headers=headers,json={'action':'recovered'}).status_code==200
    assert client.post(url,headers=headers,json={'action':'visited','observations':'Bien'}).status_code==200
    assert client.post(f"/routes/runs/{run['id']}/visits/{second['id']}",headers=headers,json={'action':'skipped','skip_reason':'No abre'}).status_code==200
    finished=client.post(f"/routes/runs/{run['id']}/finish?action=complete",headers=headers)
    assert finished.status_code==200,finished.text
    assert finished.json()['status']=='completed'
    assert [event['action'] for event in finished.json()['events']]==['skipped','recovered','visited','skipped']
    dashboard=client.get('/dashboard',headers=headers).json()['metrics']
    assert dashboard['runs_in_progress']==0 and dashboard['runs_completed_today']==1
    assert dashboard['visits_today']==1 and dashboard['pending_visits']==0
    assert client.post(url,headers=headers,json={'action':'recovered'}).status_code==409
    assert client.get('/routes/runs',headers=other).json()['items']==[]
    assert client.post('/route-engine/calculate',headers=headers,json={'location_ids':ids}).status_code==503
    assert client.patch(f"/routes/{route['id']}",headers=headers,json={'active':False}).status_code==200
    assert client.post(f"/routes/{route['id']}/start",headers=headers).status_code==409
    assert client.patch(f"/routes/{route['id']}",headers=headers,json={'active':True}).status_code==200
    next_run=client.post(f"/routes/{route['id']}/start",headers=headers)
    assert next_run.status_code==201
    assert client.post(f"/routes/runs/{next_run.json()['id']}/finish?action=cancel",headers=headers).json()['status']=='cancelled'
    assert len(client.get('/routes/runs',headers=headers,params={'status':'completed','route_id':route['id']}).json()['items'])==1

    from app.config import get_settings
    from app import route_engine
    monkeypatch.setattr(get_settings(), 'ors_api_key', 'test-key')
    requests=[]
    def fake_request(path, body):
        requests.append((path,body))
        if 'matrix' in path:
            return {'durations':[[0,5,4,10],[5,0,9,3],[4,2,0,3],[10,3,3,0]]}
        coords=body['coordinates']
        duration=400 if len(coords)==4 and coords[1][1]<coords[2][1] else 600
        return {'features':[{'geometry':{'type':'LineString','coordinates':coords},
                             'properties':{'summary':{'distance':1000,'duration':duration},
                                           'segments':[{'distance':1000,'duration':600} for _ in body['coordinates'][1:]]}}]}
    monkeypatch.setattr(route_engine,'_request',fake_request)
    calculation=client.post('/route-engine/calculate',headers=headers,json={'location_ids':ids})
    assert calculation.status_code==200 and calculation.json()['distance_km']==1
    optimized=client.post('/route-engine/optimize',headers=headers,json={'location_ids':ids})
    assert optimized.status_code==200 and optimized.json()['location_ids']==ids
    optimized=client.post('/route-engine/optimize',headers=headers,json={
        'location_ids':ids,'start_latitude':19.3,'start_longitude':-99.2,'end_latitude':19.5,'end_longitude':-99.2
    })
    assert optimized.status_code==200 and optimized.json()['location_ids']==ids[::-1]
    assert optimized.json()['suggested']['duration_seconds'] < optimized.json()['original']['duration_seconds']
    assert all('code' not in body and 'name' not in body for _,body in requests)
    estimated=client.post(f"/routes/{route['id']}/start",headers=headers)
    assert estimated.status_code==201 and float(estimated.json()['distance_km'])==1
    assert estimated.json()['geometry']['type']=='LineString'


def test_suspended_company_invalidates_existing_token(seeded):
    from uuid import UUID
    headers=login(2)
    with SessionLocal() as db:
        org=db.get(Organization,UUID(seeded[1]));org.active=False;db.commit()
    assert client.get('/auth/me',headers=headers).status_code==401
    assert client.post('/auth/login',json={'email':'owner2@example.com','password':'valid-password-123'}).status_code==401
