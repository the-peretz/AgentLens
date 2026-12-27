"""One replaceable personal snapshot per paired account."""
import sqlalchemy as sa
from alembic import op

revision = "e923ba13ff45"
down_revision = "d5a1c7e9b3f2"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "collector_devices",
        sa.Column("owner", sa.String(320), primary_key=True),
        sa.Column("token_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.Column("report", sa.JSON()),
    )


def downgrade():
    op.drop_table("collector_devices")
