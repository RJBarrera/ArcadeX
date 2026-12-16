from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .dependencies import Db, Identity
from .models import Location, Machine, MachineAssignment, MachineType, Organization, Zone

router = APIRouter(prefix='/catalogs', tags=['catálogos'])
MachineStatus = Literal['operational', 'maintenance', 'out_of_service']
ActiveFilter = Literal['true', 'false', 'all']


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class NamedCatalogInput(InputModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)

    @field_validator('code', 'name')
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Este campo no puede estar vacío.')
        return value

    @field_validator('description')
    @classmethod
    def trim_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class LocationInput(InputModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    zone_id: UUID | None = None
    address: str | None = Field(default=None, max_length=500)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)
    commission_percent: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)

    @field_validator('code', 'name')
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Este campo no puede estar vacío.')
        return value

    @field_validator('address')
    @classmethod
    def trim_address(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode='after')
    def validate_coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('La latitud y longitud deben capturarse juntas.')
        return self


class MachineInput(InputModel):
    code: str = Field(min_length=1, max_length=40)
    machine_type_id: UUID
    operational_status: MachineStatus = 'operational'

    @field_validator('code')
    @classmethod
    def trim_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('El código no puede estar vacío.')
        return value


class ActiveUpdate(InputModel):
    active: bool


class AssignmentInput(InputModel):
    location_id: UUID


def _active_value(value: ActiveFilter) -> bool | None:
    if value == 'all':
        return None
    return value == 'true'


def _list_items(
    db: Session,
    model,
    organization_id: UUID,
    active: bool | None,
    search: str | None,
    limit: int,
    offset: int,
):
    conditions = [model.organization_id == organization_id]
    if active is not None:
        conditions.append(model.active.is_(active))
    if search and search.strip():
        term = f'%{search.strip()}%'
        conditions.append(or_(model.code.ilike(term), model.name.ilike(term)))
    total = db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
    items = db.scalars(
        select(model).where(*conditions).order_by(model.code).offset(offset).limit(limit)
    ).all()
    return items, total


def _page(items, total: int, limit: int, offset: int, serialize):
    return {
        'items': [serialize(item) for item in items],
        'total': total,
        'limit': limit,
        'offset': offset,
    }


def _commit(db: Session, *entities):
    try:
        db.commit()
        for entity in entities:
            db.refresh(entity)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail='El cambio entra en conflicto con datos existentes.')


def _not_found():
    raise HTTPException(status_code=404, detail='El registro no existe en esta empresa.')


def _find(db: Session, model, item_id: UUID, organization_id: UUID, for_update: bool = False):
    statement = select(model).where(model.id == item_id, model.organization_id == organization_id)
    if for_update:
        statement = statement.with_for_update()
    item = db.scalar(statement)
    if item is None:
        _not_found()
    return item


def _require_active_parent(db: Session, model, item_id: UUID, organization_id: UUID, label: str):
    item = db.scalar(
        select(model).where(
            model.id == item_id,
            model.organization_id == organization_id,
            model.active.is_(True),
        ).with_for_update()
    )
    if item is None:
        raise HTTPException(status_code=422, detail=f'{label} inexistente o inactivo en esta empresa.')
    return item


def _machine_type_dict(item: MachineType):
    return {
        'id': item.id,
        'organization_id': item.organization_id,
        'code': item.code,
        'name': item.name,
        'description': item.description,
        'active': item.active,
        'created_at': item.created_at,
    }


def _zone_dict(item: Zone):
    return {
        'id': item.id,
        'organization_id': item.organization_id,
        'code': item.code,
        'name': item.name,
        'description': item.description,
        'active': item.active,
        'created_at': item.created_at,
    }


def _location_dict(item: Location, zone: Zone | None = None):
    return {
        'id': item.id,
        'organization_id': item.organization_id,
        'zone_id': item.zone_id,
        'zone': {'id': zone.id, 'code': zone.code, 'name': zone.name} if zone else None,
        'code': item.code,
        'name': item.name,
        'address': item.address,
        'latitude': item.latitude,
        'longitude': item.longitude,
        'commission_percent': item.commission_percent,
        'active': item.active,
        'created_at': item.created_at,
    }


def _assignment_dict(item: MachineAssignment, location: Location):
    return {
        'id': item.id,
        'machine_id': item.machine_id,
        'location_id': item.location_id,
        'location': {'id': location.id, 'code': location.code, 'name': location.name},
        'assigned_at': item.assigned_at,
        'ended_at': item.ended_at,
        'end_reason': item.end_reason,
    }


