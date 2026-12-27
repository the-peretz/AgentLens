"""Give each integration module a new PostgreSQL instance and no local configuration."""

import os
import secrets
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import URL
from testcontainers.community.postgres import PostgresContainer

from alembic import command
from app import db
from app.cache import cache
from app.config import Settings, get_settings

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        # Never read a developer's .env, database password file, PG settings or API keys.
        patch.chdir(tmp_path_factory.mktemp("agentlens"))
        for key in list(os.environ):
            if key.lower() in Settings.model_fields or key.startswith("PG"):
                patch.delenv(key)

        with PostgresContainer(
            "postgres:16-alpine",
            username="tester",
            password=secrets.token_hex(16),
            dbname="dashboard_test",
            driver=None,
        ) as pg:
            url = URL.create(
                "postgresql+psycopg",
                username=pg.username,
                password=pg.password,
                host=pg.get_container_host_ip(),
                port=int(pg.get_exposed_port(5432)),
                database=pg.dbname,
            )
            patch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
            patch.setenv("OIDC_EMAIL_DOMAIN", "example.org")
            patch.setenv("OIDC_ISSUER_URL", "https://login.example.org")
            patch.setenv("PUBLIC_BASE_URL", "https://dashboard.example.org")
            patch.setenv("ADMIN_EMAILS", "admin@example.org")
            patch.setattr(db, "_engine", None)
            get_settings.cache_clear()
            engine = db.get_engine()
            try:
                assert engine.url == url
                command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
                yield engine
            finally:
                engine.dispose()
                cache.clear()
                get_settings.cache_clear()
