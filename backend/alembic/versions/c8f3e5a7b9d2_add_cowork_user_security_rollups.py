"""add cowork per-user security rollups

Revision ID: c8f3e5a7b9d2
Revises: b7e2d4f6a8c1
Create Date: 2026-11-05 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c8f3e5a7b9d2'
down_revision: str | Sequence[str] | None = 'b7e2d4f6a8c1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_cowork_user_tool_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("tool_name", sa.String(length=256), nullable=False),
        sa.Column("results", sa.Integer(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("accepted", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "tool_name"),
    )
    op.create_index(
        "ix_daily_cowork_user_tool_stats_date", "daily_cowork_user_tool_stats", ["date"]
    )
    op.create_index(
        "ix_daily_cowork_user_tool_stats_user_email",
        "daily_cowork_user_tool_stats",
        ["user_email"],
    )
    op.create_table(
        "daily_cowork_user_hook_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("hook_name", sa.String(length=512), nullable=False),
        sa.Column("managed_only", sa.Boolean(), nullable=False),
        sa.Column("executions", sa.Integer(), nullable=False),
        sa.Column("blocking_errors", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "user_email", "hook_name", "managed_only"),
    )
    op.create_index(
        "ix_daily_cowork_user_hook_stats_date", "daily_cowork_user_hook_stats", ["date"]
    )
    op.create_index(
        "ix_daily_cowork_user_hook_stats_user_email",
        "daily_cowork_user_hook_stats",
        ["user_email"],
    )
    op.create_table(
        "daily_cowork_user_mcp_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("server_name", sa.String(length=256), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("connections", sa.Integer(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "server_name", "user_email"),
    )
    op.create_index(
        "ix_daily_cowork_user_mcp_stats_date", "daily_cowork_user_mcp_stats", ["date"]
    )
    op.create_index(
        "ix_daily_cowork_user_mcp_stats_server_name",
        "daily_cowork_user_mcp_stats",
        ["server_name"],
    )
    op.create_index(
        "ix_daily_cowork_user_mcp_stats_user_email",
        "daily_cowork_user_mcp_stats",
        ["user_email"],
    )


def downgrade() -> None:
    op.drop_table("daily_cowork_user_mcp_stats")
    op.drop_table("daily_cowork_user_hook_stats")
    op.drop_table("daily_cowork_user_tool_stats")
