"""Add operational catalogs and machine assignment history."""
from alembic import op
import sqlalchemy as sa

revision = '0002_operational_catalogs'
down_revision = '0001_identity'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'machine_types',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('description', sa.String(500)),
        sa.Column('active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_machine_types_organization'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'organization_id', name='uq_machine_types_id_org'),
    )
    op.create_index('ix_machine_types_organization_id', 'machine_types', ['organization_id'])
    op.create_index(
        'uq_machine_types_org_code_ci',
        'machine_types',
        ['organization_id', sa.text('lower(code)')],
        unique=True,
    )

    op.create_table(
        'zones',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('description', sa.String(500)),
        sa.Column('active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_zones_organization'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'organization_id', name='uq_zones_id_org'),
    )
    op.create_index('ix_zones_organization_id', 'zones', ['organization_id'])
    op.create_index(
        'uq_zones_org_code_ci',
        'zones',
        ['organization_id', sa.text('lower(code)')],
        unique=True,
    )

    op.create_table(
        'locations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('zone_id', sa.Uuid()),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('address', sa.String(500)),
        sa.Column('latitude', sa.Numeric(9, 6)),
        sa.Column('longitude', sa.Numeric(9, 6)),
        sa.Column('commission_percent', sa.Numeric(5, 2), nullable=False),
        sa.Column('active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            '(latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL)',
            name='ck_locations_coordinate_pair',
        ),
        sa.CheckConstraint('latitude IS NULL OR latitude BETWEEN -90 AND 90', name='ck_locations_latitude_range'),
        sa.CheckConstraint('longitude IS NULL OR longitude BETWEEN -180 AND 180', name='ck_locations_longitude_range'),
        sa.CheckConstraint('commission_percent BETWEEN 0 AND 100', name='ck_locations_commission_range'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_locations_organization'),
        sa.ForeignKeyConstraint(
            ['zone_id', 'organization_id'],
            ['zones.id', 'zones.organization_id'],
            name='fk_locations_zone_org',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'organization_id', name='uq_locations_id_org'),
    )
    op.create_index('ix_locations_organization_id', 'locations', ['organization_id'])
    op.create_index(
        'uq_locations_org_code_ci',
        'locations',
        ['organization_id', sa.text('lower(code)')],
        unique=True,
    )
    op.create_index('ix_locations_zone_id', 'locations', ['zone_id'])

    op.create_table(
        'machines',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('machine_type_id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('operational_status', sa.String(24), server_default='operational', nullable=False),
        sa.Column('active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "operational_status IN ('operational', 'maintenance', 'out_of_service')",
            name='ck_machines_operational_status',
        ),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_machines_organization'),
        sa.ForeignKeyConstraint(
            ['machine_type_id', 'organization_id'],
            ['machine_types.id', 'machine_types.organization_id'],
            name='fk_machines_type_org',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'organization_id', name='uq_machines_id_org'),
    )
    op.create_index('ix_machines_organization_id', 'machines', ['organization_id'])
    op.create_index(
        'uq_machines_org_code_ci',
        'machines',
        ['organization_id', sa.text('lower(code)')],
        unique=True,
    )
    op.create_index('ix_machines_machine_type_id', 'machines', ['machine_type_id'])

    op.create_table(
        'machine_assignments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('machine_id', sa.Uuid(), nullable=False),
        sa.Column('location_id', sa.Uuid(), nullable=False),
        sa.Column('assigned_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True)),
        sa.Column('end_reason', sa.String(20)),
        sa.CheckConstraint(
            "(ended_at IS NULL AND end_reason IS NULL) OR "
            "(ended_at IS NOT NULL AND end_reason IN ('transfer', 'withdrawal'))",
            name='ck_machine_assignments_end_state',
        ),
        sa.CheckConstraint('ended_at IS NULL OR ended_at >= assigned_at', name='ck_machine_assignments_date_order'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_machine_assignments_organization'),
        sa.ForeignKeyConstraint(
            ['machine_id', 'organization_id'],
            ['machines.id', 'machines.organization_id'],
            name='fk_machine_assignments_machine_org',
        ),
        sa.ForeignKeyConstraint(
            ['location_id', 'organization_id'],
            ['locations.id', 'locations.organization_id'],
            name='fk_machine_assignments_location_org',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_machine_assignments_organization_id', 'machine_assignments', ['organization_id'])
    op.create_index('ix_machine_assignments_machine_id', 'machine_assignments', ['machine_id'])
    op.create_index('ix_machine_assignments_location_id', 'machine_assignments', ['location_id'])
    op.create_index(
        'uq_machine_assignments_current_machine',
        'machine_assignments',
        ['machine_id'],
        unique=True,
        postgresql_where=sa.text('ended_at IS NULL'),
        sqlite_where=sa.text('ended_at IS NULL'),
    )


def downgrade():
    op.drop_table('machine_assignments')
    op.drop_table('machines')
    op.drop_table('locations')
    op.drop_table('zones')
    op.drop_table('machine_types')
