"""add daily mcp user stats

Revision ID: b3f1a2c9d7e4
Revises: 99b855f6ef22
Create Date: 2026-08-12 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b3f1a2c9d7e4'
down_revision: str | Sequence[str] | None = '99b855f6ef22'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_mcp_user_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("server_name", sa.String(length=200), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("connections", sa.Integer(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "server_name", "user_email"),
    )
    op.create_index(
        "ix_daily_mcp_user_stats_date", "daily_mcp_user_stats", ["date"]
    )
    op.create_index(
        "ix_daily_mcp_user_stats_server_name",
        "daily_mcp_user_stats",
        ["server_name"],
    )
    op.create_index(
        "ix_daily_mcp_user_stats_user_email",
        "daily_mcp_user_stats",
        ["user_email"],
    )


def downgrade() -> None:
    op.drop_table("daily_mcp_user_stats")
