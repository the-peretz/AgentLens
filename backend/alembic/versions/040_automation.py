"""Singleton workspace automation settings and at-most-once delivery slots."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "040_automation"
down_revision = "040_diagnostics"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "automation_preferences",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("preferences", JSONB(), nullable=False),
        sa.Column("alert_email_since", sa.DateTime(timezone=True)),
        sa.Column("alert_slack_since", sa.DateTime(timezone=True)),
        sa.CheckConstraint("id = 1"),
    )
    op.create_table(
        "automation_deliveries",
        sa.Column("kind", sa.String(10), primary_key=True),
        sa.Column("period", sa.String(10), primary_key=True),
        sa.Column("channel", sa.String(5), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(7), nullable=False),
    )


def downgrade():
    op.drop_table("automation_deliveries")
    op.drop_table("automation_preferences")
