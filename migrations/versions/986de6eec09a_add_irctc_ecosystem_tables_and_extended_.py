"""Add IRCTC ecosystem tables and extended booking columns

Revision ID: 986de6eec09a
Revises: 06b304215926
Create Date: 2026-11-29 18:31:29.581668

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '986de6eec09a'
down_revision = '06b304215926'
branch_labels = None
depends_on = None


def _column_exists(table_name, column_name):
    conn = op.get_bind()
    insp = sa.inspect(conn)
    cols = [c['name'] for c in insp.get_columns(table_name)]
    return column_name in cols


def upgrade():
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        new_booking_cols = [
            ('booking_channel', sa.Column('booking_channel', sa.String(length=20), server_default='WEB', nullable=False)),
            ('payment_method', sa.Column('payment_method', sa.String(length=30), server_default='UPI', nullable=False)),
            ('gateway_fee', sa.Column('gateway_fee', sa.Float(), server_default='0', nullable=False)),
            ('vikalp_opted', sa.Column('vikalp_opted', sa.Boolean(), server_default=sa.text('0'), nullable=False)),
            ('vikalp_transferred_from_pnr', sa.Column('vikalp_transferred_from_pnr', sa.String(length=12), nullable=True)),
            ('travel_insurance_opted', sa.Column('travel_insurance_opted', sa.Boolean(), server_default=sa.text('0'), nullable=False)),
            ('insurance_premium', sa.Column('insurance_premium', sa.Float(), server_default='0', nullable=False)),
            ('loyalty_points_used', sa.Column('loyalty_points_used', sa.Integer(), server_default='0', nullable=False)),
            ('loyalty_points_earned', sa.Column('loyalty_points_earned', sa.Integer(), server_default='0', nullable=False)),
        ]
        for col_name, col_def in new_booking_cols:
            if not _column_exists('bookings', col_name):
                batch_op.add_column(col_def)

    with op.batch_alter_table('users', schema=None) as batch_op:
        if not _column_exists('users', 'preferred_language'):
            batch_op.add_column(sa.Column('preferred_language', sa.String(length=10), server_default='en', nullable=False))


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        if _column_exists('users', 'preferred_language'):
            batch_op.drop_column('preferred_language')

    with op.batch_alter_table('bookings', schema=None) as batch_op:
        for col_name in [
            'loyalty_points_earned',
            'loyalty_points_used',
            'insurance_premium',
            'travel_insurance_opted',
            'vikalp_transferred_from_pnr',
            'vikalp_opted',
            'gateway_fee',
            'payment_method',
            'booking_channel',
        ]:
            if _column_exists('bookings', col_name):
                batch_op.drop_column(col_name)
