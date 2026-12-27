"""add daily repo impact stats

Revision ID: cbbf828d653b
Revises: a4466545576e
Create Date: 2026-07-31 10:21:13.177618

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'cbbf828d653b'
down_revision: str | Sequence[str] | None = 'a4466545576e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_repo_impact_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("repo", sa.String(length=300), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("loc_added", sa.BigInteger(), nullable=False),
        sa.Column("loc_removed", sa.BigInteger(), nullable=False),
        sa.Column("commits", sa.Integer(), nullable=False),
        sa.Column("prs_created", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "repo", "user_email"),
    )
    op.create_index(
        "ix_daily_repo_impact_stats_date", "daily_repo_impact_stats", ["date"]
    )
    op.create_index(
        "ix_daily_repo_impact_stats_repo", "daily_repo_impact_stats", ["repo"]
    )
    op.create_index(
        "ix_daily_repo_impact_stats_user_email",
        "daily_repo_impact_stats",
        ["user_email"],
    )


def downgrade() -> None:
    op.drop_table("daily_repo_impact_stats")
