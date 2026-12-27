"""add extra usage tables

Revision ID: a4466545576e
Revises: ac2e7ecb6656
Create Date: 2026-07-30 21:06:23.920240

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a4466545576e'
down_revision: str | Sequence[str] | None = 'ac2e7ecb6656'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extra_usage_uploads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_name", sa.String(length=100), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_extra_usage_uploads_org_name", "extra_usage_uploads", ["org_name"]
    )
    op.create_index(
        "ix_extra_usage_uploads_window_days", "extra_usage_uploads", ["window_days"]
    )
    op.create_table(
        "extra_usage_rows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "upload_id",
            sa.Integer(),
            sa.ForeignKey("extra_usage_uploads.id"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=40), nullable=False),
        sa.Column("seat_tier", sa.String(length=40), nullable=False),
        sa.Column("last_active", sa.Date(), nullable=True),
        sa.Column("days_active", sa.Integer(), nullable=False),
        sa.Column("chats", sa.Integer(), nullable=False),
        sa.Column("messages", sa.Integer(), nullable=False),
        sa.Column("projects_created", sa.Integer(), nullable=False),
        sa.Column("projects_used", sa.Integer(), nullable=False),
        sa.Column("pull_requests", sa.Integer(), nullable=False),
        sa.Column("code_sessions", sa.Integer(), nullable=False),
        sa.Column("file_edits", sa.Integer(), nullable=False),
        sa.Column("cowork_sessions", sa.Integer(), nullable=False),
        sa.Column("cowork_messages", sa.Integer(), nullable=False),
        sa.Column("artifacts_created", sa.Integer(), nullable=False),
        sa.Column("spend_usd", sa.Float(), nullable=False),
    )
    op.create_index("ix_extra_usage_rows_upload_id", "extra_usage_rows", ["upload_id"])
    op.create_index("ix_extra_usage_rows_email", "extra_usage_rows", ["email"])


def downgrade() -> None:
    op.drop_table("extra_usage_rows")
    op.drop_table("extra_usage_uploads")
