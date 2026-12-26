"""Add IRCTC ecosystem tables and extended booking columns

Revision ID: 986de6eec09a
Revises: 06b304215926
Create Date: 2026-02-01 00:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "986de6eec09a"
down_revision = "06b304215926"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "bookings" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("bookings")}
        additions = [
            ("booking_channel", sa.String(30), False, "WEB"),
            ("payment_method", sa.String(30), False, "UPI"),
            ("gateway_fee", sa.Float(), False, "0"),
            ("vikalp_opted", sa.Boolean(), False, sa.false()),
            ("vikalp_transferred_from_pnr", sa.String(15), True, None),
            ("travel_insurance_opted", sa.Boolean(), False, sa.false()),
            ("insurance_premium", sa.Float(), False, "0"),
        ]
        for col_name, col_type, nullable, default in additions:
            if col_name not in cols:
                op.add_column(
                    "bookings",
                    sa.Column(col_name, col_type, nullable=nullable, server_default=default),
                )


def downgrade():
    pass
