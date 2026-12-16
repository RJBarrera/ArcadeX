from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, field_validator, model_validator
from sqlalchemy import delete, func, select

from .catalogs import ActiveUpdate, InputModel, _commit, _find
from .dependencies import Db, Identity
from .models import Location, Route, RouteRun, RouteStop, User, Visit, VisitEvent

router = APIRouter(prefix='/routes', tags=['rutas'])


class RouteInput(InputModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    location_ids: list[UUID] = Field(min_length=1, max_length=100)
    start_latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    start_longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)
    end_latitude: Decimal | None = Field(default=None, ge=-90, le=90, max_digits=9, decimal_places=6)
    end_longitude: Decimal | None = Field(default=None, ge=-180, le=180, max_digits=9, decimal_places=6)

    @field_validator('code', 'name')
    @classmethod
    def trim_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Este campo no puede estar vacío.')
        return value

    @model_validator(mode='after')
    def validate_route(self):
        if len(set(self.location_ids)) != len(self.location_ids):
            raise ValueError('Las paradas no pueden repetirse.')
        if (self.start_latitude is None) != (self.start_longitude is None) or (self.end_latitude is None) != (self.end_longitude is None):
            raise ValueError('Las coordenadas deben capturarse en pares.')
        return self


class VisitInput(InputModel):
    action: Literal['visited', 'skipped', 'recovered']
    observations: str | None = Field(default=None, max_length=2000)
    skip_reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode='after')
    def validate_reason(self):
        self.observations = (self.observations or '').strip() or None
        self.skip_reason = (self.skip_reason or '').strip() or None
        if self.action == 'skipped' and not self.skip_reason:
            raise ValueError('Indica el motivo de la omisión.')
        if self.action != 'skipped' and self.skip_reason:
            raise ValueError('El motivo solo aplica a una omisión.')
        return self


def _locations(db, org_id, location_ids, lock=False):
    statement = select(Location).where(Location.organization_id == org_id, Location.id.in_(location_ids))
    if lock:
        statement = statement.order_by(Location.id).with_for_update()
    locations = {item.id: item for item in db.scalars(statement).all()}
    if len(locations) != len(location_ids) or any(
        not item.active or item.latitude is None or item.longitude is None for item in locations.values()
    ):
        raise HTTPException(status_code=422, detail='Todas las paradas deben ser establecimientos activos y geolocalizados de la empresa.')
    return [locations[item_id] for item_id in location_ids]


def _route_dict(db, route):
    stops = db.execute(
        select(RouteStop, Location).join(Location, (Location.id == RouteStop.location_id) & (Location.organization_id == RouteStop.organization_id))
        .where(RouteStop.route_id == route.id, RouteStop.organization_id == route.organization_id).order_by(RouteStop.position)
    ).all()
    return {
        'id': route.id, 'code': route.code, 'name': route.name, 'description': route.description,
        'active': route.active, 'created_at': route.created_at, 'updated_at': route.updated_at,
        'start_latitude': route.start_latitude, 'start_longitude': route.start_longitude,
        'end_latitude': route.end_latitude, 'end_longitude': route.end_longitude,
        'stops': [{'id': stop.id, 'location_id': loc.id, 'position': stop.position, 'code': loc.code,
                   'name': loc.name, 'latitude': loc.latitude, 'longitude': loc.longitude, 'active': loc.active}
                  for stop, loc in stops],
    }


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _run_dict(db, run):
    visits = db.scalars(select(Visit).where(Visit.organization_id == run.organization_id, Visit.run_id == run.id).order_by(Visit.position)).all()
    events = db.execute(
        select(VisitEvent, User.name).join(User, (User.id == VisitEvent.user_id) & (User.organization_id == VisitEvent.organization_id))
        .join(Visit, (Visit.id == VisitEvent.visit_id) & (Visit.organization_id == VisitEvent.organization_id))
        .where(Visit.run_id == run.id, Visit.organization_id == run.organization_id).order_by(VisitEvent.occurred_at, VisitEvent.id)
    ).all()
    user = db.scalar(select(User).where(User.id == run.user_id, User.organization_id == run.organization_id))
    finished_user = db.scalar(select(User).where(User.id == run.finished_by, User.organization_id == run.organization_id)) if run.finished_by else None
    return {
        'id': run.id, 'route_id': run.route_id, 'route_code': run.route_code, 'route_name': run.route_name,
        'user_id': run.user_id, 'user_name': user.name, 'finished_by_name': finished_user.name if finished_user else None,
        'started_at': _utc(run.started_at), 'finished_at': _utc(run.finished_at),
        'status': run.status, 'distance_km': run.distance_km, 'duration_seconds': run.duration_seconds,
        'geometry': run.geometry, 'segments': run.segments,
        'start_latitude': run.start_latitude, 'start_longitude': run.start_longitude,
        'end_latitude': run.end_latitude, 'end_longitude': run.end_longitude,
        'visits': [{'id': v.id, 'location_id': v.location_id, 'position': v.position, 'code': v.location_code,
                    'name': v.location_name, 'address': v.address, 'latitude': v.latitude, 'longitude': v.longitude,
                    'status': v.status, 'visited_at': _utc(v.visited_at), 'user_id': v.user_id,
                    'observations': v.observations, 'skip_reason': v.skip_reason} for v in visits],
        'events': [{'id': event.id, 'visit_id': event.visit_id, 'action': event.action, 'occurred_at': _utc(event.occurred_at),
                    'user_name': name, 'observations': event.observations, 'skip_reason': event.skip_reason} for event, name in events],
    }


