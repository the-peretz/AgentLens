"""add daily tool stats

Revision ID: 5640c9ccecf8
Revises: ad116b581a77
Create Date: 2026-08-07 15:49:44.412774

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5640c9ccecf8'
down_revision: Union[str, Sequence[str], None] = 'ad116b581a77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "daily_tool_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("tool_name", sa.String(length=256), nullable=False),
        sa.Column("mcp_server_name", sa.String(length=256), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("successes", sa.Integer(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("accepts", sa.Integer(), nullable=False),
        sa.Column("rejects", sa.Integer(), nullable=False),
        sa.Column("avg_duration_ms", sa.Float(), nullable=False),
        sa.UniqueConstraint("date", "tool_name", "mcp_server_name"),
    )
    op.create_index("ix_daily_tool_stats_date", "daily_tool_stats", ["date"])
    op.create_index("ix_daily_tool_stats_tool_name", "daily_tool_stats", ["tool_name"])
    op.create_index(
        "ix_daily_tool_stats_mcp_server_name", "daily_tool_stats", ["mcp_server_name"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("daily_tool_stats")
