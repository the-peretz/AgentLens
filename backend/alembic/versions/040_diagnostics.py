"""Bounded OTLP arrival and rejection counters."""

import sqlalchemy as sa

from alembic import op

revision = "040_diagnostics"
down_revision = "23a7ce0912d8"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "daily_otlp_diagnostics",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("signal", sa.String(8), primary_key=True),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_accepted_at", sa.DateTime(timezone=True)),
        *(
            sa.Column(name, sa.BigInteger(), nullable=False)
            for name in ("exports", "accepted", "rejected", "unsupported", "malformed", "too_large")
        ),
    )


def downgrade():
    op.drop_table("daily_otlp_diagnostics")
