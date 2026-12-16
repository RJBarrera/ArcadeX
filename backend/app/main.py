from datetime import datetime, time, timedelta, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from .catalogs import router as catalogs_router
from .config import get_settings
from .dependencies import Db, Identity, denied
from .maps import router as maps_router
from .routes import router as routes_router
from .route_engine import router as route_engine_router
from .models import Location, Machine, MachineAssignment, MachineType, Organization, Route, RouteRun, User, Visit, Zone
from .security import DUMMY_HASH, issue_token, verify_password

app = FastAPI(title='ArcadeX API', version='0.4.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=False,
    allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
    allow_headers=['Authorization', 'Content-Type'],
)
app.include_router(catalogs_router)
app.include_router(maps_router)
app.include_router(routes_router)
app.include_router(route_engine_router)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'


@app.get('/health')
def health():
    return {'status':'ok','version':'0.4.0'}

@app.post('/auth/login', response_model=TokenResponse)
def login(data: LoginRequest, db: Db):
    result = db.execute(select(User, Organization).join(Organization, User.organization_id == Organization.id).where(User.email == str(data.email).lower())).one_or_none()
    valid = verify_password(data.password, result[0].password_hash if result else DUMMY_HASH)
    if not result or not valid or not result[0].active or not result[1].active:
        raise denied()
    return TokenResponse(access_token=issue_token(result[0].id))

@app.get('/auth/me')
def me(identity: Identity):
    user, org = identity
    return {'id':user.id,'name':user.name,'email':user.email,'role':user.role,'organization':{'id':org.id,'name':org.name}}

@app.get('/dashboard')
def dashboard(identity: Identity, db: Db):
    _, org = identity
    def active_count(model):
        return db.scalar(
            select(func.count()).select_from(model).where(
                model.organization_id == org.id,
                model.active.is_(True),
            )
        ) or 0

    active_machines = active_count(Machine)
    assigned_machines = db.scalar(
        select(func.count())
        .select_from(MachineAssignment)
        .join(Machine, Machine.id == MachineAssignment.machine_id)
        .where(
            MachineAssignment.organization_id == org.id,
            MachineAssignment.ended_at.is_(None),
            Machine.active.is_(True),
        )
    ) or 0
    status_counts = {
        status: db.scalar(
            select(func.count()).select_from(Machine).where(
                Machine.organization_id == org.id,
                Machine.active.is_(True),
                Machine.operational_status == status,
            )
        ) or 0
        for status in ('operational', 'maintenance', 'out_of_service')
    }
    today = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    runs_in_progress = db.scalar(select(func.count()).select_from(RouteRun).where(
        RouteRun.organization_id == org.id, RouteRun.status == 'in_progress')) or 0
    completed_today = db.scalar(select(func.count()).select_from(RouteRun).where(
        RouteRun.organization_id == org.id, RouteRun.status == 'completed',
        RouteRun.finished_at >= today, RouteRun.finished_at < today + timedelta(days=1))) or 0
    visits_today = db.scalar(select(func.count()).select_from(Visit).where(
        Visit.organization_id == org.id, Visit.status == 'visited',
        Visit.visited_at >= today, Visit.visited_at < today + timedelta(days=1))) or 0
    pending_visits = db.scalar(select(func.count()).select_from(Visit).join(
        RouteRun, (RouteRun.id == Visit.run_id) & (RouteRun.organization_id == Visit.organization_id)
    ).where(Visit.organization_id == org.id, Visit.status == 'pending', RouteRun.status == 'in_progress')) or 0
    return {
        'organization_id': org.id,
        'modules': {
            'machines': 'available',
            'locations': 'available',
            'zones': 'available',
            'machine_types': 'available',
            'routes': 'available',
            'collections': 'planned',
        },
        'metrics': {
            'active_machines': active_machines,
            'operational_machines': status_counts['operational'],
            'maintenance_machines': status_counts['maintenance'],
            'out_of_service_machines': status_counts['out_of_service'],
            'unassigned_machines': active_machines - assigned_machines,
            'active_locations': active_count(Location),
            'active_zones': active_count(Zone),
            'active_machine_types': active_count(MachineType),
            'active_routes': active_count(Route),
            'runs_in_progress': runs_in_progress,
            'runs_completed_today': completed_today,
            'visits_today': visits_today,
            'pending_visits': pending_visits,
        },
    }