@router.get('')
def list_routes(identity: Identity, db: Db, active: Literal['true', 'false', 'all'] = 'true'):
    _, org = identity
    statement = select(Route).where(Route.organization_id == org.id)
    if active != 'all':
        statement = statement.where(Route.active.is_(active == 'true'))
    return {'items': [_route_dict(db, item) for item in db.scalars(statement.order_by(Route.code)).all()]}


@router.post('', status_code=201)
def create_route(data: RouteInput, identity: Identity, db: Db):
    user, org = identity
    locations = _locations(db, org.id, data.location_ids, lock=True)
    values = data.model_dump(exclude={'location_ids'})
    route = Route(id=uuid4(), organization_id=org.id, created_by=user.id, updated_by=user.id, **values)
    db.add(route)
    db.add_all([RouteStop(organization_id=org.id, route_id=route.id, location_id=loc.id, position=i)
                for i, loc in enumerate(locations, 1)])
    _commit(db, route)
    return _route_dict(db, route)


@router.get('/runs')
def list_runs(identity: Identity, db: Db, route_id: UUID | None = None,
              status: Literal['in_progress', 'completed', 'cancelled'] | None = None,
              date_from: date | None = None, date_to: date | None = None):
    _, org = identity
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    statement = select(RouteRun).where(RouteRun.organization_id == org.id)
    if route_id:
        statement = statement.where(RouteRun.route_id == route_id)
    if status:
        statement = statement.where(RouteRun.status == status)
    if date_from:
        statement = statement.where(RouteRun.started_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        statement = statement.where(RouteRun.started_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc))
    runs = db.scalars(statement.order_by(RouteRun.started_at.desc())).all()
    return {'items': [_run_dict(db, run) for run in runs]}


@router.get('/runs/{run_id}')
def get_run(run_id: UUID, identity: Identity, db: Db):
    return _run_dict(db, _find(db, RouteRun, run_id, identity[1].id))


@router.post('/runs/{run_id}/finish')
def finish_run(run_id: UUID, identity: Identity, db: Db, action: Literal['complete', 'cancel']):
    user, org = identity
    run = _find(db, RouteRun, run_id, org.id, for_update=True)
    if run.status != 'in_progress':
        raise HTTPException(status_code=409, detail='El recorrido ya no está en curso.')
    if action == 'complete' and db.scalar(select(func.count()).select_from(Visit).where(
        Visit.run_id == run.id, Visit.organization_id == org.id, Visit.status == 'pending'
    )):
        raise HTTPException(status_code=409, detail='Resuelve todas las paradas pendientes antes de finalizar.')
    run.status = 'completed' if action == 'complete' else 'cancelled'
    run.finished_at = datetime.now(timezone.utc)
    run.finished_by = user.id
    _commit(db, run)
    return _run_dict(db, run)


@router.post('/runs/{run_id}/visits/{visit_id}')
def update_visit(run_id: UUID, visit_id: UUID, data: VisitInput, identity: Identity, db: Db):
    user, org = identity
    run = _find(db, RouteRun, run_id, org.id, for_update=True)
    visit = _find(db, Visit, visit_id, org.id, for_update=True)
    if visit.run_id != run.id:
        raise HTTPException(status_code=404, detail='La parada no pertenece al recorrido.')
    if run.status != 'in_progress':
        raise HTTPException(status_code=409, detail='El recorrido ya no está en curso.')
    if (data.action == 'recovered' and visit.status != 'skipped') or (data.action != 'recovered' and visit.status != 'pending'):
        raise HTTPException(status_code=409, detail='La transición de estado no está permitida.')
    visit.status = 'pending' if data.action == 'recovered' else data.action
    visit.visited_at = None if data.action == 'recovered' else datetime.now(timezone.utc)
    visit.user_id = None if data.action == 'recovered' else user.id
    visit.observations = data.observations if data.action != 'recovered' else None
    visit.skip_reason = data.skip_reason
    db.add(VisitEvent(organization_id=org.id, visit_id=visit.id, user_id=user.id, action=data.action, occurred_at=datetime.now(timezone.utc),
                      observations=data.observations, skip_reason=data.skip_reason))
    _commit(db)
    return _run_dict(db, run)


