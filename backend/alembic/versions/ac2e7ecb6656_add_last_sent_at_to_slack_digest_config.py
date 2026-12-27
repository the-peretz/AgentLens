"""add last_sent_at to slack_digest_config

Revision ID: ac2e7ecb6656
Revises: e398023d54fd
Create Date: 2026-07-30 11:02:58.878761

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'ac2e7ecb6656'
down_revision: str | Sequence[str] | None = 'e398023d54fd'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("slack_digest_config", sa.Column("last_sent_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("slack_digest_config", "last_sent_at")
