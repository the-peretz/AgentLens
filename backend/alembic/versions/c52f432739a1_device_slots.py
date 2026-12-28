"""Allow up to five independent collector devices per account."""

import sqlalchemy as sa
from alembic import op

revision = "c52f432739a1"
down_revision = "e923ba13ff45"
branch_labels = depends_on = None


def upgrade():
    op.add_column("collector_devices", sa.Column("slot", sa.Integer(), nullable=False, server_default="1"))
    op.create_check_constraint("ck_collector_device_slot", "collector_devices", "slot BETWEEN 1 AND 5")
    op.drop_constraint("collector_devices_pkey", "collector_devices", type_="primary")
    op.create_primary_key("collector_devices_pkey", "collector_devices", ["owner", "slot"])


def downgrade():
    op.execute("LOCK TABLE collector_devices IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT 1 FROM collector_devices WHERE slot <> 1 LIMIT 1")):
        raise RuntimeError("Revoke devices in slots 2–5 before downgrading")
    op.drop_constraint("collector_devices_pkey", "collector_devices", type_="primary")
    op.create_primary_key("collector_devices_pkey", "collector_devices", ["owner"])
    op.drop_constraint("ck_collector_device_slot", "collector_devices", type_="check")
    op.drop_column("collector_devices", "slot")
