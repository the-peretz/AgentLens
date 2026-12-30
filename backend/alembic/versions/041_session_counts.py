"""Per-day session counters, a per-user session index, and no repeated org switches."""

import sqlalchemy as sa

from alembic import op

revision = "041_session_counts"
down_revision = "040_automation"
branch_labels = depends_on = None


def upgrade():
    # Starts empty: stored summaries never held per-day counts to copy from.
    op.create_table(
        "daily_session_counts",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("session_id", sa.String(100), primary_key=True),
        sa.Column("prompts", sa.Integer(), nullable=False),
        sa.Column("tool_calls", sa.Integer(), nullable=False),
        sa.Column("api_errors", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_daily_session_counts_session_id", "daily_session_counts", ["session_id"]
    )
    op.create_index(
        "ix_session_summaries_user_email_started_at",
        "session_summaries",
        ["user_email", sa.text("started_at DESC NULLS LAST")],
    )
    # Overlapping rollups could store a switch twice; keep the first copy.
    op.execute(
        "DELETE FROM org_switches a USING org_switches b WHERE a.id > b.id"
        " AND a.date = b.date AND a.user_email = b.user_email AND a.ts = b.ts"
        " AND a.from_org = b.from_org AND a.to_org = b.to_org"
        " AND a.limit_driven = b.limit_driven"
        " AND a.limit_kind IS NOT DISTINCT FROM b.limit_kind"
    )


def downgrade():
    op.drop_index("ix_session_summaries_user_email_started_at", "session_summaries")
    op.drop_table("daily_session_counts")
