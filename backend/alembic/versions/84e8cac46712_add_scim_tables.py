"""add scim tables

Revision ID: 84e8cac46712
Revises: b3f1a2c9d7e4
Create Date: 2026-09-07 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '84e8cac46712'
down_revision: str | Sequence[str] | None = 'b3f1a2c9d7e4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scim_users",
        sa.Column("scim_id", sa.String(length=64), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("user_name", sa.String(length=320), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_scim_users_email", "scim_users", ["email"])
    op.create_table(
        "scim_groups",
        sa.Column("scim_id", sa.String(length=64), primary_key=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_scim_groups_display_name", "scim_groups", ["display_name"], unique=True
    )
    op.create_table(
        "scim_group_members",
        sa.Column("group_scim_id", sa.String(length=64), primary_key=True),
        sa.Column("user_scim_id", sa.String(length=64), primary_key=True),
    )
    op.create_index(
        "ix_scim_group_members_group_scim_id", "scim_group_members", ["group_scim_id"]
    )
    op.create_index(
        "ix_scim_group_members_user_scim_id", "scim_group_members", ["user_scim_id"]
    )


def downgrade() -> None:
    op.drop_table("scim_group_members")
    op.drop_table("scim_groups")
    op.drop_table("scim_users")
