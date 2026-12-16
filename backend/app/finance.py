import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from .catalogs import InputModel, _find
from .dependencies import Db, Identity
from .finance_models import (
    Collection, Commission, CommissionPayment, CommissionRefund, DailyClosure, DailyClosureItem,
    Expense, ExpenseCategory, FinancialReversal, PaymentAllocation, VisitMachineReview,
)
from .models import Location, Machine, MachineAssignment, MachineType, Organization, Route, RouteRun, User, Visit, Zone

router = APIRouter(prefix='/finance', tags=['finanzas operativas'])
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2, allow_inf_nan=False)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2, allow_inf_nan=False)]
CashSource = Literal['collected', 'other']
CENT = Decimal('0.01')
ZERO = Decimal('0.00')


class CollectionInput(InputModel):
    idempotency_key: UUID
    machine_id: UUID
    location_id: UUID
    visit_id: UUID | None = None
    amount: Money
    observations: str | None = Field(default=None, max_length=2000)


class CollectionBatchInput(InputModel):
    items: list[CollectionInput] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique_items(self):
        if len({item.idempotency_key for item in self.items}) != len(self.items):
            raise ValueError('Cada corte requiere una clave de idempotencia distinta.')
        if len({item.machine_id for item in self.items}) != len(self.items):
            raise ValueError('Una máquina no puede repetirse en la misma captura.')
        return self


class ReviewInput(InputModel):
    machine_id: UUID


class AllocationInput(InputModel):
    commission_id: UUID
    amount: PositiveMoney


