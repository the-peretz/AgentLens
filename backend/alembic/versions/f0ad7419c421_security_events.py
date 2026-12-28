"""Retain minimal security events."""

import sqlalchemy as sa

from alembic import op

revision = "f0ad7419c421"
down_revision = "c52f432739a1"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "security_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(320), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
    )
    op.create_index("ix_security_events_occurred_at_id", "security_events", ["occurred_at", "id"])


def downgrade():
    op.drop_table("security_events")
