"""add multi seat tables

Revision ID: 7a81e2bc40df
Revises: c4f8a2d1e907
Create Date: 2026-09-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "7a81e2bc40df"
down_revision: Union[str, Sequence[str], None] = "c4f8a2d1e907"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "daily_org_usage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=255), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("cli_requests", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_creation_tokens", sa.BigInteger(), nullable=False),
        sa.Column("limit_errors", sa.Integer(), nullable=False),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.Column("first_ts", sa.DateTime(), nullable=False),
        sa.Column("last_ts", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("date", "user_email", "org_id"),
    )
    op.create_index(op.f("ix_daily_org_usage_date"), "daily_org_usage", ["date"], unique=False)
    op.create_index(op.f("ix_daily_org_usage_user_email"), "daily_org_usage", ["user_email"], unique=False)
    op.create_table(
        "org_switches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=255), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("from_org", sa.String(length=36), nullable=False),
        sa.Column("to_org", sa.String(length=36), nullable=False),
        sa.Column("limit_driven", sa.Boolean(), nullable=False),
        sa.Column("limit_kind", sa.String(length=20), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_org_switches_date"), "org_switches", ["date"], unique=False)
    op.create_table(
        "claude_orgs",
        sa.Column("org_uuid", sa.String(length=36), nullable=False),
        sa.Column("team_name", sa.String(length=255), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("org_uuid"),
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_org_switches_date"), table_name="org_switches")
    op.drop_table("org_switches")
    op.drop_index(op.f("ix_daily_org_usage_user_email"), table_name="daily_org_usage")
    op.drop_index(op.f("ix_daily_org_usage_date"), table_name="daily_org_usage")
    op.drop_table("daily_org_usage")
    op.drop_table("claude_orgs")
