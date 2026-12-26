"""add_archived_fields_to_booking

Revision ID: 06b304215926
Revises:
Create Date: 2026-01-01 00:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "06b304215926"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "bookings" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("bookings")}
        if "is_archived" not in cols:
            op.add_column(
                "bookings",
                sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
            )
        if "archived_at" not in cols:
            op.add_column("bookings", sa.Column("archived_at", sa.DateTime(), nullable=True))


def downgrade():
    pass
