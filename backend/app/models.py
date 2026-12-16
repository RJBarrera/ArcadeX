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
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class User(Base):
    __tablename__ = 'users'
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
