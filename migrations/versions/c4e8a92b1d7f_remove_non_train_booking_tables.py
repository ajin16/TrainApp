"""Remove non-train booking tables and loyalty columns

Revision ID: c4e8a92b1d7f
Revises: 986de6eec09a
Create Date: 2026-12-09 21:05:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c4e8a92b1d7f'
down_revision = '986de6eec09a'
branch_labels = None
depends_on = None

NON_TRAIN_TABLES = [
    'catering_order_items',
    'catering_orders',
    'menu_items',
    'catering_outlets',
    'facility_bookings',
    'station_facilities',
    'multimodal_bookings',
    'transport_services',
    'hotel_bookings',
    'hotels',
    'tour_bookings',
    'tour_packages',
    'loyalty_transactions',
    'user_loyalty_accounts',
    'credit_card_products',
    'rail_madad_complaints',
]


def _table_exists(table_name):
    conn = op.get_bind()
    insp = sa.inspect(conn)
    return table_name in insp.get_table_names()


def _column_exists(table_name, column_name):
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if table_name not in insp.get_table_names():
        return False
    cols = [c['name'] for c in insp.get_columns(table_name)]
    return column_name in cols


def upgrade():
    for tbl in NON_TRAIN_TABLES:
        if _table_exists(tbl):
            op.drop_table(tbl)

    with op.batch_alter_table('bookings', schema=None) as batch_op:
        for col_name in ['loyalty_points_used', 'loyalty_points_earned']:
            if _column_exists('bookings', col_name):
                batch_op.drop_column(col_name)


def downgrade():
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        if not _column_exists('bookings', 'loyalty_points_used'):
            batch_op.add_column(sa.Column('loyalty_points_used', sa.Integer(), server_default='0', nullable=False))
        if not _column_exists('bookings', 'loyalty_points_earned'):
            batch_op.add_column(sa.Column('loyalty_points_earned', sa.Integer(), server_default='0', nullable=False))
