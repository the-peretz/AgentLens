"""Role boundaries, SCIM provisioning, security history, posture windows and downloads."""

import csv
import datetime as dt
import io
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app.config import get_settings
from app.exporting import Column, csv_stream

ORIGIN = "https://dashboard.example.org"
AUDIT = "/api/security/audit"
SCIM = {"Authorization": "Bearer scim-test-value"}
TODAY = dt.datetime.now(dt.UTC).date()


def identity(user):
    return {"X-Forwarded-Email": f"{user}@example.org", "Origin": ORIGIN}


ADMIN = identity("admin")
MEMBER = identity("member")
SECURITY = identity("security")


@pytest.fixture(scope="module")
def client(database):
    from app.main import create_app

    with pytest.MonkeyPatch.context() as patch:
        settings = get_settings()
        patch.setattr(settings, "scim_enabled", True)
        patch.setattr(settings, "scim_bearer_token", "scim-test-value")
        patch.setattr(settings, "ingest_bearer_token", "ingest-test-value")
        patch.setattr(settings, "security_emails", "security@example.org")
        patch.setattr(settings, "security_internal_domains", "example.org")
        with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as http:
            yield http


@contextmanager
def rows(database, *records):
    """Insert records and remove every row of their tables afterwards."""
    tables = {type(r) for r in records}
    with Session(database) as db, db.begin():
        db.add_all(records)
    try:
        yield
    finally:
        with Session(database) as db, db.begin():
            for table in tables:
                db.execute(delete(table))


@pytest.fixture
def clean(database):
    def wipe():
        with Session(database) as db, db.begin():
            for table in (m.ScimGroupMember, m.ScimGroup, m.ScimUser, m.SecurityEvent):
                db.execute(delete(table))

    wipe()
    yield
    wipe()


# --- seat roster ---------------------------------------------------------------


def test_seat_roster_requires_admin(client):
    path = "/api/seats/adoption"
    assert client.get(path, headers=MEMBER).status_code == 403
    assert client.get(path, headers=SECURITY).status_code == 403
    assert client.get(path, headers=ADMIN).status_code == 200
