"""add scim_users.deactivated_at

Revision ID: f1c3a9e2b7d4
Revises: d2b7e5a1c3f0
Create Date: 2026-10-16 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f1c3a9e2b7d4"
down_revision: Union[str, Sequence[str], None] = "d2b7e5a1c3f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Nullable with no backfill: rows already inactive keep NULL, since the
    # time they were deactivated was never recorded.
    op.add_column(
        "scim_users",
        sa.Column("deactivated_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("scim_users", "deactivated_at")
