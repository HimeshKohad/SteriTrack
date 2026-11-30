"""Persist final eDHR document snapshots."""
from alembic import op
import sqlalchemy as sa

revision = '0003_edhr_snapshots'
down_revision = '0002_admin_archiving'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('edhr_documents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('process_order_id', sa.String(36), sa.ForeignKey('process_orders.id'), nullable=False, unique=True),
        sa.Column('report_number', sa.String(90), nullable=False, unique=True),
        sa.Column('content_json', sa.Text(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table('edhr_documents')
