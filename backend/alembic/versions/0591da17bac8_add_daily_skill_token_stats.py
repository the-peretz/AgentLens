"""add daily skill token stats

Revision ID: 0591da17bac8
Revises: cbbf828d653b
Create Date: 2026-07-31 11:32:07.501025

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0591da17bac8'
down_revision: str | Sequence[str] | None = 'cbbf828d653b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_skill_token_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("skill_name", sa.String(length=200), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("turns", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.UniqueConstraint("date", "skill_name", "user_email"),
    )
    op.create_index(
        "ix_daily_skill_token_stats_date", "daily_skill_token_stats", ["date"]
    )
    op.create_index(
        "ix_daily_skill_token_stats_skill_name",
        "daily_skill_token_stats",
        ["skill_name"],
    )
    op.create_index(
        "ix_daily_skill_token_stats_user_email",
        "daily_skill_token_stats",
        ["user_email"],
    )


def downgrade() -> None:
    op.drop_table("daily_skill_token_stats")
