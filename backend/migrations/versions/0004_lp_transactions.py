"""MLP containers and inventory transaction metadata."""
from alembic import op
import sqlalchemy as sa

revision = '0004_lp_transactions'
down_revision = '0003_edhr_snapshots'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('master_license_plates',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('mlp_number', sa.String(60), nullable=False),
        sa.Column('location_code', sa.String(50), sa.ForeignKey('locations.code'), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    op.create_index('ix_master_license_plates_mlp_number', 'master_license_plates', ['mlp_number'], unique=True)
    op.create_index('ix_master_license_plates_location_code', 'master_license_plates', ['location_code'])
    with op.batch_alter_table('license_plates', table_args=[sa.CheckConstraint('quantity >= 0', name='ck_lp_quantity_nonnegative')]) as batch:
        batch.add_column(sa.Column('parent_mlp_id', sa.String(36), nullable=True))
        batch.create_foreign_key('fk_lp_parent_mlp', 'master_license_plates', ['parent_mlp_id'], ['id'])
        batch.create_index('ix_license_plates_parent_mlp_id', ['parent_mlp_id'])
    op.add_column('inventory_transactions', sa.Column('details', sa.Text(), nullable=False, server_default='{}'))


def downgrade():
    op.drop_column('inventory_transactions', 'details')
    with op.batch_alter_table('license_plates') as batch:
        batch.drop_index('ix_license_plates_parent_mlp_id')
        batch.drop_constraint('fk_lp_parent_mlp', type_='foreignkey')
        batch.drop_column('parent_mlp_id')
    op.drop_table('master_license_plates')