def _current_assignment(db: Session, machine: Machine):
    row = db.execute(
        select(MachineAssignment, Location)
        .join(Location, Location.id == MachineAssignment.location_id)
        .where(
            MachineAssignment.machine_id == machine.id,
            MachineAssignment.organization_id == machine.organization_id,
            MachineAssignment.ended_at.is_(None),
        )
    ).one_or_none()
    return _assignment_dict(*row) if row else None


def _machine_dict(db: Session, item: Machine):
    machine_type = db.get(MachineType, item.machine_type_id)
    return {
        'id': item.id,
        'organization_id': item.organization_id,
        'machine_type_id': item.machine_type_id,
        'machine_type': {'id': machine_type.id, 'code': machine_type.code, 'name': machine_type.name},
        'code': item.code,
        'operational_status': item.operational_status,
        'active': item.active,
        'created_at': item.created_at,
        'current_assignment': _current_assignment(db, item),
    }


def _current_assignment_for_machine(db: Session, machine_id: UUID, organization_id: UUID):
    return db.scalar(
        select(MachineAssignment).where(
            MachineAssignment.machine_id == machine_id,
            MachineAssignment.organization_id == organization_id,
            MachineAssignment.ended_at.is_(None),
        )
    )


@router.get('/machine-types')
def list_machine_types(
    identity: Identity,
    db: Db,
    search: str | None = None,
    active: ActiveFilter = 'true',
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    _, organization = identity
    items, total = _list_items(db, MachineType, organization.id, _active_value(active), search, limit, offset)
    return _page(items, total, limit, offset, _machine_type_dict)


@router.post('/machine-types', status_code=201)
def create_machine_type(data: NamedCatalogInput, identity: Identity, db: Db):
    _, organization = identity
    item = MachineType(organization_id=organization.id, **data.model_dump())
    db.add(item)
    _commit(db, item)
    return _machine_type_dict(item)


@router.get('/machine-types/{item_id}')
def get_machine_type(item_id: UUID, identity: Identity, db: Db):
    _, organization = identity
    return _machine_type_dict(_find(db, MachineType, item_id, organization.id))


@router.put('/machine-types/{item_id}')
def update_machine_type(item_id: UUID, data: NamedCatalogInput, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, MachineType, item_id, organization.id, for_update=True)
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    _commit(db, item)
    return _machine_type_dict(item)


@router.patch('/machine-types/{item_id}')
def set_machine_type_active(item_id: UUID, data: ActiveUpdate, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, MachineType, item_id, organization.id, for_update=True)
    if item.active and not data.active:
        used = db.scalar(
            select(func.count()).select_from(Machine).where(
                Machine.organization_id == organization.id,
                Machine.machine_type_id == item.id,
                Machine.active.is_(True),
            )
        )
        if used:
            raise HTTPException(status_code=409, detail='No se puede desactivar: hay máquinas activas de este tipo.')
    item.active = data.active
    _commit(db, item)
    return _machine_type_dict(item)


@router.get('/zones')
def list_zones(
    identity: Identity,
    db: Db,
    search: str | None = None,
    active: ActiveFilter = 'true',
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    _, organization = identity
    items, total = _list_items(db, Zone, organization.id, _active_value(active), search, limit, offset)
    return _page(items, total, limit, offset, _zone_dict)


@router.post('/zones', status_code=201)
def create_zone(data: NamedCatalogInput, identity: Identity, db: Db):
    _, organization = identity
    item = Zone(organization_id=organization.id, **data.model_dump())
    db.add(item)
    _commit(db, item)
    return _zone_dict(item)


@router.get('/zones/{item_id}')
def get_zone(item_id: UUID, identity: Identity, db: Db):
    _, organization = identity
    return _zone_dict(_find(db, Zone, item_id, organization.id))


@router.put('/zones/{item_id}')
def update_zone(item_id: UUID, data: NamedCatalogInput, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Zone, item_id, organization.id, for_update=True)
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    _commit(db, item)
    return _zone_dict(item)


@router.patch('/zones/{item_id}')
def set_zone_active(item_id: UUID, data: ActiveUpdate, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Zone, item_id, organization.id, for_update=True)
    if item.active and not data.active:
        used = db.scalar(
            select(func.count()).select_from(Location).where(
                Location.organization_id == organization.id,
                Location.zone_id == item.id,
                Location.active.is_(True),
            )
        )
        if used:
            raise HTTPException(status_code=409, detail='No se puede desactivar: hay establecimientos activos en esta zona.')
    item.active = data.active
    _commit(db, item)
    return _zone_dict(item)


@router.get('/locations')
def list_locations(
    identity: Identity,
    db: Db,
    search: str | None = None,
    active: ActiveFilter = 'true',
    zone_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    _, organization = identity
    conditions = [Location.organization_id == organization.id]
    active_value = _active_value(active)
    if active_value is not None:
        conditions.append(Location.active.is_(active_value))
    if zone_id:
        conditions.append(Location.zone_id == zone_id)
    if search and search.strip():
        term = f'%{search.strip()}%'
        conditions.append(or_(Location.code.ilike(term), Location.name.ilike(term), Location.address.ilike(term)))
    total = db.scalar(select(func.count()).select_from(Location).where(*conditions)) or 0
    items = db.scalars(
        select(Location).where(*conditions).order_by(Location.code).offset(offset).limit(limit)
    ).all()
    zones = {
        zone.id: zone
        for zone in db.scalars(
            select(Zone).where(
                Zone.organization_id == organization.id,
                Zone.id.in_([item.zone_id for item in items if item.zone_id]),
            )
        ).all()
    } if items else {}
    return _page(items, total, limit, offset, lambda item: _location_dict(item, zones.get(item.zone_id)))


@router.post('/locations', status_code=201)
def create_location(data: LocationInput, identity: Identity, db: Db):
    _, organization = identity
    values = data.model_dump()
    if values['zone_id'] is not None:
        _require_active_parent(db, Zone, values['zone_id'], organization.id, 'La zona')
    item = Location(organization_id=organization.id, **values)
    db.add(item)
    _commit(db, item)
    zone = db.get(Zone, item.zone_id) if item.zone_id else None
    return _location_dict(item, zone)


@router.get('/locations/{item_id}')
def get_location(item_id: UUID, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Location, item_id, organization.id)
    return _location_dict(item, db.get(Zone, item.zone_id) if item.zone_id else None)


@router.put('/locations/{item_id}')
def update_location(item_id: UUID, data: LocationInput, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Location, item_id, organization.id, for_update=True)
    values = data.model_dump()
    if values['zone_id'] is not None and (item.active or values['zone_id'] != item.zone_id):
        _require_active_parent(db, Zone, values['zone_id'], organization.id, 'La zona')
    for key, value in values.items():
        setattr(item, key, value)
    _commit(db, item)
    zone = db.get(Zone, item.zone_id) if item.zone_id else None
    return _location_dict(item, zone)


@router.patch('/locations/{item_id}')
def set_location_active(item_id: UUID, data: ActiveUpdate, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Location, item_id, organization.id, for_update=True)
    if item.active and not data.active:
        assigned = db.scalar(
            select(func.count()).select_from(MachineAssignment).where(
                MachineAssignment.organization_id == organization.id,
                MachineAssignment.location_id == item.id,
                MachineAssignment.ended_at.is_(None),
            )
        )
        if assigned:
            raise HTTPException(status_code=409, detail='Retira o traslada las máquinas antes de desactivar el establecimiento.')
    if data.active and item.zone_id is not None:
        _require_active_parent(db, Zone, item.zone_id, organization.id, 'La zona')
    item.active = data.active
    _commit(db, item)
    zone = db.get(Zone, item.zone_id) if item.zone_id else None
    return _location_dict(item, zone)


@router.get('/machines')
def list_machines(
    identity: Identity,
    db: Db,
    search: str | None = None,
    active: ActiveFilter = 'true',
    operational_status: MachineStatus | None = None,
    machine_type_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    _, organization = identity
    conditions = [Machine.organization_id == organization.id]
    active_value = _active_value(active)
    if active_value is not None:
        conditions.append(Machine.active.is_(active_value))
    if operational_status:
        conditions.append(Machine.operational_status == operational_status)
    if machine_type_id:
        conditions.append(Machine.machine_type_id == machine_type_id)
    if search and search.strip():
        conditions.append(Machine.code.ilike(f'%{search.strip()}%'))
    total = db.scalar(select(func.count()).select_from(Machine).where(*conditions)) or 0
    items = db.scalars(
        select(Machine).where(*conditions).order_by(Machine.code).offset(offset).limit(limit)
    ).all()
    return _page(items, total, limit, offset, lambda item: _machine_dict(db, item))


@router.post('/machines', status_code=201)
def create_machine(data: MachineInput, identity: Identity, db: Db):
    _, organization = identity
    _require_active_parent(db, MachineType, data.machine_type_id, organization.id, 'El tipo de máquina')
    item = Machine(organization_id=organization.id, **data.model_dump())
    db.add(item)
    _commit(db, item)
    return _machine_dict(db, item)


@router.get('/machines/{item_id}')
def get_machine(item_id: UUID, identity: Identity, db: Db):
    _, organization = identity
    return _machine_dict(db, _find(db, Machine, item_id, organization.id))


@router.put('/machines/{item_id}')
def update_machine(item_id: UUID, data: MachineInput, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Machine, item_id, organization.id, for_update=True)
    if item.active or data.machine_type_id != item.machine_type_id:
        _require_active_parent(db, MachineType, data.machine_type_id, organization.id, 'El tipo de máquina')
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    _commit(db, item)
    return _machine_dict(db, item)


@router.patch('/machines/{item_id}')
def set_machine_active(item_id: UUID, data: ActiveUpdate, identity: Identity, db: Db):
    _, organization = identity
    item = _find(db, Machine, item_id, organization.id, for_update=True)
    if item.active and not data.active and _current_assignment_for_machine(db, item.id, organization.id):
        raise HTTPException(status_code=409, detail='Retira la máquina de su establecimiento antes de darla de baja.')
    if data.active:
        _require_active_parent(db, MachineType, item.machine_type_id, organization.id, 'El tipo de máquina')
    item.active = data.active
    _commit(db, item)
    return _machine_dict(db, item)


def _get_machine_for_assignment(db: Session, machine_id: UUID, organization: Organization):
    machine = _find(db, Machine, machine_id, organization.id, for_update=True)
    if not machine.active:
        raise HTTPException(status_code=409, detail='La máquina está inactiva.')
    return machine


def _get_assignment_location(db: Session, location_id: UUID, organization: Organization):
    return _require_active_parent(db, Location, location_id, organization.id, 'El establecimiento')


def _record_assignment(
    db: Session,
    machine: Machine,
    location: Location,
    previous: MachineAssignment | None = None,
):
    try:
        now = datetime.now(timezone.utc)
        if previous:
            previous.ended_at = now
            previous.end_reason = 'transfer'
            db.flush()
        assignment = MachineAssignment(
            organization_id=machine.organization_id,
            machine_id=machine.id,
            location_id=location.id,
            assigned_at=now,
        )
        db.add(assignment)
        db.commit()
        db.refresh(assignment)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail='La máquina ya tiene una asignación vigente.')
    return _assignment_dict(assignment, location)


@router.post('/machines/{machine_id}/assignment', status_code=201)
def assign_machine(machine_id: UUID, data: AssignmentInput, identity: Identity, db: Db):
    _, organization = identity
    machine = _get_machine_for_assignment(db, machine_id, organization)
    if _current_assignment_for_machine(db, machine.id, organization.id):
        raise HTTPException(status_code=409, detail='La máquina ya está asignada; usa la acción de traslado.')
    location = _get_assignment_location(db, data.location_id, organization)
    return _record_assignment(db, machine, location)


@router.post('/machines/{machine_id}/transfer')
def transfer_machine(machine_id: UUID, data: AssignmentInput, identity: Identity, db: Db):
    _, organization = identity
    machine = _get_machine_for_assignment(db, machine_id, organization)
    previous = _current_assignment_for_machine(db, machine.id, organization.id)
    if previous is None:
        raise HTTPException(status_code=409, detail='La máquina no tiene una asignación vigente para trasladar.')
    if previous.location_id == data.location_id:
        raise HTTPException(status_code=422, detail='El establecimiento de destino debe ser diferente.')
    location = _get_assignment_location(db, data.location_id, organization)
    return _record_assignment(db, machine, location, previous)


@router.post('/machines/{machine_id}/withdraw')
def withdraw_machine(machine_id: UUID, identity: Identity, db: Db):
    _, organization = identity
    machine = _get_machine_for_assignment(db, machine_id, organization)
    assignment = _current_assignment_for_machine(db, machine.id, organization.id)
    if assignment is None:
        raise HTTPException(status_code=409, detail='La máquina no tiene una asignación vigente.')
    assignment.ended_at = datetime.now(timezone.utc)
    assignment.end_reason = 'withdrawal'
    _commit(db, assignment)
    location = db.get(Location, assignment.location_id)
    return _assignment_dict(assignment, location)


@router.get('/machines/{machine_id}/assignments')
def list_machine_assignments(machine_id: UUID, identity: Identity, db: Db):
    _, organization = identity
    machine = _find(db, Machine, machine_id, organization.id)
    rows = db.execute(
        select(MachineAssignment, Location)
        .join(Location, Location.id == MachineAssignment.location_id)
        .where(
            MachineAssignment.machine_id == machine.id,
            MachineAssignment.organization_id == organization.id,
        )
        .order_by(MachineAssignment.assigned_at.desc(), MachineAssignment.id.desc())
    ).all()
    return {'items': [_assignment_dict(assignment, location) for assignment, location in rows]}
