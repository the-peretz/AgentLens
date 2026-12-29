"""Exercise the upgrade and rollback on an isolated database containing 0.3 telemetry."""

import datetime as dt
from pathlib import Path

from alembic.config import Config
from sqlalchemy import insert, select

from alembic import command
from app.models import NativeObservation


def test_workspace_upgrade_keeps_native_observations(database):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    previous = "23a7ce0912d8"
    command.downgrade(config, previous)
    now = dt.datetime.now(dt.UTC)
    with database.begin() as conn:
        conn.execute(
            insert(NativeObservation).values(
                fingerprint="a" * 64,
                date=now.date(),
                occurred_at=now,
                signal="logs",
                name="api_request",
                measures={"cost_usd": 0, "requests": 1},
            )
        )
    for migrate, target in (
        (command.upgrade, "head"),
        (command.downgrade, previous),
        (command.upgrade, "head"),
    ):
        migrate(config, target)
        with database.connect() as conn:
            assert conn.execute(select(NativeObservation.measures)).scalar_one() == {
                "cost_usd": 0,
                "requests": 1,
            }
