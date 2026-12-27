"""add daily user model consistency

Revision ID: 99b855f6ef22
Revises: 5640c9ccecf8
Create Date: 2026-08-09 13:42:32.143400

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '99b855f6ef22'
down_revision: str | Sequence[str] | None = '5640c9ccecf8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_user_model_consistency",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.Column("single_model_sessions", sa.Integer(), nullable=False),
        sa.Column("dominant_family", sa.String(length=40), nullable=False),
        sa.UniqueConstraint("date", "user_email"),
    )
    op.create_index(
        "ix_daily_user_model_consistency_date", "daily_user_model_consistency", ["date"]
    )
    op.create_index(
        "ix_daily_user_model_consistency_user_email",
        "daily_user_model_consistency",
        ["user_email"],
    )


def downgrade() -> None:
    op.drop_table("daily_user_model_consistency")
