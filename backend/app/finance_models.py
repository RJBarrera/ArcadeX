from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, JSON, Numeric, String, UniqueConstraint, Uuid, func, text, true,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Collection(Base):
    __tablename__ = 'collections'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_collections_id_org'),
        UniqueConstraint('organization_id', 'idempotency_key', name='uq_collections_idempotency'),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
        ForeignKeyConstraint(['machine_id', 'organization_id'], ['machines.id', 'machines.organization_id']),
        ForeignKeyConstraint(['location_id', 'organization_id'], ['locations.id', 'locations.organization_id']),
        ForeignKeyConstraint(['assignment_id', 'organization_id', 'machine_id', 'location_id'], ['machine_assignments.id', 'machine_assignments.organization_id', 'machine_assignments.machine_id', 'machine_assignments.location_id']),
        ForeignKeyConstraint(['visit_id', 'organization_id', 'location_id'], ['visits.id', 'visits.organization_id', 'visits.location_id']),
        ForeignKeyConstraint(['machine_type_id', 'organization_id'], ['machine_types.id', 'machine_types.organization_id']),
        ForeignKeyConstraint(['zone_id', 'organization_id'], ['zones.id', 'zones.organization_id']),
        CheckConstraint('amount >= 0 AND commission_amount >= 0 AND company_amount >= 0', name='ck_collection_amounts'),
        CheckConstraint('round(commission_amount + company_amount, 2) = amount', name='ck_collection_distribution'),
        CheckConstraint('commission_percent BETWEEN 0 AND 100', name='ck_collection_percent'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    machine_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    location_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    assignment_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    visit_id: Mapped[UUID | None] = mapped_column(Uuid)
    machine_type_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    zone_id: Mapped[UUID | None] = mapped_column(Uuid)
    machine_code: Mapped[str] = mapped_column(String(40), nullable=False)
    machine_type_name: Mapped[str] = mapped_column(String(120), nullable=False)
    location_code: Mapped[str] = mapped_column(String(40), nullable=False)
    location_name: Mapped[str] = mapped_column(String(160), nullable=False)
    location_address: Mapped[str | None] = mapped_column(String(500))
    zone_name: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    commission_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    company_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    observations: Mapped[str | None] = mapped_column(String(2000))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class Commission(Base):
    __tablename__ = 'commissions'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_commissions_id_org'),
        UniqueConstraint('collection_id', name='uq_commission_collection'),
        ForeignKeyConstraint(['collection_id', 'organization_id'], ['collections.id', 'collections.organization_id']),
        CheckConstraint('amount >= 0', name='ck_commission_amount'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    collection_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class CommissionPayment(Base):
    __tablename__ = 'commission_payments'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_commission_payments_id_org'),
        UniqueConstraint('organization_id', 'idempotency_key', name='uq_commission_payments_idempotency'),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
        CheckConstraint('amount > 0', name='ck_commission_payment_amount'),
        CheckConstraint("cash_source IN ('collected', 'other')", name='ck_commission_payment_source'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    cash_source: Mapped[str] = mapped_column(String(12), nullable=False)
    observations: Mapped[str | None] = mapped_column(String(2000))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class PaymentAllocation(Base):
    __tablename__ = 'commission_payment_allocations'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_payment_allocations_id_org'),
        UniqueConstraint('payment_id', 'commission_id', name='uq_payment_allocation_commission'),
        ForeignKeyConstraint(['payment_id', 'organization_id'], ['commission_payments.id', 'commission_payments.organization_id']),
        ForeignKeyConstraint(['commission_id', 'organization_id'], ['commissions.id', 'commissions.organization_id']),
        CheckConstraint('amount > 0', name='ck_payment_allocation_amount'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    payment_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    commission_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class CommissionRefund(Base):
    __tablename__ = 'commission_refunds'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_commission_refunds_id_org'),
        UniqueConstraint('organization_id', 'idempotency_key', name='uq_commission_refunds_idempotency'),
        ForeignKeyConstraint(['allocation_id', 'organization_id'], ['commission_payment_allocations.id', 'commission_payment_allocations.organization_id']),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
        CheckConstraint('amount > 0', name='ck_commission_refund_amount'),
        CheckConstraint("cash_destination IN ('collected', 'other')", name='ck_commission_refund_destination'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    allocation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    cash_destination: Mapped[str] = mapped_column(String(12), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class ExpenseCategory(Base):
    __tablename__ = 'expense_categories'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_expense_categories_id_org'),
        Index('uq_expense_categories_org_name_ci', 'organization_id', func.lower(text('name')), unique=True),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())


class Expense(Base):
    __tablename__ = 'expenses'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_expenses_id_org'),
        UniqueConstraint('organization_id', 'idempotency_key', name='uq_expenses_idempotency'),
        ForeignKeyConstraint(['category_id', 'organization_id'], ['expense_categories.id', 'expense_categories.organization_id']),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
        ForeignKeyConstraint(['machine_id', 'organization_id'], ['machines.id', 'machines.organization_id']),
        ForeignKeyConstraint(['location_id', 'organization_id'], ['locations.id', 'locations.organization_id']),
        ForeignKeyConstraint(['run_id', 'organization_id'], ['route_runs.id', 'route_runs.organization_id']),
        ForeignKeyConstraint(['machine_type_id', 'organization_id'], ['machine_types.id', 'machine_types.organization_id']),
        ForeignKeyConstraint(['zone_id', 'organization_id'], ['zones.id', 'zones.organization_id']),
        CheckConstraint('amount > 0', name='ck_expense_amount'),
        CheckConstraint("cash_source IN ('collected', 'other')", name='ck_expense_source'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    category_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    category_name: Mapped[str] = mapped_column(String(120), nullable=False)
    concept: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    cash_source: Mapped[str] = mapped_column(String(12), nullable=False)
    machine_id: Mapped[UUID | None] = mapped_column(Uuid)
    location_id: Mapped[UUID | None] = mapped_column(Uuid)
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    machine_type_id: Mapped[UUID | None] = mapped_column(Uuid)
    zone_id: Mapped[UUID | None] = mapped_column(Uuid)
    observations: Mapped[str | None] = mapped_column(String(2000))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class FinancialReversal(Base):
    __tablename__ = 'financial_reversals'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_financial_reversals_id_org'),
        UniqueConstraint('organization_id', 'idempotency_key', name='uq_financial_reversals_idempotency'),
        UniqueConstraint('collection_id', name='uq_financial_reversal_collection'),
        UniqueConstraint('expense_id', name='uq_financial_reversal_expense'),
        ForeignKeyConstraint(['collection_id', 'organization_id'], ['collections.id', 'collections.organization_id']),
        ForeignKeyConstraint(['expense_id', 'organization_id'], ['expenses.id', 'expenses.organization_id']),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
        CheckConstraint('(collection_id IS NOT NULL AND expense_id IS NULL) OR (collection_id IS NULL AND expense_id IS NOT NULL)', name='ck_financial_reversal_target'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    collection_id: Mapped[UUID | None] = mapped_column(Uuid)
    expense_id: Mapped[UUID | None] = mapped_column(Uuid)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class DailyClosure(Base):
    __tablename__ = 'daily_closures'
    __table_args__ = (
        UniqueConstraint('id', 'organization_id', name='uq_daily_closures_id_org'),
        UniqueConstraint('organization_id', 'user_id', 'business_date', name='uq_daily_closure_user_day'),
        UniqueConstraint('organization_id', 'idempotency_key', name='uq_daily_closure_idempotency'),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
        CheckConstraint('counted_cash >= 0', name='ck_daily_closure_counted_cash'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    counted_cash: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    observations: Mapped[str | None] = mapped_column(String(2000))
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class DailyClosureItem(Base):
    __tablename__ = 'daily_closure_items'
    __table_args__ = (
        ForeignKeyConstraint(['closure_id', 'organization_id'], ['daily_closures.id', 'daily_closures.organization_id']),
        ForeignKeyConstraint(['collection_id', 'organization_id'], ['collections.id', 'collections.organization_id']),
        ForeignKeyConstraint(['payment_id', 'organization_id'], ['commission_payments.id', 'commission_payments.organization_id']),
        ForeignKeyConstraint(['refund_id', 'organization_id'], ['commission_refunds.id', 'commission_refunds.organization_id']),
        ForeignKeyConstraint(['expense_id', 'organization_id'], ['expenses.id', 'expenses.organization_id']),
        ForeignKeyConstraint(['reversal_id', 'organization_id'], ['financial_reversals.id', 'financial_reversals.organization_id']),
        ForeignKeyConstraint(['run_id', 'organization_id'], ['route_runs.id', 'route_runs.organization_id']),
        ForeignKeyConstraint(['visit_id', 'organization_id'], ['visits.id', 'visits.organization_id']),
        UniqueConstraint('collection_id', name='uq_closure_item_collection'),
        UniqueConstraint('payment_id', name='uq_closure_item_payment'),
        UniqueConstraint('refund_id', name='uq_closure_item_refund'),
        UniqueConstraint('expense_id', name='uq_closure_item_expense'),
        UniqueConstraint('reversal_id', name='uq_closure_item_reversal'),
        UniqueConstraint('run_id', name='uq_closure_item_run'),
        UniqueConstraint('visit_id', name='uq_closure_item_visit'),
        CheckConstraint(
            '(CASE WHEN collection_id IS NULL THEN 0 ELSE 1 END + '
            'CASE WHEN payment_id IS NULL THEN 0 ELSE 1 END + '
            'CASE WHEN refund_id IS NULL THEN 0 ELSE 1 END + '
            'CASE WHEN expense_id IS NULL THEN 0 ELSE 1 END + '
            'CASE WHEN reversal_id IS NULL THEN 0 ELSE 1 END + '
            'CASE WHEN run_id IS NULL THEN 0 ELSE 1 END + '
            'CASE WHEN visit_id IS NULL THEN 0 ELSE 1 END) = 1',
            name='ck_daily_closure_item_target',
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    closure_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, index=True)
    collection_id: Mapped[UUID | None] = mapped_column(Uuid)
    payment_id: Mapped[UUID | None] = mapped_column(Uuid)
    refund_id: Mapped[UUID | None] = mapped_column(Uuid)
    expense_id: Mapped[UUID | None] = mapped_column(Uuid)
    reversal_id: Mapped[UUID | None] = mapped_column(Uuid)
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    visit_id: Mapped[UUID | None] = mapped_column(Uuid)


class VisitMachineReview(Base):
    __tablename__ = 'visit_machine_reviews'
    __table_args__ = (
        UniqueConstraint('visit_id', 'machine_id', name='uq_visit_machine_review'),
        ForeignKeyConstraint(['visit_id', 'organization_id'], ['visits.id', 'visits.organization_id']),
        ForeignKeyConstraint(['machine_id', 'organization_id'], ['machines.id', 'machines.organization_id']),
        ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey('organizations.id'), nullable=False, index=True)
    visit_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    machine_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    machine_code: Mapped[str] = mapped_column(String(40), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
