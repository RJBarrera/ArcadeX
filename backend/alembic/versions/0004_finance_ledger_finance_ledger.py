"""finance ledger"""
from alembic import op
import sqlalchemy as sa

revision = '0004_finance_ledger'
down_revision = '0003_organization_timezone'
branch_labels = None
depends_on = None

def upgrade():
    op.create_index('uq_machine_assignments_context', 'machine_assignments', ['id', 'organization_id', 'machine_id', 'location_id'], unique=True)
    op.create_index('uq_visits_id_org_location', 'visits', ['id', 'organization_id', 'location_id'], unique=True)
    op.create_table('expense_categories',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('active', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_expense_categories_id_org')
    )
    op.create_index(op.f('ix_expense_categories_organization_id'), 'expense_categories', ['organization_id'], unique=False)
    op.create_index('uq_expense_categories_org_name_ci', 'expense_categories', ['organization_id', sa.text('lower(name)')], unique=True)
    op.create_table('commission_payments',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('method', sa.String(length=80), nullable=False),
    sa.Column('cash_source', sa.String(length=12), nullable=False),
    sa.Column('observations', sa.String(length=2000), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.Uuid(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.CheckConstraint("cash_source IN ('collected', 'other')", name='ck_commission_payment_source'),
    sa.CheckConstraint('amount > 0', name='ck_commission_payment_amount'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_commission_payments_id_org'),
    sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_commission_payments_idempotency')
    )
    op.create_index(op.f('ix_commission_payments_organization_id'), 'commission_payments', ['organization_id'], unique=False)
    op.create_table('daily_closures',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('counted_cash', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('observations', sa.String(length=2000), nullable=True),
    sa.Column('snapshot', sa.JSON(), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('idempotency_key', sa.Uuid(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.CheckConstraint('counted_cash >= 0', name='ck_daily_closure_counted_cash'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_daily_closures_id_org'),
    sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_daily_closure_idempotency'),
    sa.UniqueConstraint('organization_id', 'user_id', 'business_date', name='uq_daily_closure_user_day')
    )
    op.create_index(op.f('ix_daily_closures_organization_id'), 'daily_closures', ['organization_id'], unique=False)
    op.create_table('expenses',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('category_id', sa.Uuid(), nullable=False),
    sa.Column('category_name', sa.String(length=120), nullable=False),
    sa.Column('concept', sa.String(length=200), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('method', sa.String(length=80), nullable=False),
    sa.Column('cash_source', sa.String(length=12), nullable=False),
    sa.Column('machine_id', sa.Uuid(), nullable=True),
    sa.Column('location_id', sa.Uuid(), nullable=True),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('machine_type_id', sa.Uuid(), nullable=True),
    sa.Column('zone_id', sa.Uuid(), nullable=True),
    sa.Column('observations', sa.String(length=2000), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.Uuid(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.CheckConstraint("cash_source IN ('collected', 'other')", name='ck_expense_source'),
    sa.CheckConstraint('amount > 0', name='ck_expense_amount'),
    sa.ForeignKeyConstraint(['category_id', 'organization_id'], ['expense_categories.id', 'expense_categories.organization_id'], ),
    sa.ForeignKeyConstraint(['location_id', 'organization_id'], ['locations.id', 'locations.organization_id'], ),
    sa.ForeignKeyConstraint(['machine_id', 'organization_id'], ['machines.id', 'machines.organization_id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['run_id', 'organization_id'], ['route_runs.id', 'route_runs.organization_id'], ),
    sa.ForeignKeyConstraint(['machine_type_id', 'organization_id'], ['machine_types.id', 'machine_types.organization_id']),
    sa.ForeignKeyConstraint(['zone_id', 'organization_id'], ['zones.id', 'zones.organization_id']),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_expenses_id_org'),
    sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_expenses_idempotency')
    )
    op.create_index(op.f('ix_expenses_organization_id'), 'expenses', ['organization_id'], unique=False)
    op.create_table('collections',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('machine_id', sa.Uuid(), nullable=False),
    sa.Column('location_id', sa.Uuid(), nullable=False),
    sa.Column('assignment_id', sa.Uuid(), nullable=False),
    sa.Column('visit_id', sa.Uuid(), nullable=True),
    sa.Column('machine_type_id', sa.Uuid(), nullable=False),
    sa.Column('zone_id', sa.Uuid(), nullable=True),
    sa.Column('machine_code', sa.String(length=40), nullable=False),
    sa.Column('machine_type_name', sa.String(length=120), nullable=False),
    sa.Column('location_code', sa.String(length=40), nullable=False),
    sa.Column('location_name', sa.String(length=160), nullable=False),
    sa.Column('location_address', sa.String(length=500), nullable=True),
    sa.Column('zone_name', sa.String(length=120), nullable=True),
    sa.Column('latitude', sa.Numeric(precision=9, scale=6), nullable=True),
    sa.Column('longitude', sa.Numeric(precision=9, scale=6), nullable=True),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('commission_percent', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('commission_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('company_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('observations', sa.String(length=2000), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.Uuid(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.CheckConstraint('amount >= 0 AND commission_amount >= 0 AND company_amount >= 0', name='ck_collection_amounts'),
    sa.CheckConstraint('round(commission_amount + company_amount, 2) = amount', name='ck_collection_distribution'),
    sa.CheckConstraint('commission_percent BETWEEN 0 AND 100', name='ck_collection_percent'),
    sa.ForeignKeyConstraint(['assignment_id', 'organization_id', 'machine_id', 'location_id'], ['machine_assignments.id', 'machine_assignments.organization_id', 'machine_assignments.machine_id', 'machine_assignments.location_id']),
    sa.ForeignKeyConstraint(['location_id', 'organization_id'], ['locations.id', 'locations.organization_id'], ),
    sa.ForeignKeyConstraint(['machine_id', 'organization_id'], ['machines.id', 'machines.organization_id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], ),
    sa.ForeignKeyConstraint(['visit_id', 'organization_id', 'location_id'], ['visits.id', 'visits.organization_id', 'visits.location_id']),
    sa.ForeignKeyConstraint(['machine_type_id', 'organization_id'], ['machine_types.id', 'machine_types.organization_id']),
    sa.ForeignKeyConstraint(['zone_id', 'organization_id'], ['zones.id', 'zones.organization_id']),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_collections_id_org'),
    sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_collections_idempotency')
    )
    op.create_index(op.f('ix_collections_organization_id'), 'collections', ['organization_id'], unique=False)
    op.create_table('commissions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('collection_id', sa.Uuid(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.CheckConstraint('amount >= 0', name='ck_commission_amount'),
    sa.ForeignKeyConstraint(['collection_id', 'organization_id'], ['collections.id', 'collections.organization_id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('collection_id', name='uq_commission_collection'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_commissions_id_org')
    )
    op.create_index(op.f('ix_commissions_organization_id'), 'commissions', ['organization_id'], unique=False)
    op.create_table('financial_reversals',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('collection_id', sa.Uuid(), nullable=True),
    sa.Column('expense_id', sa.Uuid(), nullable=True),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.Uuid(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.CheckConstraint('(collection_id IS NOT NULL AND expense_id IS NULL) OR (collection_id IS NULL AND expense_id IS NOT NULL)', name='ck_financial_reversal_target'),
    sa.ForeignKeyConstraint(['collection_id', 'organization_id'], ['collections.id', 'collections.organization_id'], ),
    sa.ForeignKeyConstraint(['expense_id', 'organization_id'], ['expenses.id', 'expenses.organization_id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_financial_reversals_id_org'),
    sa.UniqueConstraint('collection_id', name='uq_financial_reversal_collection'),
    sa.UniqueConstraint('expense_id', name='uq_financial_reversal_expense'),
    sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_financial_reversals_idempotency')
    )
    op.create_index(op.f('ix_financial_reversals_organization_id'), 'financial_reversals', ['organization_id'], unique=False)
    op.create_table('commission_payment_allocations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('payment_id', sa.Uuid(), nullable=False),
    sa.Column('commission_id', sa.Uuid(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_payment_allocation_amount'),
    sa.ForeignKeyConstraint(['commission_id', 'organization_id'], ['commissions.id', 'commissions.organization_id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['payment_id', 'organization_id'], ['commission_payments.id', 'commission_payments.organization_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_payment_allocations_id_org'),
    sa.UniqueConstraint('payment_id', 'commission_id', name='uq_payment_allocation_commission')
    )
    op.create_index(op.f('ix_commission_payment_allocations_commission_id'), 'commission_payment_allocations', ['commission_id'], unique=False)
    op.create_index(op.f('ix_commission_payment_allocations_organization_id'), 'commission_payment_allocations', ['organization_id'], unique=False)
    op.create_table('commission_refunds',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('allocation_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('method', sa.String(length=80), nullable=False),
    sa.Column('cash_destination', sa.String(length=12), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('business_date', sa.Date(), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.Uuid(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.CheckConstraint("cash_destination IN ('collected', 'other')", name='ck_commission_refund_destination'),
    sa.CheckConstraint('amount > 0', name='ck_commission_refund_amount'),
    sa.ForeignKeyConstraint(['allocation_id', 'organization_id'], ['commission_payment_allocations.id', 'commission_payment_allocations.organization_id'], ),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'organization_id', name='uq_commission_refunds_id_org'),
    sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_commission_refunds_idempotency')
    )
    op.create_index(op.f('ix_commission_refunds_allocation_id'), 'commission_refunds', ['allocation_id'], unique=False)
    op.create_index(op.f('ix_commission_refunds_organization_id'), 'commission_refunds', ['organization_id'], unique=False)
    op.create_table('visit_machine_reviews',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('visit_id', sa.Uuid(), nullable=False),
    sa.Column('machine_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('machine_code', sa.String(length=40), nullable=False),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id']),
    sa.ForeignKeyConstraint(['visit_id', 'organization_id'], ['visits.id', 'visits.organization_id']),
    sa.ForeignKeyConstraint(['machine_id', 'organization_id'], ['machines.id', 'machines.organization_id']),
    sa.ForeignKeyConstraint(['user_id', 'organization_id'], ['users.id', 'users.organization_id']),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('visit_id', 'machine_id', name='uq_visit_machine_review')
    )
    op.create_index(op.f('ix_visit_machine_reviews_organization_id'), 'visit_machine_reviews', ['organization_id'], unique=False)
    op.create_table('daily_closure_items',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('closure_id', sa.Uuid(), nullable=False),
    sa.Column('collection_id', sa.Uuid(), nullable=True),
    sa.Column('payment_id', sa.Uuid(), nullable=True),
    sa.Column('refund_id', sa.Uuid(), nullable=True),
    sa.Column('expense_id', sa.Uuid(), nullable=True),
    sa.Column('reversal_id', sa.Uuid(), nullable=True),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('visit_id', sa.Uuid(), nullable=True),
    sa.CheckConstraint('(CASE WHEN collection_id IS NULL THEN 0 ELSE 1 END + CASE WHEN payment_id IS NULL THEN 0 ELSE 1 END + CASE WHEN refund_id IS NULL THEN 0 ELSE 1 END + CASE WHEN expense_id IS NULL THEN 0 ELSE 1 END + CASE WHEN reversal_id IS NULL THEN 0 ELSE 1 END + CASE WHEN run_id IS NULL THEN 0 ELSE 1 END + CASE WHEN visit_id IS NULL THEN 0 ELSE 1 END) = 1', name='ck_daily_closure_item_target'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id']),
    sa.ForeignKeyConstraint(['closure_id', 'organization_id'], ['daily_closures.id', 'daily_closures.organization_id']),
    sa.ForeignKeyConstraint(['collection_id', 'organization_id'], ['collections.id', 'collections.organization_id']),
    sa.ForeignKeyConstraint(['payment_id', 'organization_id'], ['commission_payments.id', 'commission_payments.organization_id']),
    sa.ForeignKeyConstraint(['refund_id', 'organization_id'], ['commission_refunds.id', 'commission_refunds.organization_id']),
    sa.ForeignKeyConstraint(['expense_id', 'organization_id'], ['expenses.id', 'expenses.organization_id']),
    sa.ForeignKeyConstraint(['reversal_id', 'organization_id'], ['financial_reversals.id', 'financial_reversals.organization_id']),
    sa.ForeignKeyConstraint(['run_id', 'organization_id'], ['route_runs.id', 'route_runs.organization_id']),
    sa.ForeignKeyConstraint(['visit_id', 'organization_id'], ['visits.id', 'visits.organization_id']),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('collection_id', name='uq_closure_item_collection'),
    sa.UniqueConstraint('payment_id', name='uq_closure_item_payment'),
    sa.UniqueConstraint('refund_id', name='uq_closure_item_refund'),
    sa.UniqueConstraint('expense_id', name='uq_closure_item_expense'),
    sa.UniqueConstraint('reversal_id', name='uq_closure_item_reversal'),
    sa.UniqueConstraint('run_id', name='uq_closure_item_run'),
    sa.UniqueConstraint('visit_id', name='uq_closure_item_visit')
    )
    op.create_index(op.f('ix_daily_closure_items_organization_id'), 'daily_closure_items', ['organization_id'], unique=False)
    op.create_index(op.f('ix_daily_closure_items_closure_id'), 'daily_closure_items', ['closure_id'], unique=False)

def downgrade():
    op.drop_index(op.f('ix_daily_closure_items_closure_id'), table_name='daily_closure_items')
    op.drop_index(op.f('ix_daily_closure_items_organization_id'), table_name='daily_closure_items')
    op.drop_table('daily_closure_items')
    op.drop_index(op.f('ix_visit_machine_reviews_organization_id'), table_name='visit_machine_reviews')
    op.drop_table('visit_machine_reviews')
    op.drop_index(op.f('ix_commission_refunds_organization_id'), table_name='commission_refunds')
    op.drop_index(op.f('ix_commission_refunds_allocation_id'), table_name='commission_refunds')
    op.drop_table('commission_refunds')
    op.drop_index(op.f('ix_commission_payment_allocations_organization_id'), table_name='commission_payment_allocations')
    op.drop_index(op.f('ix_commission_payment_allocations_commission_id'), table_name='commission_payment_allocations')
    op.drop_table('commission_payment_allocations')
    op.drop_index(op.f('ix_financial_reversals_organization_id'), table_name='financial_reversals')
    op.drop_table('financial_reversals')
    op.drop_index(op.f('ix_commissions_organization_id'), table_name='commissions')
    op.drop_table('commissions')
    op.drop_index(op.f('ix_collections_organization_id'), table_name='collections')
    op.drop_table('collections')
    op.drop_index(op.f('ix_expenses_organization_id'), table_name='expenses')
    op.drop_table('expenses')
    op.drop_index(op.f('ix_daily_closures_organization_id'), table_name='daily_closures')
    op.drop_table('daily_closures')
    op.drop_index(op.f('ix_commission_payments_organization_id'), table_name='commission_payments')
    op.drop_table('commission_payments')
    op.drop_index('uq_expense_categories_org_name_ci', table_name='expense_categories')
    op.drop_index(op.f('ix_expense_categories_organization_id'), table_name='expense_categories')
    op.drop_table('expense_categories')
    op.drop_index('uq_visits_id_org_location', table_name='visits')
    op.drop_index('uq_machine_assignments_context', table_name='machine_assignments')
