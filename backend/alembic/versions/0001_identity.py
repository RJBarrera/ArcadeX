"""Initial organizations and users."""
from alembic import op
import sqlalchemy as sa

revision = '0001_identity'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('organizations',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table('users',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('email', sa.String(254), nullable=False, unique=True),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('password_hash', sa.String(512), nullable=False),
        sa.Column('role', sa.String(32), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_users_organization_id','users',['organization_id'])

def downgrade():
    op.drop_index('ix_users_organization_id',table_name='users')
    op.drop_table('users')
    op.drop_table('organizations')
