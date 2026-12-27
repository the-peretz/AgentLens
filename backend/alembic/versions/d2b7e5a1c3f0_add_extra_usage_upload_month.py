"""add extra_usage_uploads.month, make window_days nullable

Revision ID: d2b7e5a1c3f0
Revises: 7a81e2bc40df
Create Date: 2026-10-01 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d2b7e5a1c3f0"
down_revision: Union[str, Sequence[str], None] = "7a81e2bc40df"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Nullable with no backfill: every existing row is a window upload and
    # keeps its window_days; month is NULL for all of them.
    op.add_column("extra_usage_uploads", sa.Column("month", sa.Date(), nullable=True))
    op.create_index(
        "ix_extra_usage_uploads_month", "extra_usage_uploads", ["month"]
    )
    # batch_alter_table so the same migration also applies on SQLite.
    with op.batch_alter_table("extra_usage_uploads") as batch:
        batch.alter_column("window_days", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    # Month uploads have no window_days; they cannot survive NOT NULL.
    op.execute("DELETE FROM extra_usage_rows WHERE upload_id IN "
               "(SELECT id FROM extra_usage_uploads WHERE window_days IS NULL)")
    op.execute("DELETE FROM extra_usage_uploads WHERE window_days IS NULL")
    with op.batch_alter_table("extra_usage_uploads") as batch:
        batch.alter_column("window_days", existing_type=sa.Integer(), nullable=False)
    op.drop_index("ix_extra_usage_uploads_month", table_name="extra_usage_uploads")
    op.drop_column("extra_usage_uploads", "month")