class PaymentInput(InputModel):
    idempotency_key: UUID
    allocations: list[AllocationInput] = Field(min_length=1, max_length=100)
    method: str = Field(min_length=1, max_length=80)
    cash_source: CashSource
    observations: str | None = Field(default=None, max_length=2000)

    @model_validator(mode='after')
    def unique_commissions(self):
        if len({item.commission_id for item in self.allocations}) != len(self.allocations):
            raise ValueError('No se puede repetir una comisión en el mismo pago.')
        return self

    @field_validator('method')
    @classmethod
    def trim_method(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Indica el método de pago.')
        return value


class RefundInput(InputModel):
    idempotency_key: UUID
    allocation_id: UUID
    amount: PositiveMoney
    method: str = Field(min_length=1, max_length=80)
    cash_destination: CashSource
    reason: str = Field(min_length=1, max_length=500)

    @field_validator('method', 'reason')
    @classmethod
    def trim_required(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Este campo no puede estar vacío.')
        return value


class CategoryInput(InputModel):
    name: str = Field(min_length=1, max_length=120)
    active: bool = True

    @field_validator('name')
    @classmethod
    def trim_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Indica un nombre.')
        return value


class ExpenseInput(InputModel):
    idempotency_key: UUID
    category_id: UUID
    concept: str = Field(min_length=1, max_length=200)
    amount: PositiveMoney
    method: str = Field(min_length=1, max_length=80)
    cash_source: CashSource
    business_date: date
    machine_id: UUID | None = None
    location_id: UUID | None = None
    run_id: UUID | None = None
    observations: str | None = Field(default=None, max_length=2000)

    @field_validator('concept', 'method')
    @classmethod
    def trim_required(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Este campo no puede estar vacío.')
        return value


class ReversalInput(InputModel):
    idempotency_key: UUID
    reason: str = Field(min_length=1, max_length=500)

    @field_validator('reason')
    @classmethod
    def trim_reason(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Indica el motivo de la anulación.')
        return value


class ClosureInput(InputModel):
    idempotency_key: UUID
    business_date: date
    counted_cash: Money
    preview_hash: str = Field(min_length=64, max_length=64)
    observations: str | None = Field(default=None, max_length=2000)


def _lock_org(db, org_id):
    return db.scalar(select(Organization).where(Organization.id == org_id).with_for_update().execution_options(populate_existing=True))


def _today(org, now):
    return now.astimezone(ZoneInfo(org.timezone)).date()


def _assert_open(db, org, user_id, business_date, now):
    if business_date > _today(org, now):
        raise HTTPException(status_code=422, detail='La fecha no puede ser futura.')
    closed = db.scalar(select(DailyClosure.id).where(
        DailyClosure.organization_id == org.id,
        DailyClosure.user_id == user_id,
        DailyClosure.business_date == business_date,
    ))
    if closed:
        raise HTTPException(status_code=409, detail='La jornada ya está cerrada; registra un ajuste en una jornada abierta.')


def _fingerprint(data, extra=None):
    payload = {'data': data.model_dump(mode='json', exclude={'idempotency_key'}), 'target': extra}
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def _existing(db, model, org_id, key, fingerprint):
    item = db.scalar(select(model).where(model.organization_id == org_id, model.idempotency_key == key))
    if item and item.request_hash != fingerprint:
        raise HTTPException(status_code=409, detail='La clave de idempotencia ya se usó con otros datos.')
    return item


def _commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail='La operación entra en conflicto con datos existentes.')


def _cash(value):
    return str(value.quantize(CENT))


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _commission_paid(db, org_id, commission_id):
    allocations = db.scalars(select(PaymentAllocation).where(
        PaymentAllocation.organization_id == org_id, PaymentAllocation.commission_id == commission_id,
    )).all()
    ids = [item.id for item in allocations]
    refunds = db.scalar(select(func.coalesce(func.sum(CommissionRefund.amount), 0)).where(
        CommissionRefund.organization_id == org_id, CommissionRefund.allocation_id.in_(ids),
    )) if ids else ZERO
    return sum((item.amount for item in allocations), ZERO) - Decimal(refunds)


def _commission_status(db, item):
    cancelled = db.scalar(select(FinancialReversal.id).where(
        FinancialReversal.organization_id == item.organization_id,
        FinancialReversal.collection_id == item.collection_id,
    )) is not None
    paid = _commission_paid(db, item.organization_id, item.id)
    balance = ZERO if cancelled else item.amount - paid
    status = 'cancelled' if cancelled else 'zero' if item.amount == 0 else 'paid' if balance == 0 else 'partial' if paid > 0 else 'pending'
    return paid, balance, status


def _serialize_collection(item, commission, paid, balance, status):
    return {
        'id': item.id, 'machine_id': item.machine_id, 'location_id': item.location_id,
        'assignment_id': item.assignment_id, 'visit_id': item.visit_id, 'user_id': item.user_id,
        'machine_type_id': item.machine_type_id, 'zone_id': item.zone_id,
        'machine_code': item.machine_code, 'machine_type_name': item.machine_type_name,
        'location_code': item.location_code, 'location_name': item.location_name,
        'location_address': item.location_address, 'zone_name': item.zone_name,
        'latitude': item.latitude, 'longitude': item.longitude,
        'amount': _cash(item.amount), 'commission_percent': str(item.commission_percent),
        'commission_amount': _cash(item.commission_amount), 'company_amount': _cash(item.company_amount),
        'commission_id': commission.id, 'commission_status': status,
        'commission_paid': _cash(paid), 'commission_balance': _cash(balance),
        'observations': item.observations, 'occurred_at': _utc(item.occurred_at),
        'business_date': item.business_date, 'timezone': item.timezone,
    }


def _collection_dicts(db, items):
    if not items:
        return []
    org_id = items[0].organization_id
    collection_ids = [item.id for item in items]
    commissions = db.scalars(select(Commission).where(
        Commission.organization_id == org_id, Commission.collection_id.in_(collection_ids),
    )).all()
    by_collection = {item.collection_id: item for item in commissions}
    commission_ids = [item.id for item in commissions]
    allocated = dict(db.execute(select(PaymentAllocation.commission_id, func.sum(PaymentAllocation.amount)).where(
        PaymentAllocation.organization_id == org_id, PaymentAllocation.commission_id.in_(commission_ids),
    ).group_by(PaymentAllocation.commission_id)).all())
    refunds = dict(db.execute(select(PaymentAllocation.commission_id, func.sum(CommissionRefund.amount)).join(
        PaymentAllocation, (PaymentAllocation.id == CommissionRefund.allocation_id) &
        (PaymentAllocation.organization_id == CommissionRefund.organization_id),
    ).where(CommissionRefund.organization_id == org_id, PaymentAllocation.commission_id.in_(commission_ids),
    ).group_by(PaymentAllocation.commission_id)).all())
    cancelled = set(db.scalars(select(FinancialReversal.collection_id).where(
        FinancialReversal.organization_id == org_id, FinancialReversal.collection_id.in_(collection_ids),
    )).all())
    result = []
    for item in items:
        commission = by_collection[item.id]
        paid = Decimal(allocated.get(commission.id, ZERO)) - Decimal(refunds.get(commission.id, ZERO))
        is_cancelled = item.id in cancelled
        balance = ZERO if is_cancelled else commission.amount - paid
        status = 'cancelled' if is_cancelled else 'zero' if commission.amount == 0 else 'paid' if balance == 0 else 'partial' if paid > 0 else 'pending'
        result.append(_serialize_collection(item, commission, paid, balance, status))
    return result


def _collection_dict(db, item):
    return _collection_dicts(db, [item])[0]


def _create_collection(db, org, user, data, now):
    fingerprint = _fingerprint(data, str(user.id))
    existing = _existing(db, Collection, org.id, data.idempotency_key, fingerprint)
    if existing:
        return existing
    _assert_open(db, org, user.id, _today(org, now), now)
    if data.visit_id:
        visit = _find(db, Visit, data.visit_id, org.id)
        run = _find(db, RouteRun, visit.run_id, org.id, for_update=True)
        visit = _find(db, Visit, data.visit_id, org.id, for_update=True)
        if run.status != 'in_progress' or visit.status not in ('pending', 'visited') or visit.location_id != data.location_id:
            raise HTTPException(status_code=422, detail='La visita debe corresponder al establecimiento y estar abierta, pendiente o visitada.')
    machine = _find(db, Machine, data.machine_id, org.id, for_update=True)
    location = _find(db, Location, data.location_id, org.id, for_update=True)
    assignment = db.scalar(select(MachineAssignment).where(
        MachineAssignment.organization_id == org.id, MachineAssignment.machine_id == machine.id,
        MachineAssignment.location_id == location.id, MachineAssignment.ended_at.is_(None),
    ))
    if not machine.active or not location.active or assignment is None:
        raise HTTPException(status_code=422, detail='La máquina debe estar activa y asignada al establecimiento activo.')
    machine_type = _find(db, MachineType, machine.machine_type_id, org.id)
    zone = _find(db, Zone, location.zone_id, org.id) if location.zone_id else None
    amount = data.amount.quantize(CENT)
    commission_amount = (amount * location.commission_percent / Decimal('100')).quantize(CENT, rounding=ROUND_HALF_UP)
    item = Collection(
        id=uuid4(), organization_id=org.id, user_id=user.id, machine_id=machine.id, location_id=location.id,
        assignment_id=assignment.id, visit_id=data.visit_id, machine_code=machine.code,
        machine_type_id=machine.machine_type_id, zone_id=location.zone_id,
        machine_type_name=machine_type.name, location_code=location.code, location_name=location.name,
        location_address=location.address, zone_name=zone.name if zone else None,
        latitude=location.latitude, longitude=location.longitude,
        amount=amount, commission_percent=location.commission_percent, commission_amount=commission_amount,
        company_amount=amount - commission_amount, observations=data.observations,
        occurred_at=now, business_date=_today(org, now), timezone=org.timezone,
        idempotency_key=data.idempotency_key, request_hash=fingerprint,
    )
    db.add(item)
    db.add(Commission(id=uuid4(), organization_id=org.id, collection_id=item.id, amount=commission_amount))
    db.flush()
    return item


@router.post('/collections', status_code=201)
def create_collection(data: CollectionInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    item = _create_collection(db, org, user, data, datetime.now(timezone.utc))
    _commit(db)
    return _collection_dict(db, item)


@router.post('/collections/batch', status_code=201)
def create_collection_batch(data: CollectionBatchInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    now = datetime.now(timezone.utc)
    items = [_create_collection(db, org, user, item, now) for item in data.items]
    _commit(db)
    return {'items': _collection_dicts(db, items)}


@router.get('/visits/{visit_id}/machines')
def visit_machines(visit_id: UUID, identity: Identity, db: Db):
    org = identity[1]
    visit = _find(db, Visit, visit_id, org.id)
    run = _find(db, RouteRun, visit.run_id, org.id)
    rows = db.execute(select(Machine, MachineType).join(
        MachineAssignment, (MachineAssignment.machine_id == Machine.id) & (MachineAssignment.organization_id == Machine.organization_id),
    ).join(MachineType, (MachineType.id == Machine.machine_type_id) & (MachineType.organization_id == Machine.organization_id)).where(
        Machine.organization_id == org.id, Machine.active.is_(True),
        MachineAssignment.location_id == visit.location_id, MachineAssignment.ended_at.is_(None),
    ).order_by(Machine.code)).all()
    machine_ids = [machine.id for machine, _ in rows]
    cancelled = select(FinancialReversal.collection_id).where(
        FinancialReversal.organization_id == org.id, FinancialReversal.collection_id.is_not(None),
    )
    rank = func.row_number().over(partition_by=Collection.machine_id, order_by=(Collection.occurred_at.desc(), Collection.id.desc()))
    latest = select(Collection.id.label('collection_id'), rank.label('position')).where(
        Collection.organization_id == org.id, Collection.machine_id.in_(machine_ids), Collection.id.not_in(cancelled),
    ).subquery()
    last_cuts = {item.machine_id: item for item in db.scalars(select(Collection).join(
        latest, latest.c.collection_id == Collection.id,
    ).where(latest.c.position == 1)).all()}
    reviewed = set(db.scalars(select(VisitMachineReview.machine_id).where(
        VisitMachineReview.organization_id == org.id, VisitMachineReview.visit_id == visit.id,
        VisitMachineReview.machine_id.in_(machine_ids),
    )).all())
    cut_machines = set(db.scalars(select(Collection.machine_id).where(
        Collection.organization_id == org.id, Collection.visit_id == visit.id,
        Collection.machine_id.in_(machine_ids), Collection.id.not_in(cancelled),
    )).all())
    return {'visit_id': visit.id, 'location_id': visit.location_id,
            'editable': run.status == 'in_progress' and visit.status in ('pending', 'visited'),
            'items': [{'machine_id': machine.id, 'code': machine.code, 'type': kind.name,
                       'operational_status': machine.operational_status,
                       'state': 'collected' if machine.id in cut_machines else 'reviewed' if machine.id in reviewed else 'pending',
                       'last_collection': {'amount': _cash(last_cuts[machine.id].amount),
                                           'occurred_at': _utc(last_cuts[machine.id].occurred_at)}
                       if machine.id in last_cuts else None}
                      for machine, kind in rows]}


@router.post('/visits/{visit_id}/reviews', status_code=201)
def review_visit_machine(visit_id: UUID, data: ReviewInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    visit = _find(db, Visit, visit_id, org.id)
    run = _find(db, RouteRun, visit.run_id, org.id, for_update=True)
    visit = _find(db, Visit, visit_id, org.id, for_update=True)
    if run.status != 'in_progress' or visit.status not in ('pending', 'visited'):
        raise HTTPException(status_code=409, detail='La visita no está disponible para revisión.')
    machine = _find(db, Machine, data.machine_id, org.id, for_update=True)
    assignment = db.scalar(select(MachineAssignment.id).where(
        MachineAssignment.organization_id == org.id, MachineAssignment.machine_id == machine.id,
        MachineAssignment.location_id == visit.location_id, MachineAssignment.ended_at.is_(None),
    ))
    if not machine.active or assignment is None:
        raise HTTPException(status_code=422, detail='La máquina no está activa y asignada a este establecimiento.')
    item = db.scalar(select(VisitMachineReview).where(
        VisitMachineReview.organization_id == org.id, VisitMachineReview.visit_id == visit.id,
        VisitMachineReview.machine_id == machine.id,
    ))
    if item is None:
        item = VisitMachineReview(id=uuid4(), organization_id=org.id, visit_id=visit.id,
                                  machine_id=machine.id, user_id=user.id, machine_code=machine.code,
                                  reviewed_at=datetime.now(timezone.utc))
        db.add(item)
        _commit(db)
    return {'id': item.id, 'visit_id': visit.id, 'machine_id': machine.id, 'reviewed_at': _utc(item.reviewed_at)}


@router.post('/payments', status_code=201)
def create_payment(data: PaymentInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    fingerprint = _fingerprint(data, str(user.id))
    existing = _existing(db, CommissionPayment, org.id, data.idempotency_key, fingerprint)
    if existing:
        return _payment_dict(db, existing)
    now = datetime.now(timezone.utc)
    _assert_open(db, org, user.id, _today(org, now), now)
    allocations = []
    for allocation in sorted(data.allocations, key=lambda item: str(item.commission_id)):
        commission = _find(db, Commission, allocation.commission_id, org.id, for_update=True)
        _, balance, status = _commission_status(db, commission)
        if status == 'cancelled' or allocation.amount > balance:
            raise HTTPException(status_code=422, detail='El pago excede el saldo pendiente o la comisión está anulada.')
        allocations.append((commission, allocation.amount.quantize(CENT)))
    total = sum((amount for _, amount in allocations), ZERO)
    if total > Decimal('999999999999.99'):
        raise HTTPException(status_code=422, detail='El importe total excede el máximo permitido.')
    payment = CommissionPayment(
        id=uuid4(), organization_id=org.id, user_id=user.id, amount=total, method=data.method,
        cash_source=data.cash_source, observations=data.observations, occurred_at=now,
        business_date=_today(org, now), timezone=org.timezone,
        idempotency_key=data.idempotency_key, request_hash=fingerprint,
    )
    db.add(payment)
    db.add_all([PaymentAllocation(id=uuid4(), organization_id=org.id, payment_id=payment.id,
                                  commission_id=commission.id, amount=amount)
                for commission, amount in allocations])
    _commit(db)
    return _payment_dict(db, payment)


def _payment_dict(db, payment):
    allocations = db.execute(select(PaymentAllocation, Collection).join(
        Commission, (Commission.id == PaymentAllocation.commission_id) &
        (Commission.organization_id == PaymentAllocation.organization_id),
    ).join(Collection, (Collection.id == Commission.collection_id) &
           (Collection.organization_id == Commission.organization_id)).where(
        PaymentAllocation.organization_id == payment.organization_id, PaymentAllocation.payment_id == payment.id,
    ).order_by(PaymentAllocation.id)).all()
    allocation_ids = [item.id for item, _ in allocations]
    refund_totals = dict(db.execute(select(CommissionRefund.allocation_id, func.sum(CommissionRefund.amount)).where(
        CommissionRefund.organization_id == payment.organization_id, CommissionRefund.allocation_id.in_(allocation_ids),
    ).group_by(CommissionRefund.allocation_id)).all()) if allocation_ids else {}
    return {'id': payment.id, 'amount': _cash(payment.amount), 'method': payment.method,
            'cash_source': payment.cash_source, 'observations': payment.observations,
            'occurred_at': _utc(payment.occurred_at), 'business_date': payment.business_date,
            'user_id': payment.user_id, 'allocations': [
                {'id': item.id, 'commission_id': item.commission_id, 'amount': _cash(item.amount),
                 'refunded': _cash(Decimal(refund_totals.get(item.id, ZERO))),
                 'refundable': _cash(item.amount - Decimal(refund_totals.get(item.id, ZERO))),
                 'machine_code': collection.machine_code, 'location_name': collection.location_name}
                for item, collection in allocations
            ]}


@router.post('/refunds', status_code=201)
def create_refund(data: RefundInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    fingerprint = _fingerprint(data, str(user.id))
    existing = _existing(db, CommissionRefund, org.id, data.idempotency_key, fingerprint)
    if existing:
        return _refund_dict(existing)
    now = datetime.now(timezone.utc)
    _assert_open(db, org, user.id, _today(org, now), now)
    allocation = _find(db, PaymentAllocation, data.allocation_id, org.id, for_update=True)
    refunded = db.scalar(select(func.coalesce(func.sum(CommissionRefund.amount), 0)).where(
        CommissionRefund.organization_id == org.id, CommissionRefund.allocation_id == allocation.id,
    ))
    if data.amount > allocation.amount - Decimal(refunded):
        raise HTTPException(status_code=422, detail='El reembolso excede lo pagado en esta asignación.')
    refund = CommissionRefund(
        id=uuid4(), organization_id=org.id, allocation_id=allocation.id, user_id=user.id,
        amount=data.amount.quantize(CENT), method=data.method, cash_destination=data.cash_destination,
        reason=data.reason, occurred_at=now, business_date=_today(org, now), timezone=org.timezone,
        idempotency_key=data.idempotency_key, request_hash=fingerprint,
    )
    db.add(refund)
    _commit(db)
    return _refund_dict(refund)


def _refund_dict(item):
    return {'id': item.id, 'allocation_id': item.allocation_id, 'amount': _cash(item.amount),
            'method': item.method, 'cash_destination': item.cash_destination, 'reason': item.reason,
            'occurred_at': _utc(item.occurred_at), 'business_date': item.business_date, 'user_id': item.user_id}


@router.get('/expense-categories')
def list_categories(identity: Identity, db: Db, active: Literal['true', 'false', 'all'] = 'true'):
    statement = select(ExpenseCategory).where(ExpenseCategory.organization_id == identity[1].id)
    if active != 'all':
        statement = statement.where(ExpenseCategory.active.is_(active == 'true'))
    return {'items': [{'id': item.id, 'name': item.name, 'active': item.active}
                      for item in db.scalars(statement.order_by(ExpenseCategory.name)).all()]}


@router.post('/expense-categories', status_code=201)
def create_category(data: CategoryInput, identity: Identity, db: Db):
    org = _lock_org(db, identity[1].id)
    item = ExpenseCategory(organization_id=org.id, name=data.name, active=data.active)
    db.add(item)
    _commit(db)
    return {'id': item.id, 'name': item.name, 'active': item.active}


@router.put('/expense-categories/{item_id}')
def update_category(item_id: UUID, data: CategoryInput, identity: Identity, db: Db):
    org = _lock_org(db, identity[1].id)
    item = _find(db, ExpenseCategory, item_id, org.id, for_update=True)
    item.name, item.active = data.name, data.active
    _commit(db)
    return {'id': item.id, 'name': item.name, 'active': item.active}


@router.post('/expenses', status_code=201)
def create_expense(data: ExpenseInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    fingerprint = _fingerprint(data, str(user.id))
    existing = _existing(db, Expense, org.id, data.idempotency_key, fingerprint)
    if existing:
        return _expense_dict(db, existing)
    now = datetime.now(timezone.utc)
    _assert_open(db, org, user.id, data.business_date, now)
    category = _find(db, ExpenseCategory, data.category_id, org.id, for_update=True)
    if not category.active:
        raise HTTPException(status_code=422, detail='La categoría está inactiva.')
    machine = _find(db, Machine, data.machine_id, org.id, for_update=True) if data.machine_id else None
    location = _find(db, Location, data.location_id, org.id, for_update=True) if data.location_id else None
    if data.run_id:
        _find(db, RouteRun, data.run_id, org.id)
    item = Expense(
        id=uuid4(), organization_id=org.id, user_id=user.id, category_id=category.id,
        category_name=category.name, concept=data.concept, amount=data.amount.quantize(CENT),
        method=data.method, cash_source=data.cash_source, machine_id=data.machine_id,
        location_id=data.location_id, run_id=data.run_id, observations=data.observations,
        machine_type_id=machine.machine_type_id if machine else None, zone_id=location.zone_id if location else None,
        occurred_at=now, business_date=data.business_date, timezone=org.timezone,
        idempotency_key=data.idempotency_key, request_hash=fingerprint,
    )
    db.add(item)
    _commit(db)
    return _expense_dict(db, item)


def _expense_dict(db, item):
    cancelled = db.scalar(select(FinancialReversal.id).where(
        FinancialReversal.organization_id == item.organization_id, FinancialReversal.expense_id == item.id,
    )) is not None
    return {'id': item.id, 'user_id': item.user_id, 'category_id': item.category_id,
            'category_name': item.category_name, 'concept': item.concept, 'amount': _cash(item.amount),
            'method': item.method, 'cash_source': item.cash_source, 'machine_id': item.machine_id,
            'location_id': item.location_id, 'run_id': item.run_id, 'observations': item.observations,
            'machine_type_id': item.machine_type_id, 'zone_id': item.zone_id,
            'occurred_at': _utc(item.occurred_at), 'business_date': item.business_date,
            'timezone': item.timezone, 'status': 'cancelled' if cancelled else 'recorded'}


@router.post('/{kind}/{item_id}/reverse', status_code=201)
def reverse_operation(kind: Literal['collections', 'expenses'], item_id: UUID, data: ReversalInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    fingerprint = _fingerprint(data, f'{user.id}:{kind}:{item_id}')
    existing = _existing(db, FinancialReversal, org.id, data.idempotency_key, fingerprint)
    if existing:
        return _reversal_dict(existing)
    now = datetime.now(timezone.utc)
    _assert_open(db, org, user.id, _today(org, now), now)
    model = Collection if kind == 'collections' else Expense
    item = _find(db, model, item_id, org.id, for_update=True)
    reversed_column = FinancialReversal.collection_id if kind == 'collections' else FinancialReversal.expense_id
    if db.scalar(select(FinancialReversal.id).where(
        FinancialReversal.organization_id == org.id, reversed_column == item.id,
    )):
        raise HTTPException(status_code=409, detail='La operación ya está anulada.')
    if kind == 'collections':
        commission = db.scalar(select(Commission).where(
            Commission.organization_id == org.id, Commission.collection_id == item.id,
        ).with_for_update())
        if _commission_paid(db, org.id, commission.id) != ZERO:
            raise HTTPException(status_code=409, detail='Registra el reembolso de los pagos de comisión antes de anular el corte.')
    reversal = FinancialReversal(
        id=uuid4(), organization_id=org.id, user_id=user.id,
        collection_id=item.id if kind == 'collections' else None,
        expense_id=item.id if kind == 'expenses' else None,
        reason=data.reason, occurred_at=now, business_date=_today(org, now),
        timezone=org.timezone, idempotency_key=data.idempotency_key, request_hash=fingerprint,
    )
    db.add(reversal)
    _commit(db)
    return _reversal_dict(reversal)


def _reversal_dict(item):
    return {'id': item.id, 'collection_id': item.collection_id, 'expense_id': item.expense_id,
            'user_id': item.user_id, 'reason': item.reason, 'occurred_at': _utc(item.occurred_at),
            'business_date': item.business_date, 'timezone': item.timezone}


def _page(db, statement, model, limit, offset, serialize, batch=False):
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    items = db.scalars(statement.order_by(model.occurred_at.desc(), model.id.desc()).offset(offset).limit(limit)).all()
    return {'items': serialize(items) if batch else [serialize(item) for item in items],
            'total': total, 'limit': limit, 'offset': offset}


@router.get('/collections')
def list_collections(
    identity: Identity, db: Db, date_from: date | None = None, date_to: date | None = None,
    location_id: UUID | None = None, machine_id: UUID | None = None, user_id: UUID | None = None,
    visit_id: UUID | None = None, machine_type_id: UUID | None = None, zone_id: UUID | None = None,
    route_id: UUID | None = None, status: Literal['recorded', 'cancelled'] | None = None, search: str | None = None,
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    statement = select(Collection).where(Collection.organization_id == identity[1].id)
    if date_from:
        statement = statement.where(Collection.business_date >= date_from)
    if date_to:
        statement = statement.where(Collection.business_date <= date_to)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    for column, value in ((Collection.location_id, location_id), (Collection.machine_id, machine_id),
                          (Collection.user_id, user_id), (Collection.visit_id, visit_id)):
        if value is not None:
            statement = statement.where(column == value)
    if machine_type_id:
        statement = statement.where(Collection.machine_type_id == machine_type_id)
    if zone_id:
        statement = statement.where(Collection.zone_id == zone_id)
    if route_id:
        statement = statement.where(Collection.visit_id.in_(select(Visit.id).join(
            RouteRun, (RouteRun.id == Visit.run_id) & (RouteRun.organization_id == Visit.organization_id),
        ).where(Visit.organization_id == identity[1].id, RouteRun.route_id == route_id)))
    if status:
        reversal = select(FinancialReversal.id).where(
            FinancialReversal.organization_id == Collection.organization_id,
            FinancialReversal.collection_id == Collection.id,
        ).exists()
        statement = statement.where(reversal if status == 'cancelled' else ~reversal)
    if search and search.strip():
        term = f'%{search.strip()}%'
        statement = statement.where(Collection.machine_code.ilike(term) | Collection.location_name.ilike(term) | Collection.location_code.ilike(term))
    return _page(db, statement, Collection, limit, offset, lambda items: _collection_dicts(db, items), batch=True)


@router.get('/commissions')
def list_commissions(
    identity: Identity, db: Db, date_from: date | None = None, date_to: date | None = None,
    location_id: UUID | None = None, machine_id: UUID | None = None, machine_type_id: UUID | None = None,
    zone_id: UUID | None = None, route_id: UUID | None = None, user_id: UUID | None = None, search: str | None = None,
    status: Literal['pending', 'partial', 'paid', 'cancelled', 'zero'] | None = None,
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    statement = select(Collection).where(Collection.organization_id == identity[1].id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    if date_from:
        statement = statement.where(Collection.business_date >= date_from)
    if date_to:
        statement = statement.where(Collection.business_date <= date_to)
    if location_id:
        statement = statement.where(Collection.location_id == location_id)
    if machine_id:
        statement = statement.where(Collection.machine_id == machine_id)
    for column, value in ((Collection.machine_type_id, machine_type_id), (Collection.zone_id, zone_id), (Collection.user_id, user_id)):
        if value is not None:
            statement = statement.where(column == value)
    if route_id:
        statement = statement.where(Collection.visit_id.in_(select(Visit.id).join(
            RouteRun, (RouteRun.id == Visit.run_id) & (RouteRun.organization_id == Visit.organization_id),
        ).where(Visit.organization_id == identity[1].id, RouteRun.route_id == route_id)))
    if search and search.strip():
        term = f'%{search.strip()}%'
        statement = statement.where(Collection.machine_code.ilike(term) | Collection.location_name.ilike(term) | Collection.location_code.ilike(term))
    if status:
        cancelled = select(FinancialReversal.id).where(
            FinancialReversal.organization_id == Collection.organization_id,
            FinancialReversal.collection_id == Collection.id,
        ).exists()
        allocated = select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).join(
            Commission, (Commission.id == PaymentAllocation.commission_id) &
            (Commission.organization_id == PaymentAllocation.organization_id),
        ).where(Commission.organization_id == Collection.organization_id, Commission.collection_id == Collection.id).scalar_subquery()
        returned = select(func.coalesce(func.sum(CommissionRefund.amount), 0)).join(
            PaymentAllocation, (PaymentAllocation.id == CommissionRefund.allocation_id) &
            (PaymentAllocation.organization_id == CommissionRefund.organization_id),
        ).join(Commission, (Commission.id == PaymentAllocation.commission_id) &
               (Commission.organization_id == PaymentAllocation.organization_id)).where(
            Commission.organization_id == Collection.organization_id, Commission.collection_id == Collection.id,
        ).scalar_subquery()
        paid = func.round(allocated - returned, 2)
        balance = func.round(Collection.commission_amount - paid, 2)
        if status == 'cancelled':
            statement = statement.where(cancelled)
        elif status == 'zero':
            statement = statement.where(~cancelled, Collection.commission_amount == 0)
        elif status == 'paid':
            statement = statement.where(~cancelled, Collection.commission_amount > 0, balance == 0)
        elif status == 'partial':
            statement = statement.where(~cancelled, balance > 0, paid > 0)
        else:
            statement = statement.where(~cancelled, Collection.commission_amount > 0, balance > 0, paid == 0)
    return _page(db, statement, Collection, limit, offset, lambda items: _collection_dicts(db, items), batch=True)


@router.get('/payments')
def list_payments(identity: Identity, db: Db, date_from: date | None = None, date_to: date | None = None,
                  user_id: UUID | None = None, location_id: UUID | None = None, machine_id: UUID | None = None,
                  machine_type_id: UUID | None = None, zone_id: UUID | None = None, route_id: UUID | None = None,
                  search: str | None = None, limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    statement = select(CommissionPayment).where(CommissionPayment.organization_id == identity[1].id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    if date_from:
        statement = statement.where(CommissionPayment.business_date >= date_from)
    if date_to:
        statement = statement.where(CommissionPayment.business_date <= date_to)
    if user_id:
        statement = statement.where(CommissionPayment.user_id == user_id)
    if any((location_id, machine_id, machine_type_id, zone_id, route_id, search)):
        related = select(PaymentAllocation.payment_id).join(
            Commission, (Commission.id == PaymentAllocation.commission_id) & (Commission.organization_id == PaymentAllocation.organization_id),
        ).join(Collection, (Collection.id == Commission.collection_id) & (Collection.organization_id == Commission.organization_id)).where(
            PaymentAllocation.organization_id == identity[1].id,
        )
        for column, value in ((Collection.location_id, location_id), (Collection.machine_id, machine_id),
                              (Collection.machine_type_id, machine_type_id), (Collection.zone_id, zone_id)):
            if value is not None:
                related = related.where(column == value)
        if route_id:
            related = related.where(Collection.visit_id.in_(select(Visit.id).join(
                RouteRun, (RouteRun.id == Visit.run_id) & (RouteRun.organization_id == Visit.organization_id),
            ).where(Visit.organization_id == identity[1].id, RouteRun.route_id == route_id)))
        if search and search.strip():
            term = f'%{search.strip()}%'
            related = related.where(Collection.machine_code.ilike(term) | Collection.location_name.ilike(term) | Collection.location_code.ilike(term))
        statement = statement.where(CommissionPayment.id.in_(related))
    return _page(db, statement, CommissionPayment, limit, offset, lambda item: _payment_dict(db, item))


@router.get('/refunds')
def list_refunds(identity: Identity, db: Db, date_from: date | None = None, date_to: date | None = None,
                 user_id: UUID | None = None, location_id: UUID | None = None, machine_id: UUID | None = None,
                 machine_type_id: UUID | None = None, zone_id: UUID | None = None, route_id: UUID | None = None,
                 search: str | None = None, limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    statement = select(CommissionRefund).where(CommissionRefund.organization_id == identity[1].id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    if date_from:
        statement = statement.where(CommissionRefund.business_date >= date_from)
    if date_to:
        statement = statement.where(CommissionRefund.business_date <= date_to)
    if user_id:
        statement = statement.where(CommissionRefund.user_id == user_id)
    if any((location_id, machine_id, machine_type_id, zone_id, route_id, search)):
        statement = statement.join(PaymentAllocation, (PaymentAllocation.id == CommissionRefund.allocation_id) &
                                   (PaymentAllocation.organization_id == CommissionRefund.organization_id)).join(
            Commission, (Commission.id == PaymentAllocation.commission_id) &
            (Commission.organization_id == PaymentAllocation.organization_id)).join(
            Collection, (Collection.id == Commission.collection_id) & (Collection.organization_id == Commission.organization_id))
        for column, value in ((Collection.location_id, location_id), (Collection.machine_id, machine_id),
                              (Collection.machine_type_id, machine_type_id), (Collection.zone_id, zone_id)):
            if value is not None:
                statement = statement.where(column == value)
        if route_id:
            statement = statement.where(Collection.visit_id.in_(select(Visit.id).join(
                RouteRun, (RouteRun.id == Visit.run_id) & (RouteRun.organization_id == Visit.organization_id),
            ).where(Visit.organization_id == identity[1].id, RouteRun.route_id == route_id)))
        if search and search.strip():
            term = f'%{search.strip()}%'
            statement = statement.where(Collection.machine_code.ilike(term) | Collection.location_name.ilike(term) | Collection.location_code.ilike(term))
    return _page(db, statement, CommissionRefund, limit, offset, _refund_dict)


@router.get('/expenses')
def list_expenses(
    identity: Identity, db: Db, date_from: date | None = None, date_to: date | None = None,
    category_id: UUID | None = None, user_id: UUID | None = None, location_id: UUID | None = None,
    machine_id: UUID | None = None, machine_type_id: UUID | None = None, zone_id: UUID | None = None,
    run_id: UUID | None = None, route_id: UUID | None = None, status: Literal['recorded', 'cancelled'] | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    statement = select(Expense).where(Expense.organization_id == identity[1].id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    if date_from:
        statement = statement.where(Expense.business_date >= date_from)
    if date_to:
        statement = statement.where(Expense.business_date <= date_to)
    for column, value in ((Expense.category_id, category_id), (Expense.user_id, user_id),
                          (Expense.location_id, location_id), (Expense.machine_id, machine_id), (Expense.run_id, run_id)):
        if value is not None:
            statement = statement.where(column == value)
    if machine_type_id:
        statement = statement.where(Expense.machine_type_id == machine_type_id)
    if zone_id:
        statement = statement.where(Expense.zone_id == zone_id)
    if route_id:
        statement = statement.where(Expense.run_id.in_(select(RouteRun.id).where(
            RouteRun.organization_id == identity[1].id, RouteRun.route_id == route_id)))
    if status:
        reversal = select(FinancialReversal.id).where(
            FinancialReversal.organization_id == Expense.organization_id,
            FinancialReversal.expense_id == Expense.id,
        ).exists()
        statement = statement.where(reversal if status == 'cancelled' else ~reversal)
    if search and search.strip():
        statement = statement.where(Expense.concept.ilike(f'%{search.strip()}%'))
    return _page(db, statement, Expense, limit, offset, lambda item: _expense_dict(db, item))


@router.get('/reversals')
def list_reversals(identity: Identity, db: Db, date_from: date | None = None, date_to: date | None = None,
                   user_id: UUID | None = None, location_id: UUID | None = None, machine_id: UUID | None = None,
                   machine_type_id: UUID | None = None, zone_id: UUID | None = None, route_id: UUID | None = None,
                   search: str | None = None, limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    statement = select(FinancialReversal).where(FinancialReversal.organization_id == identity[1].id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    if date_from:
        statement = statement.where(FinancialReversal.business_date >= date_from)
    if date_to:
        statement = statement.where(FinancialReversal.business_date <= date_to)
    if user_id:
        statement = statement.where(FinancialReversal.user_id == user_id)
    if any((location_id, machine_id, machine_type_id, zone_id, route_id, search)):
        statement = statement.outerjoin(Collection, (Collection.id == FinancialReversal.collection_id) &
                                        (Collection.organization_id == FinancialReversal.organization_id)).outerjoin(
            Expense, (Expense.id == FinancialReversal.expense_id) & (Expense.organization_id == FinancialReversal.organization_id))
        for cut_column, expense_column, value in (
            (Collection.location_id, Expense.location_id, location_id), (Collection.machine_id, Expense.machine_id, machine_id),
            (Collection.machine_type_id, Expense.machine_type_id, machine_type_id), (Collection.zone_id, Expense.zone_id, zone_id),
        ):
            if value is not None:
                statement = statement.where(or_(cut_column == value, expense_column == value))
        if route_id:
            runs = select(RouteRun.id).where(RouteRun.organization_id == identity[1].id, RouteRun.route_id == route_id)
            visits = select(Visit.id).where(Visit.organization_id == identity[1].id, Visit.run_id.in_(runs))
            statement = statement.where(or_(Collection.visit_id.in_(visits), Expense.run_id.in_(runs)))
        if search and search.strip():
            term = f'%{search.strip()}%'
            statement = statement.where(or_(Collection.machine_code.ilike(term), Collection.location_name.ilike(term),
                                            Collection.location_code.ilike(term), Expense.concept.ilike(term),
                                            FinancialReversal.reason.ilike(term)))
    return _page(db, statement, FinancialReversal, limit, offset, _reversal_dict)


def _day_items(db, model, org_id, user_id, business_date):
    link_column = {
        Collection: DailyClosureItem.collection_id, CommissionPayment: DailyClosureItem.payment_id,
        CommissionRefund: DailyClosureItem.refund_id, Expense: DailyClosureItem.expense_id,
        FinancialReversal: DailyClosureItem.reversal_id,
    }[model]
    already_closed = select(DailyClosureItem.id).where(
        DailyClosureItem.organization_id == org_id, link_column == model.id,
    ).exists()
    return db.scalars(select(model).where(
        model.organization_id == org_id, model.user_id == user_id, model.business_date == business_date,
        ~already_closed,
    ).order_by(model.id)).all()


def _closure_preview(db, org, user, business_date):
    collections = _day_items(db, Collection, org.id, user.id, business_date)
    payments = _day_items(db, CommissionPayment, org.id, user.id, business_date)
    refunds = _day_items(db, CommissionRefund, org.id, user.id, business_date)
    expenses = _day_items(db, Expense, org.id, user.id, business_date)
    reversals = _day_items(db, FinancialReversal, org.id, user.id, business_date)

    collected = sum((item.amount for item in collections), ZERO)
    generated = sum((item.commission_amount for item in collections), ZERO)
    spent = sum((item.amount for item in expenses), ZERO)
    cash_spent = sum((item.amount for item in expenses if item.cash_source == 'collected'), ZERO)
    payments_total = sum((item.amount for item in payments), ZERO)
    cash_paid = sum((item.amount for item in payments if item.cash_source == 'collected'), ZERO)
    refunded = sum((item.amount for item in refunds), ZERO)
    cash_refunded = sum((item.amount for item in refunds if item.cash_destination == 'collected'), ZERO)
    for reversal in reversals:
        if reversal.collection_id:
            item = _find(db, Collection, reversal.collection_id, org.id)
            collected -= item.amount
            generated -= item.commission_amount
        else:
            item = _find(db, Expense, reversal.expense_id, org.id)
            spent -= item.amount
            if item.cash_source == 'collected':
                cash_spent -= item.amount
    pending = ZERO
    active_machine_ids = set()
    for item in _collection_dicts(db, collections):
        pending += Decimal(item['commission_balance'])
        if item['commission_status'] != 'cancelled':
            active_machine_ids.add(str(item['machine_id']))
    start = datetime.combine(business_date, time.min, tzinfo=ZoneInfo(org.timezone)).astimezone(timezone.utc)
    end = datetime.combine(business_date + timedelta(days=1), time.min, tzinfo=ZoneInfo(org.timezone)).astimezone(timezone.utc)
    runs = db.scalars(select(RouteRun).where(
        RouteRun.organization_id == org.id, RouteRun.user_id == user.id,
        RouteRun.started_at >= start, RouteRun.started_at < end,
        ~select(DailyClosureItem.id).where(DailyClosureItem.organization_id == org.id, DailyClosureItem.run_id == RouteRun.id).exists(),
    ).order_by(RouteRun.id)).all()
    visits = db.scalars(select(Visit).where(
        Visit.organization_id == org.id, Visit.user_id == user.id, Visit.status == 'visited',
        Visit.visited_at >= start, Visit.visited_at < end,
        ~select(DailyClosureItem.id).where(DailyClosureItem.organization_id == org.id, DailyClosureItem.visit_id == Visit.id).exists(),
    ).order_by(Visit.id)).all()
    snapshot = {
        'business_date': business_date.isoformat(), 'timezone': org.timezone, 'user_name': user.name,
        'collections': [str(item.id) for item in collections],
        'payments': [str(item.id) for item in payments],
        'refunds': [str(item.id) for item in refunds],
        'expenses': [str(item.id) for item in expenses],
        'reversals': [str(item.id) for item in reversals],
        'runs': [{'id': str(item.id), 'route_code': item.route_code, 'route_name': item.route_name} for item in runs],
        'visits': [{'id': str(item.id), 'location_code': item.location_code, 'location_name': item.location_name} for item in visits],
        'machines_with_collections': len(active_machine_ids),
        'collected': _cash(collected), 'commissions_generated': _cash(generated),
        'commissions_paid': _cash(payments_total - refunded), 'commissions_pending': _cash(pending),
        'expenses_total': _cash(spent), 'expenses_collected_cash': _cash(cash_spent),
        'expected_cash': _cash(collected - cash_spent - cash_paid + cash_refunded),
        'company_amount': _cash(collected - generated),
        'operational_result': _cash(collected - generated - spent),
        'operation_details': jsonable_encoder({
            'collections': _collection_dicts(db, collections),
            'payments': [_payment_dict(db, item) for item in payments],
            'refunds': [_refund_dict(item) for item in refunds],
            'expenses': [_expense_dict(db, item) for item in expenses],
            'reversals': [_reversal_dict(item) for item in reversals],
        }),
    }
    return snapshot


def _preview_hash(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()


@router.get('/closures/preview')
def preview_closure(business_date: date, identity: Identity, db: Db):
    user, org = identity
    existing = db.scalar(select(DailyClosure).where(
        DailyClosure.organization_id == org.id, DailyClosure.user_id == user.id,
        DailyClosure.business_date == business_date,
    ))
    if existing:
        raise HTTPException(status_code=409, detail='Esta jornada ya está cerrada.')
    if business_date > _today(org, datetime.now(timezone.utc)):
        raise HTTPException(status_code=422, detail='La fecha no puede ser futura.')
    snapshot = _closure_preview(db, org, user, business_date)
    return {'snapshot': snapshot, 'preview_hash': _preview_hash(snapshot)}


@router.post('/closures', status_code=201)
def create_closure(data: ClosureInput, identity: Identity, db: Db):
    user, original_org = identity
    org = _lock_org(db, original_org.id)
    fingerprint = _fingerprint(data, str(user.id))
    existing = _existing(db, DailyClosure, org.id, data.idempotency_key, fingerprint)
    if existing:
        return _closure_dict(existing)
    now = datetime.now(timezone.utc)
    _assert_open(db, org, user.id, data.business_date, now)
    snapshot = _closure_preview(db, org, user, data.business_date)
    if _preview_hash(snapshot) != data.preview_hash:
        raise HTTPException(status_code=409, detail='Las operaciones cambiaron; revisa el resumen actualizado antes de confirmar.')
    counted = data.counted_cash.quantize(CENT)
    snapshot['counted_cash'] = _cash(counted)
    snapshot['cash_difference'] = _cash(counted - Decimal(snapshot['expected_cash']))
    closure = DailyClosure(
        id=uuid4(), organization_id=org.id, user_id=user.id, business_date=data.business_date,
        timezone=org.timezone, counted_cash=counted, observations=data.observations,
        snapshot=snapshot, closed_at=now, idempotency_key=data.idempotency_key, request_hash=fingerprint,
    )
    db.add(closure)
    for snapshot_key, column in (
        ('collections', 'collection_id'), ('payments', 'payment_id'), ('refunds', 'refund_id'),
        ('expenses', 'expense_id'), ('reversals', 'reversal_id'), ('runs', 'run_id'), ('visits', 'visit_id'),
    ):
        for value in snapshot[snapshot_key]:
            item_id = value['id'] if isinstance(value, dict) else value
            db.add(DailyClosureItem(organization_id=org.id, closure_id=closure.id, **{column: UUID(item_id)}))
    _commit(db)
    return _closure_dict(closure)


def _closure_dict(item):
    return {'id': item.id, 'user_id': item.user_id, 'business_date': item.business_date,
            'timezone': item.timezone, 'closed_at': _utc(item.closed_at),
            'observations': item.observations, 'snapshot': item.snapshot}


@router.get('/closures')
def list_closures(
    identity: Identity, db: Db, user_id: UUID | None = None, date_from: date | None = None, date_to: date | None = None,
    location_id: UUID | None = None, machine_id: UUID | None = None, machine_type_id: UUID | None = None,
    zone_id: UUID | None = None, route_id: UUID | None = None, search: str | None = None,
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    statement = select(DailyClosure).where(DailyClosure.organization_id == identity[1].id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail='El rango de fechas no es válido.')
    if user_id:
        statement = statement.where(DailyClosure.user_id == user_id)
    if date_from:
        statement = statement.where(DailyClosure.business_date >= date_from)
    if date_to:
        statement = statement.where(DailyClosure.business_date <= date_to)
    if any((location_id, machine_id, machine_type_id, zone_id, route_id)):
        linked_cuts = select(DailyClosureItem.closure_id).join(
            Collection, (Collection.id == DailyClosureItem.collection_id) &
            (Collection.organization_id == DailyClosureItem.organization_id),
        ).where(DailyClosureItem.organization_id == identity[1].id)
        for column, value in ((Collection.location_id, location_id), (Collection.machine_id, machine_id),
                              (Collection.machine_type_id, machine_type_id), (Collection.zone_id, zone_id)):
            if value is not None:
                linked_cuts = linked_cuts.where(column == value)
        if route_id:
            linked_cuts = linked_cuts.where(Collection.visit_id.in_(select(Visit.id).join(
                RouteRun, (RouteRun.id == Visit.run_id) & (RouteRun.organization_id == Visit.organization_id),
            ).where(Visit.organization_id == identity[1].id, RouteRun.route_id == route_id)))
        matches = [DailyClosure.id.in_(linked_cuts)]
        linked_expenses = select(DailyClosureItem.closure_id).join(
            Expense, (Expense.id == DailyClosureItem.expense_id) &
            (Expense.organization_id == DailyClosureItem.organization_id),
        ).where(DailyClosureItem.organization_id == identity[1].id)
        if location_id:
            linked_expenses = linked_expenses.where(Expense.location_id == location_id)
        if machine_id:
            linked_expenses = linked_expenses.where(Expense.machine_id == machine_id)
        if machine_type_id:
            linked_expenses = linked_expenses.where(Expense.machine_type_id == machine_type_id)
        if zone_id:
            linked_expenses = linked_expenses.where(Expense.zone_id == zone_id)
        if route_id:
            linked_expenses = linked_expenses.where(Expense.run_id.in_(select(RouteRun.id).where(
                RouteRun.organization_id == identity[1].id, RouteRun.route_id == route_id)))
        matches.append(DailyClosure.id.in_(linked_expenses))
        if not machine_id and not machine_type_id:
            linked_visits = select(DailyClosureItem.closure_id).join(
                Visit, (Visit.id == DailyClosureItem.visit_id) & (Visit.organization_id == DailyClosureItem.organization_id),
            ).where(DailyClosureItem.organization_id == identity[1].id)
            if location_id:
                linked_visits = linked_visits.where(Visit.location_id == location_id)
            if zone_id:
                linked_visits = linked_visits.where(Visit.location_id.in_(select(Location.id).where(
                    Location.organization_id == identity[1].id, Location.zone_id == zone_id)))
            if route_id:
                linked_visits = linked_visits.where(Visit.run_id.in_(select(RouteRun.id).where(
                    RouteRun.organization_id == identity[1].id, RouteRun.route_id == route_id)))
            matches.append(DailyClosure.id.in_(linked_visits))
        if route_id and not any((location_id, machine_id, machine_type_id, zone_id)):
            linked_runs = select(DailyClosureItem.closure_id).join(
                RouteRun, (RouteRun.id == DailyClosureItem.run_id) & (RouteRun.organization_id == DailyClosureItem.organization_id),
            ).where(DailyClosureItem.organization_id == identity[1].id, RouteRun.route_id == route_id)
            matches.append(DailyClosure.id.in_(linked_runs))
        statement = statement.where(or_(*matches))
    if search and search.strip():
        term = f'%{search.strip()}%'
        matching_cuts = select(DailyClosureItem.closure_id).join(
            Collection, (Collection.id == DailyClosureItem.collection_id) &
            (Collection.organization_id == DailyClosureItem.organization_id),
        ).where(DailyClosureItem.organization_id == identity[1].id,
                or_(Collection.machine_code.ilike(term), Collection.location_name.ilike(term), Collection.location_code.ilike(term)))
        statement = statement.where(or_(DailyClosure.id.in_(matching_cuts),
                                        DailyClosure.user_id.in_(select(User.id).where(
                                            User.organization_id == identity[1].id, User.name.ilike(term)))))
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    items = db.scalars(statement.order_by(DailyClosure.business_date.desc(), DailyClosure.id.desc()).offset(offset).limit(limit)).all()
    return {'items': [_closure_dict(item) for item in items], 'total': total, 'limit': limit, 'offset': offset}


@router.get('/users')
def list_users(identity: Identity, db: Db):
    users = db.scalars(select(User).where(User.organization_id == identity[1].id).order_by(User.name, User.id)).all()
    return {'items': [{'id': user.id, 'name': user.name} for user in users]}


@router.get('/lookups')
def financial_lookups(identity: Identity, db: Db):
    org_id = identity[1].id
    locations = db.scalars(select(Location).where(Location.organization_id == org_id).order_by(Location.code)).all()
    machines = db.scalars(select(Machine).where(Machine.organization_id == org_id).order_by(Machine.code)).all()
    zones = db.scalars(select(Zone).where(Zone.organization_id == org_id).order_by(Zone.name)).all()
    types = db.scalars(select(MachineType).where(MachineType.organization_id == org_id).order_by(MachineType.name)).all()
    routes = db.scalars(select(Route).where(Route.organization_id == org_id).order_by(Route.name)).all()
    return {
        'locations': [{'id': item.id, 'code': item.code, 'name': item.name, 'active': item.active} for item in locations],
        'machines': [{'id': item.id, 'code': item.code, 'active': item.active} for item in machines],
        'zones': [{'id': item.id, 'name': item.name, 'active': item.active} for item in zones],
        'machine_types': [{'id': item.id, 'name': item.name, 'active': item.active} for item in types],
        'routes': [{'id': item.id, 'name': item.name, 'active': item.active} for item in routes],
    }


def _sum(db, expression, *conditions):
    return Decimal(db.scalar(select(func.coalesce(func.sum(expression), 0)).where(*conditions)))


def financial_dashboard(db, user, org):
    today = _today(org, datetime.now(timezone.utc))
    month = today.replace(day=1)
    org_id = org.id

    def net_collection(field, start):
        created = _sum(db, field, Collection.organization_id == org_id,
                       Collection.business_date >= start, Collection.business_date <= today)
        reversed_amount = db.scalar(select(func.coalesce(func.sum(field), 0)).select_from(
            FinancialReversal,
        ).join(Collection, (Collection.id == FinancialReversal.collection_id) &
               (Collection.organization_id == FinancialReversal.organization_id)).where(
            FinancialReversal.organization_id == org_id, FinancialReversal.business_date >= start,
            FinancialReversal.business_date <= today,
        ))
        return created - Decimal(reversed_amount)

    expense_total = _sum(db, Expense.amount, Expense.organization_id == org_id, Expense.business_date == today)
    expense_reversed = db.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).select_from(
        FinancialReversal,
    ).join(Expense, (Expense.id == FinancialReversal.expense_id) &
           (Expense.organization_id == FinancialReversal.organization_id)).where(
        FinancialReversal.organization_id == org_id, FinancialReversal.business_date == today,
    ))
    expenses = expense_total - Decimal(expense_reversed)
    active = ~select(FinancialReversal.id).where(
        FinancialReversal.organization_id == Commission.organization_id,
        FinancialReversal.collection_id == Commission.collection_id,
    ).exists()
    obligation = _sum(db, Commission.amount, Commission.organization_id == org_id, active)
    paid = db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).join(
        Commission, (Commission.id == PaymentAllocation.commission_id) &
        (Commission.organization_id == PaymentAllocation.organization_id),
    ).where(PaymentAllocation.organization_id == org_id, active))
    refunds = db.scalar(select(func.coalesce(func.sum(CommissionRefund.amount), 0)).join(
        PaymentAllocation, (PaymentAllocation.id == CommissionRefund.allocation_id) &
        (PaymentAllocation.organization_id == CommissionRefund.organization_id),
    ).join(Commission, (Commission.id == PaymentAllocation.commission_id) &
           (Commission.organization_id == PaymentAllocation.organization_id)).where(
        CommissionRefund.organization_id == org_id, active,
    ))
    not_cancelled = ~select(FinancialReversal.id).where(
        FinancialReversal.organization_id == Collection.organization_id,
        FinancialReversal.collection_id == Collection.id,
    ).exists()
    cut_count = db.scalar(select(func.count()).select_from(Collection).where(
        Collection.organization_id == org_id, Collection.business_date == today, not_cancelled,
    )) or 0
    closed = db.scalar(select(DailyClosure.id).where(
        DailyClosure.organization_id == org_id, DailyClosure.user_id == user.id,
        DailyClosure.business_date == today,
    )) is not None
    collected = net_collection(Collection.amount, today)
    generated = net_collection(Collection.commission_amount, today)
    return {
        'business_date': today, 'timezone': org.timezone, 'collected_today': _cash(collected),
        'collected_month': _cash(net_collection(Collection.amount, month)), 'collections_today': cut_count,
        'commissions_generated_today': _cash(generated),
        'commissions_pending': _cash(obligation - Decimal(paid) + Decimal(refunds)),
        'expenses_today': _cash(expenses), 'company_amount_today': _cash(collected - generated),
        'operational_result_today': _cash(collected - generated - expenses), 'closure_today': 'closed' if closed else 'open',
    }


@router.get('/dashboard')
def dashboard(identity: Identity, db: Db):
    return financial_dashboard(db, *identity)
