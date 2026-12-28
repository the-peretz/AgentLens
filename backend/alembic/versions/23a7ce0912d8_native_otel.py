"""Retain only normalized Claude telemetry, independent of custom rollups."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "23a7ce0912d8"
down_revision = "f0ad7419c421"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "daily_native_observations",
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signal", sa.String(8), nullable=False),
        sa.Column("name", sa.String(48), nullable=False),
        sa.Column("session_hash", sa.String(64)),
        sa.Column("measures", JSONB(), nullable=False),
    )
    op.create_index("ix_daily_native_observations_date", "daily_native_observations", ["date"])
    op.create_index(
        "ix_daily_native_observations_signal_occurred_at",
        "daily_native_observations",
        ["signal", "occurred_at"],
    )


def downgrade():
    op.drop_table("daily_native_observations")
