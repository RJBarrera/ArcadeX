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


def test_suspended_company_invalidates_existing_token(seeded):
    from uuid import UUID
    headers=login(2)
    with SessionLocal() as db:
        org=db.get(Organization,UUID(seeded[1]));org.active=False;db.commit()
    assert client.get('/auth/me',headers=headers).status_code==401
    assert client.post('/auth/login',json={'email':'owner2@example.com','password':'valid-password-123'}).status_code==401
