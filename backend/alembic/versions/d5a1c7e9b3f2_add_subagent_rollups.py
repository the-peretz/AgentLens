"""add subagent rollups

Revision ID: d5a1c7e9b3f2
Revises: c8f3e5a7b9d2
Create Date: 2026-11-19 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd5a1c7e9b3f2'
down_revision: str | Sequence[str] | None = 'c8f3e5a7b9d2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_subagent_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("subagent_type", sa.String(length=200), nullable=False),
        sa.Column("repo", sa.String(length=300), nullable=False),
        sa.Column("launches", sa.Integer(), nullable=False),
        sa.Column("completed", sa.Integer(), nullable=False),
        sa.Column("total_duration_ms", sa.BigInteger(), nullable=False),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "subagent_type", "repo"),
    )
    op.create_index("ix_daily_subagent_stats_date", "daily_subagent_stats", ["date"])
    op.create_index(
        "ix_daily_subagent_stats_user_email", "daily_subagent_stats", ["user_email"]
    )
    op.create_index(
        "ix_daily_subagent_stats_subagent_type", "daily_subagent_stats", ["subagent_type"]
    )

    op.create_table(
        "daily_subagent_session_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("repo", sa.String(length=300), nullable=False),
        sa.Column("launches", sa.Integer(), nullable=False),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "repo"),
    )
    op.create_index(
        "ix_daily_subagent_session_stats_date", "daily_subagent_session_stats", ["date"]
    )
    op.create_index(
        "ix_daily_subagent_session_stats_user_email",
        "daily_subagent_session_stats",
        ["user_email"],
    )

    op.create_table(
        "daily_subagent_model_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("subagent_type", sa.String(length=200), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("attribution", sa.String(length=16), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "subagent_type", "model", "attribution"),
    )
    op.create_index(
        "ix_daily_subagent_model_stats_date", "daily_subagent_model_stats", ["date"]
    )
    op.create_index(
        "ix_daily_subagent_model_stats_user_email",
        "daily_subagent_model_stats",
        ["user_email"],
    )
    op.create_index(
        "ix_daily_subagent_model_stats_subagent_type",
        "daily_subagent_model_stats",
        ["subagent_type"],
    )


def downgrade() -> None:
    op.drop_table("daily_subagent_model_stats")
    op.drop_table("daily_subagent_session_stats")
    op.drop_table("daily_subagent_stats")
