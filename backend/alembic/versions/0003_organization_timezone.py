"""Add an operational time zone to each organization."""
from alembic import op
import sqlalchemy as sa

revision = '0003_organization_timezone'
down_revision = 'e72ba7faa288'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'organizations',
        sa.Column('timezone', sa.String(64), nullable=False, server_default='America/Mazatlan'),
    )


def downgrade():
    op.drop_column('organizations', 'timezone')
