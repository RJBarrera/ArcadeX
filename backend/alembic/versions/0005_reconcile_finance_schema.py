"""Reconcile earlier variants of the finance ledger revision."""
from alembic import context, op
import sqlalchemy as sa

revision = '0005_reconcile_finance_schema'
down_revision = '0004_finance_ledger'
branch_labels = None
depends_on = None

FINANCE_TABLES = (
    'collections', 'commissions', 'commission_payments', 'commission_payment_allocations',
    'commission_refunds', 'expenses', 'expense_categories', 'daily_closures',
    'financial_reversals', 'visit_machine_reviews',
)


def upgrade():
    if context.is_offline_mode():
        raise RuntimeError('La revisión 0005 requiere inspeccionar la base de datos en línea.')

    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    missing_tables = set(FINANCE_TABLES) - tables
    if missing_tables:
        raise RuntimeError(f'Esquema financiero incompleto; faltan tablas: {sorted(missing_tables)}')

    collection_columns = {
        'machine_type_id': sa.Column('machine_type_id', sa.Uuid(), nullable=False),
        'zone_id': sa.Column('zone_id', sa.Uuid()),
        'location_address': sa.Column('location_address', sa.String(500)),
        'zone_name': sa.Column('zone_name', sa.String(120)),
        'latitude': sa.Column('latitude', sa.Numeric(9, 6)),
        'longitude': sa.Column('longitude', sa.Numeric(9, 6)),
    }
    expense_columns = {
        'machine_type_id': sa.Column('machine_type_id', sa.Uuid()),
        'zone_id': sa.Column('zone_id', sa.Uuid()),
    }
    additions = {
        table: [column for name, column in columns.items()
                if name not in {item['name'] for item in inspector.get_columns(table)}]
        for table, columns in [('collections', collection_columns), ('expenses', expense_columns)]
    }
    unique_tables = ('commission_refunds', 'daily_closures', 'financial_reversals')
    missing_unique = [
        table for table in unique_tables
        if ('id', 'organization_id') not in {
            tuple(item['column_names']) for item in inspector.get_unique_constraints(table)
        }
    ]
    index_specs = (
        ('machine_assignments', 'uq_machine_assignments_context', ['id', 'organization_id', 'machine_id', 'location_id']),
        ('visits', 'uq_visits_id_org_location', ['id', 'organization_id', 'location_id']),
    )
    missing_indexes = [
        spec for spec in index_specs
        if spec[1] not in {item['name'] for item in inspector.get_indexes(spec[0])}
    ]
    foreign_specs = {
        'collections': (
            ('fk_collections_assignment_context', ['assignment_id', 'organization_id', 'machine_id', 'location_id'],
             'machine_assignments', ['id', 'organization_id', 'machine_id', 'location_id']),
            ('fk_collections_visit_location', ['visit_id', 'organization_id', 'location_id'],
             'visits', ['id', 'organization_id', 'location_id']),
            ('fk_collections_machine_type', ['machine_type_id', 'organization_id'],
             'machine_types', ['id', 'organization_id']),
            ('fk_collections_zone', ['zone_id', 'organization_id'], 'zones', ['id', 'organization_id']),
        ),
        'expenses': (
            ('fk_expenses_machine_type', ['machine_type_id', 'organization_id'],
             'machine_types', ['id', 'organization_id']),
            ('fk_expenses_zone', ['zone_id', 'organization_id'], 'zones', ['id', 'organization_id']),
        ),
    }
    missing_foreign = {}
    for table, specs in foreign_specs.items():
        existing = {
            (tuple(item['constrained_columns']), item['referred_table'], tuple(item['referred_columns']))
            for item in inspector.get_foreign_keys(table)
        }
        missing_foreign[table] = [
            spec for spec in specs if (tuple(spec[1]), spec[2], tuple(spec[3])) not in existing
        ]

    needs_repair = (
        any(additions.values()) or missing_unique or missing_indexes
        or any(missing_foreign.values()) or 'daily_closure_items' not in tables
    )
    if not needs_repair:
        return

    for table in FINANCE_TABLES:
        if conn.execute(sa.text(f'SELECT 1 FROM "{table}" LIMIT 1')).first():
            raise RuntimeError(
                'La revisión financiera anterior contiene operaciones. '
                'Se requiere una reconciliación manual que preserve su historial antes de migrar.'
            )

    for table, name, columns in missing_indexes:
        op.create_index(name, table, columns, unique=True)
    for table in missing_unique:
        with op.batch_alter_table(table) as batch:
            batch.create_unique_constraint(f'uq_{table}_id_org', ['id', 'organization_id'])
    for table in ('collections', 'expenses'):
        if additions[table] or missing_foreign[table]:
            with op.batch_alter_table(table) as batch:
                for column in additions[table]:
                    batch.add_column(column)
                for name, local, target, remote in missing_foreign[table]:
                    batch.create_foreign_key(name, target, local, remote)

    if 'daily_closure_items' not in tables:
        targets = ('collection', 'payment', 'refund', 'expense', 'reversal', 'run', 'visit')
        referenced = ('collections', 'commission_payments', 'commission_refunds',
                      'expenses', 'financial_reversals', 'route_runs', 'visits')
        exactly_one = ' + '.join(
            f'CASE WHEN {target}_id IS NULL THEN 0 ELSE 1 END' for target in targets
        ) + ' = 1'
        op.create_table(
            'daily_closure_items',
            sa.Column('id', sa.Uuid(), primary_key=True),
            sa.Column('organization_id', sa.Uuid(), sa.ForeignKey('organizations.id'), nullable=False),
            sa.Column('closure_id', sa.Uuid(), nullable=False),
            *(sa.Column(f'{target}_id', sa.Uuid()) for target in targets),
            sa.ForeignKeyConstraint(['closure_id', 'organization_id'], ['daily_closures.id', 'daily_closures.organization_id']),
            *(sa.ForeignKeyConstraint([f'{target}_id', 'organization_id'], [f'{ref}.id', f'{ref}.organization_id'])
              for target, ref in zip(targets, referenced)),
            *(sa.UniqueConstraint(f'{target}_id', name=f'uq_closure_item_{target}') for target in targets),
            sa.CheckConstraint(exactly_one, name='ck_daily_closure_item_target'),
        )
        op.create_index('ix_daily_closure_items_organization_id', 'daily_closure_items', ['organization_id'])
        op.create_index('ix_daily_closure_items_closure_id', 'daily_closure_items', ['closure_id'])


def downgrade():
    # Revision 0004 already defines the reconciled schema; do not remove its objects.
    pass
