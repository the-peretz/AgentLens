"""add extra usage budget snapshots

Revision ID: 91cd51e2d331
Revises: 84e8cac46712
Create Date: 2026-09-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "91cd51e2d331"
down_revision: Union[str, None] = "84e8cac46712"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "extra_usage_budget_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_name", sa.String(length=100), nullable=False),
        sa.Column("captured_at", sa.DateTime(), nullable=False),
        sa.Column("period", sa.String(length=40), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("used_credits", sa.Integer(), nullable=False),
        sa.Column("monthly_credit_limit", sa.Integer(), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("out_of_credits", sa.Boolean(), nullable=False),
        sa.Column("raw", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_extra_usage_budget_snapshots_org_name"),
        "extra_usage_budget_snapshots",
        ["org_name"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_extra_usage_budget_snapshots_org_name"),
        table_name="extra_usage_budget_snapshots",
    )
    op.drop_table("extra_usage_budget_snapshots")
