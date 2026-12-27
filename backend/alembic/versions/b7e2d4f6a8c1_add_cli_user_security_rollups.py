"""add cli per-user security rollups

Revision ID: b7e2d4f6a8c1
Revises: a3d9f5c1e7b2
Create Date: 2026-11-05 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b7e2d4f6a8c1'
down_revision: str | Sequence[str] | None = 'a3d9f5c1e7b2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_user_tool_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("tool_name", sa.String(length=256), nullable=False),
        sa.Column("mcp_server_name", sa.String(length=256), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("accepts", sa.Integer(), nullable=False),
        sa.Column("rejects", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "tool_name", "mcp_server_name"),
    )
    op.create_index(
        "ix_daily_user_tool_stats_date", "daily_user_tool_stats", ["date"]
    )
    op.create_index(
        "ix_daily_user_tool_stats_user_email", "daily_user_tool_stats", ["user_email"]
    )
    op.create_table(
        "daily_user_command_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("family", sa.String(length=32), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("prod_hint_calls", sa.Integer(), nullable=False),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "family"),
    )
    op.create_index(
        "ix_daily_user_command_stats_date", "daily_user_command_stats", ["date"]
    )
    op.create_index(
        "ix_daily_user_command_stats_user_email",
        "daily_user_command_stats",
        ["user_email"],
    )


def downgrade() -> None:
    op.drop_table("daily_user_command_stats")
    op.drop_table("daily_user_tool_stats")
