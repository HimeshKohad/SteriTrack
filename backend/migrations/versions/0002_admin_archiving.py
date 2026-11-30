"""Archival flags for controlled administrative maintenance."""
from alembic import op
import sqlalchemy as sa

revision = '0002_admin_archiving'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('batches', 'locations', 'production_orders', 'process_orders'):
        op.add_column(table, sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    for table in ('batches', 'locations', 'production_orders', 'process_orders'):
        op.drop_column(table, 'active')