@router.get('/{route_id}')
def get_route(route_id: UUID, identity: Identity, db: Db):
    return _route_dict(db, _find(db, Route, route_id, identity[1].id))


@router.put('/{route_id}')
def update_route(route_id: UUID, data: RouteInput, identity: Identity, db: Db):
    user, org = identity
    route = _find(db, Route, route_id, org.id, for_update=True)
    locations = _locations(db, org.id, data.location_ids, lock=True)
    db.execute(delete(RouteStop).where(RouteStop.route_id == route.id, RouteStop.organization_id == org.id))
    for key, value in data.model_dump(exclude={'location_ids'}).items():
        setattr(route, key, value)
    route.updated_by = user.id
    route.updated_at = datetime.now(timezone.utc)
    db.add_all([RouteStop(organization_id=org.id, route_id=route.id, location_id=loc.id, position=i)
                for i, loc in enumerate(locations, 1)])
    _commit(db, route)
    return _route_dict(db, route)


@router.patch('/{route_id}')
def set_route_active(route_id: UUID, data: ActiveUpdate, identity: Identity, db: Db):
    user, org = identity
    route = _find(db, Route, route_id, org.id, for_update=True)
    route.active = data.active
    route.updated_by = user.id
    route.updated_at = datetime.now(timezone.utc)
    _commit(db, route)
    return _route_dict(db, route)


@router.post('/{route_id}/start', status_code=201)
def start_run(route_id: UUID, identity: Identity, db: Db):
    user, org = identity
    route = _find(db, Route, route_id, org.id, for_update=True)
    if not route.active:
        raise HTTPException(status_code=409, detail='La ruta está inactiva.')
    if db.scalar(select(RouteRun.id).where(RouteRun.route_id == route.id, RouteRun.organization_id == org.id, RouteRun.status == 'in_progress')):
        raise HTTPException(status_code=409, detail='Esta ruta ya tiene un recorrido en curso.')
    location_ids = list(db.scalars(select(RouteStop.location_id).where(
        RouteStop.route_id == route.id, RouteStop.organization_id == org.id
    ).order_by(RouteStop.position)))
    if not location_ids:
        raise HTTPException(status_code=422, detail='La ruta no tiene paradas.')
    locations = _locations(db, org.id, location_ids, lock=True)
    run = RouteRun(id=uuid4(), organization_id=org.id, route_id=route.id, user_id=user.id, route_code=route.code, route_name=route.name,
                   status='in_progress', start_latitude=route.start_latitude, start_longitude=route.start_longitude,
                   end_latitude=route.end_latitude, end_longitude=route.end_longitude)
    warning = None
    from .config import get_settings
    from .route_engine import _coordinates, _directions, RoutingInput
    if get_settings().ors_api_key and len(locations) > 50:
        warning = 'La ruta supera el límite de cálculo del proveedor; el recorrido se inició sin estimaciones.'
    elif get_settings().ors_api_key:
        try:
            request = RoutingInput(location_ids=location_ids, start_latitude=route.start_latitude,
                                   start_longitude=route.start_longitude, end_latitude=route.end_latitude,
                                   end_longitude=route.end_longitude)
            estimate = _directions(_coordinates(request, locations))
            run.distance_km = Decimal(str(estimate['distance_km']))
            run.duration_seconds = round(estimate['duration_seconds'])
            run.geometry = estimate['geometry']
            run.segments = estimate['segments']
        except HTTPException as exc:
            warning = str(exc.detail)
    db.add(run)
    db.add_all([Visit(organization_id=org.id, run_id=run.id, location_id=loc.id, position=i, location_code=loc.code,
                      location_name=loc.name, address=loc.address, latitude=loc.latitude, longitude=loc.longitude,
                      status='pending') for i, loc in enumerate(locations, 1)])
    _commit(db, run)
    return {**_run_dict(db, run), 'warning': warning}
