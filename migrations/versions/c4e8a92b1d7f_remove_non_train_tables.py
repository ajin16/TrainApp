"""Remove non-train booking tables and loyalty columns

Revision ID: c4e8a92b1d7f
Revises: 986de6eec09a
Create Date: 2026-03-01 00:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "c4e8a92b1d7f"
down_revision = "986de6eec09a"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())
    legacy_tables = [
        "catering_orders", "retiring_room_bookings", "tour_bookings",
        "bus_bookings", "flight_bookings", "hotel_bookings",
        "rail_madad_tickets", "loyalty_cards", "loyalty_transactions",
    ]
    for tbl in legacy_tables:
        if tbl in existing:
            op.drop_table(tbl)

    if "bookings" in existing:
        cols = {c["name"] for c in insp.get_columns("bookings")}
        for col in ("loyalty_points_used", "loyalty_points_earned"):
            if col in cols:
                op.drop_column("bookings", col)


def downgrade():
    pass
