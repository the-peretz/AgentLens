"""add claude pull requests, session model usage and session activity

Revision ID: 7c4e1b9a5d28
Revises: f1c3a9e2b7d4
Create Date: 2026-10-23 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '7c4e1b9a5d28'
down_revision: str | Sequence[str] | None = 'f1c3a9e2b7d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "claude_pull_requests",
        sa.Column("pr_url", sa.String(length=500), primary_key=True),
        sa.Column("repo", sa.String(length=300), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("head_branch", sa.String(length=300), nullable=False),
        sa.Column("base_branch", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("session_id", sa.String(length=100), nullable=False),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("github_login", sa.String(length=100), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
    )
    op.create_index(
        "ix_claude_pull_requests_repo", "claude_pull_requests", ["repo"]
    )
    op.create_index(
        "ix_claude_pull_requests_created_at", "claude_pull_requests", ["created_at"]
    )
    op.create_index(
        "ix_claude_pull_requests_session_id", "claude_pull_requests", ["session_id"]
    )
    op.create_index(
        "ix_claude_pull_requests_user_email", "claude_pull_requests", ["user_email"]
    )

    op.create_table(
        "session_model_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.String(length=100), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_creation_tokens", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("session_id", "model"),
    )
    op.create_index(
        "ix_session_model_usage_session_id", "session_model_usage", ["session_id"]
    )

    op.create_table(
        "session_activity",
        sa.Column("session_id", sa.String(length=100), primary_key=True),
        sa.Column("active_user_seconds", sa.BigInteger(), nullable=False),
        sa.Column("active_cli_seconds", sa.BigInteger(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("session_activity")
    op.drop_table("session_model_usage")
    op.drop_table("claude_pull_requests")
