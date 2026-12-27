"""key session model usage and session activity by day

Revision ID: a3d9f5c1e7b2
Revises: 7c4e1b9a5d28
Create Date: 2026-10-24 10:00:00.000000

Both tables held one row per session, which undercounts a resumed session
whose spans run over many days. They now hold one row per (day, session[,
model]). The old rows have no day to carry over, so both tables are emptied
and the rollup re-backfills them. The session_breakdown run records go too, so
the nightly retry does not treat the emptied days as completed.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a3d9f5c1e7b2'
down_revision: str | Sequence[str] | None = '7c4e1b9a5d28'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _create_old_tables() -> None:
    op.create_table(
        "session_model_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.String(length=100), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_creation_tokens", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("session_id", "model"),
    )
    op.create_index(
        "ix_session_model_usage_session_id", "session_model_usage", ["session_id"]
    )
    op.create_table(
        "session_activity",
        sa.Column("session_id", sa.String(length=100), primary_key=True),
        sa.Column("active_user_seconds", sa.BigInteger(), nullable=False),
        sa.Column("active_cli_seconds", sa.BigInteger(), nullable=False),
    )


def _create_new_tables() -> None:
    op.create_table(
        "session_model_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("session_id", sa.String(length=100), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_creation_tokens", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("date", "session_id", "model"),
    )
    op.create_index("ix_session_model_usage_date", "session_model_usage", ["date"])
    op.create_index(
        "ix_session_model_usage_session_id", "session_model_usage", ["session_id"]
    )
    op.create_table(
        "session_activity",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("session_id", sa.String(length=100), primary_key=True),
        sa.Column("active_user_seconds", sa.BigInteger(), nullable=False),
        sa.Column("active_cli_seconds", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_session_activity_session_id", "session_activity", ["session_id"])


def upgrade() -> None:
    # Empty first so the swap is explicit about discarding the old rows.
    op.execute("DELETE FROM session_activity")
    op.execute("DELETE FROM session_model_usage")
    # The usage rows these records vouch for are gone: without this, a nightly
    # run that goes before the backfill treats those days as already done.
    op.execute("DELETE FROM rollup_runs WHERE job = 'session_breakdown'")
    op.drop_table("session_activity")
    op.drop_table("session_model_usage")
    _create_new_tables()


def downgrade() -> None:
    # The session_breakdown rollup_runs rows deleted by upgrade() are not
    # restored: they only gate the nightly retry, and the rollup rebuilds them.
    op.execute("DELETE FROM session_activity")
    op.execute("DELETE FROM session_model_usage")
    op.drop_index("ix_session_activity_session_id", table_name="session_activity")
    op.drop_table("session_activity")
    op.drop_table("session_model_usage")
    _create_old_tables()
