from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Uuid,
    UniqueConstraint,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

class Organization(Base):
    __tablename__ = 'organizations'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default='America/Mazatlan', server_default='America/Mazatlan')
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class User(Base):
    __tablename__ = 'users'
    __table_args__ = (Index('uq_users_id_org', 'id', 'organization_id', unique=True),)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(32), default='owner')
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MachineType(Base):
    __tablename__ = 'machine_types'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_machine_types_id_org'),
        Index('uq_machine_types_org_code_ci', 'organization_id', func.lower(text('code')), unique=True),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id', name='fk_machine_types_organization'), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Zone(Base):
    __tablename__ = 'zones'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_zones_id_org'),
        Index('uq_zones_org_code_ci', 'organization_id', func.lower(text('code')), unique=True),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id', name='fk_zones_organization'), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Location(Base):
    __tablename__ = 'locations'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_locations_id_org'),
        Index('uq_locations_org_code_ci', 'organization_id', func.lower(text('code')), unique=True),
        Index('ix_locations_zone_id', 'zone_id'),
        ForeignKeyConstraint(
            ['zone_id', 'organization_id'],
            ['zones.id', 'zones.organization_id'],
            name='fk_locations_zone_org',
        ),
        CheckConstraint(
            '(latitude IS NULL AND longitude IS NULL) OR '
            '(latitude IS NOT NULL AND longitude IS NOT NULL)',
            name='ck_locations_coordinate_pair',
        ),
        CheckConstraint('latitude IS NULL OR latitude BETWEEN -90 AND 90', name='ck_locations_latitude_range'),
        CheckConstraint('longitude IS NULL OR longitude BETWEEN -180 AND 180', name='ck_locations_longitude_range'),
        CheckConstraint('commission_percent BETWEEN 0 AND 100', name='ck_locations_commission_range'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id', name='fk_locations_organization'), nullable=False, index=True)
    zone_id: Mapped[UUID | None] = mapped_column(Uuid)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Machine(Base):
    __tablename__ = 'machines'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_machines_id_org'),
        Index('uq_machines_org_code_ci', 'organization_id', func.lower(text('code')), unique=True),
        Index('ix_machines_machine_type_id', 'machine_type_id'),
        ForeignKeyConstraint(
            ['machine_type_id', 'organization_id'],
            ['machine_types.id', 'machine_types.organization_id'],
            name='fk_machines_type_org',
        ),
        CheckConstraint(
            "operational_status IN ('operational', 'maintenance', 'out_of_service')",
            name='ck_machines_operational_status',
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id', name='fk_machines_organization'), nullable=False, index=True)
    machine_type_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    operational_status: Mapped[str] = mapped_column(String(24), nullable=False, default='operational', server_default='operational')
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MachineAssignment(Base):
    __tablename__ = 'machine_assignments'
    __table_args__ = (
        Index('uq_machine_assignments_context', 'id', 'organization_id', 'machine_id', 'location_id', unique=True),
        ForeignKeyConstraint(
            ['machine_id', 'organization_id'],
            ['machines.id', 'machines.organization_id'],
            name='fk_machine_assignments_machine_org',
        ),
        ForeignKeyConstraint(
            ['location_id', 'organization_id'],
            ['locations.id', 'locations.organization_id'],
            name='fk_machine_assignments_location_org',
        ),
        CheckConstraint(
            "(ended_at IS NULL AND end_reason IS NULL) OR "
            "(ended_at IS NOT NULL AND end_reason IN ('transfer', 'withdrawal'))",
            name='ck_machine_assignments_end_state',
        ),
        CheckConstraint('ended_at IS NULL OR ended_at >= assigned_at', name='ck_machine_assignments_date_order'),
        Index(
            'uq_machine_assignments_current_machine',
            'machine_id',
            unique=True,
            postgresql_where=text('ended_at IS NULL'),
            sqlite_where=text('ended_at IS NULL'),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id', name='fk_machine_assignments_organization'), nullable=False, index=True)
    machine_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    location_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(20))


class Route(Base):
    __tablename__ = 'routes'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_routes_id_org'),
        Index('uq_routes_org_code_ci', 'organization_id', func.lower(text('code')), unique=True),
        CheckConstraint('(start_latitude IS NULL AND start_longitude IS NULL) OR (start_latitude IS NOT NULL AND start_longitude IS NOT NULL AND start_latitude BETWEEN -90 AND 90 AND start_longitude BETWEEN -180 AND 180)', name='ck_routes_start'),
        CheckConstraint('(end_latitude IS NULL AND end_longitude IS NULL) OR (end_latitude IS NOT NULL AND end_longitude IS NOT NULL AND end_latitude BETWEEN -90 AND 90 AND end_longitude BETWEEN -180 AND 180)', name='ck_routes_end'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    start_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    start_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    end_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    end_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    created_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    updated_by: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    __table_args__ += (
        ForeignKeyConstraint(['created_by', 'organization_id'], ['users.id', 'users.organization_id'], name='fk_routes_created_by_org'),
        ForeignKeyConstraint(['updated_by', 'organization_id'], ['users.id', 'users.organization_id'], name='fk_routes_updated_by_org'),
    )


class RouteStop(Base):
    __tablename__ = 'route_stops'
    __table_args__ = (
        UniqueConstraint('route_id', 'location_id', name='uq_route_stops_location'),
        UniqueConstraint('route_id', 'position', name='uq_route_stops_position'),
        CheckConstraint('position > 0', name='ck_route_stops_position'),
        ForeignKeyConstraint(['route_id', 'organization_id'], ['routes.id', 'routes.organization_id'], name='fk_route_stops_route_org'),
        ForeignKeyConstraint(['location_id', 'organization_id'], ['locations.id', 'locations.organization_id'], name='fk_route_stops_location_org'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    route_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    location_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class RouteRun(Base):
    __tablename__ = 'route_runs'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_route_runs_id_org'),
        ForeignKeyConstraint(['route_id', 'organization_id'], ['routes.id', 'routes.organization_id'], name='fk_route_runs_route_org'),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], name='fk_route_runs_user_org'),
        ForeignKeyConstraint(['finished_by', 'organization_id'], ['users.id', 'users.organization_id'], name='fk_route_runs_finished_by_org'),
        CheckConstraint("status IN ('in_progress','completed','cancelled')", name='ck_route_runs_status'),
        CheckConstraint("(status = 'in_progress' AND finished_at IS NULL) OR (status IN ('completed','cancelled') AND finished_at IS NOT NULL)", name='ck_route_runs_finished'),
        CheckConstraint('finished_at IS NULL OR finished_at >= started_at', name='ck_route_runs_dates'),
        CheckConstraint('distance_km IS NULL OR distance_km >= 0', name='ck_route_runs_distance'),
        CheckConstraint('duration_seconds IS NULL OR duration_seconds >= 0', name='ck_route_runs_duration'),
        Index('uq_route_runs_active_route', 'route_id', unique=True, postgresql_where=text("status = 'in_progress'"), sqlite_where=text("status = 'in_progress'")),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    route_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    finished_by: Mapped[UUID | None] = mapped_column(Uuid)
    route_code: Mapped[str] = mapped_column(String(40), nullable=False)
    route_name: Mapped[str] = mapped_column(String(160), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default='in_progress')
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    geometry: Mapped[dict | None] = mapped_column(JSON)
    segments: Mapped[list | None] = mapped_column(JSON)
    start_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    start_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    end_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    end_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))


class Visit(Base):
    __tablename__ = 'visits'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_visits_id_org'),
        Index('uq_visits_id_org_location', 'id', 'organization_id', 'location_id', unique=True),
        UniqueConstraint('run_id', 'position', name='uq_visits_run_position'),
        UniqueConstraint('run_id', 'location_id', name='uq_visits_run_location'),
        ForeignKeyConstraint(['run_id', 'organization_id'], ['route_runs.id', 'route_runs.organization_id'], name='fk_visits_run_org'),
        ForeignKeyConstraint(['location_id', 'organization_id'], ['locations.id', 'locations.organization_id'], name='fk_visits_location_org'),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], name='fk_visits_user_org'),
        CheckConstraint('position > 0', name='ck_visits_position'),
        CheckConstraint("status IN ('pending','visited','skipped')", name='ck_visits_status'),
        CheckConstraint("skip_reason IS NULL OR length(trim(skip_reason)) > 0", name='ck_visits_skip_reason'),
        CheckConstraint("(status = 'pending' AND visited_at IS NULL AND user_id IS NULL AND skip_reason IS NULL) OR (status = 'visited' AND visited_at IS NOT NULL AND user_id IS NOT NULL AND skip_reason IS NULL) OR (status = 'skipped' AND visited_at IS NOT NULL AND user_id IS NOT NULL AND skip_reason IS NOT NULL)", name='ck_visits_state'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    run_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    location_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    location_code: Mapped[str] = mapped_column(String(40), nullable=False)
    location_name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500))
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default='pending')
    visited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_id: Mapped[UUID | None] = mapped_column(Uuid)
    observations: Mapped[str | None] = mapped_column(String(2000))
    skip_reason: Mapped[str | None] = mapped_column(String(500))


class VisitEvent(Base):
    __tablename__ = 'visit_events'
    __table_args__ = (
        ForeignKeyConstraint(['visit_id', 'organization_id'], ['visits.id', 'visits.organization_id'], name='fk_visit_events_visit_org'),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], name='fk_visit_events_user_org'),
        CheckConstraint("action IN ('visited','skipped','recovered')", name='ck_visit_events_action'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    visit_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    observations: Mapped[str | None] = mapped_column(String(2000))
    skip_reason: Mapped[str | None] = mapped_column(String(500))
