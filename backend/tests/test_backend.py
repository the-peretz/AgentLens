"""Exercise the migrated schema, real HTTP boundary and PostgreSQL writes."""

import datetime as dt
import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app import models as m
from app.config import get_settings
from app.retention import prune

ORIGIN = "https://dashboard.example.org"
COLLECTOR = "/api/collector"
UPLOAD = COLLECTOR + "/snapshot"
PAIR = COLLECTOR + "/pair"


def identity(user):
    return {"X-Forwarded-Email": f"{user}@example.org", "Origin": ORIGIN}


def daily(age=0):
    day = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=age)
    return {
        "date": day.isoformat(),
        "provider": "Codex",
        "model": "hidden",
        "records": 1,
        "input_tokens": 23,
        "output_tokens": 17,
    }


@pytest.fixture(scope="module")
def client(database):
    from app.main import create_app

    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as http:
        yield http


def pair(client, user):
    result = client.post(PAIR, headers=identity(user))
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    return result.json()["token"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_new_database_migrates_to_application_schema(database):
    schema = inspect(database)
    assert set(m.Base.metadata.tables) <= set(schema.get_table_names())
    assert {field["name"] for field in schema.get_columns("collector_devices")} == {
        "owner",
        "token_hash",
        "report",
        "updated_at",
        "expires_at",
    }
    assert schema.get_pk_constraint("collector_devices")["constrained_columns"] == ["owner"]


def test_proxy_identity_and_origin_required(client):
    assert client.post(PAIR).status_code == 401
    assert client.post(PAIR, headers={"X-Forwarded-Email": "me@outside.example"}).status_code == 401
    wrong_origin = {**identity("member"), "Origin": "https://outside.example"}
    assert client.post(PAIR, headers=wrong_origin).status_code == 403
    assert client.delete(COLLECTOR, headers=wrong_origin).status_code == 403
    with TestClient(client.app, client=("192.0.2.1", 8080)) as remote:
        assert remote.post(PAIR, headers=identity("member")).status_code == 401


def test_pair_replace_rotate_and_revoke(client, database):
    owner = identity("one")
    token = pair(client, "one")
    with Session(database) as db:
        device = db.get(m.CollectorDevice, "one@example.org")
        assert device.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert client.get(COLLECTOR, headers=bearer(token)).status_code == 401
    for age in [2, 0]:
        report = {"version": 1, "daily": [daily(age)]}
        response = client.post(UPLOAD, json=report, headers=bearer(token))
        assert response.status_code == 200
        result = client.get(COLLECTOR, headers=owner)
        assert result.json()["report"] == report
        assert token not in result.text
    assert client.get(COLLECTOR, headers=identity("other")).json() == {"paired": False}
    client.delete(COLLECTOR, headers=identity("other"))
    assert client.get(COLLECTOR, headers=owner).json()["report"] == report
    replacement = pair(client, "one")
    assert replacement != token
    assert client.get(COLLECTOR, headers=owner).json()["report"] is None
    assert client.post(UPLOAD, json=report, headers=bearer(token)).status_code == 401
    assert client.delete(COLLECTOR, headers=owner).json() == {"paired": False}
    assert client.post(UPLOAD, json=report, headers=bearer(replacement)).status_code == 401


def test_expired_token_rejected_before_parsing(client, database):
    token = pair(client, "expired")
    with Session(database) as db, db.begin():
        device = db.get(m.CollectorDevice, "expired@example.org")
        device.expires_at = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    assert client.post(UPLOAD, content=b"bad json", headers=bearer(token)).status_code == 401
    assert client.get(COLLECTOR, headers=identity("expired")).json() == {"paired": False}


def test_invalid_snapshots_do_not_overwrite_personal_totals(client):
    user = "validation"
    headers = bearer(pair(client, user))
    row = daily()
    report = {"version": 1, "daily": [row]}
    assert client.post(UPLOAD, headers=headers, json=report).status_code == 200
    for invalid in [
        [row, row],
        [daily(90)],
        [daily(-1)],
        [],
        [dict(row, model="private-label")],
        [dict(row, prompt="sensitive text")],
        [dict(row, input_tokens=-1)],
        [dict(row, output_tokens=2**53)],
        [dict(row, records="1")],
    ]:
        response = client.post(UPLOAD, headers=headers, json={"version": 1, "daily": invalid})
        assert response.status_code == 422
        assert "sensitive text" not in response.text
    assert client.post(UPLOAD, headers=headers, content=b"x" * 65537).status_code == 413
    assert client.get(COLLECTOR, headers=identity(user)).json()["report"] == report


def test_retention_on_upload_and_read(client, database, monkeypatch):
    token = pair(client, "limited")
    monkeypatch.setattr(get_settings(), "retention_days", 7)
    report = {"version": 1, "daily": [daily(7), daily(6), daily(0)]}
    assert client.post(UPLOAD, headers=bearer(token), json=report).status_code == 200
    with Session(database) as db:
        saved = db.get(m.CollectorDevice, "limited@example.org").report
        assert saved["daily"] == report["daily"][1:]
    monkeypatch.setattr(get_settings(), "retention_days", 1)
    read = client.get(COLLECTOR, headers=identity("limited"))
    assert read.json()["report"]["daily"] == report["daily"][2:]


def test_cleanup_boundary_foreign_keys_and_directory(database, monkeypatch):
    now = dt.datetime.now(dt.UTC)
    first = now.date() - dt.timedelta(days=6)
    monkeypatch.setattr("app.retention.cutoff", lambda days: first)
    midnight = dt.datetime.combine(first, dt.time.min)
    before = midnight - dt.timedelta(microseconds=1)
    email = "retention@example.org"
    rows = [daily(7), daily(6)]
    with Session(database) as db, db.begin():
        db.add(m.OrgMember(email=email, updated_at=before))
        for when in (before, midnight):
            db.add(m.DailyUserStats(date=when.date(), user_email=email))
            upload = m.ExtraUsageUpload(org_name="Example", window_days=7, uploaded_at=when)
            db.add(upload)
            db.flush()
            db.add(m.ExtraUsageRow(upload_id=upload.id, email=email))
        db.add(
            m.CollectorDevice(
                owner=email,
                expires_at=now + dt.timedelta(days=1),
                token_hash="a" * 64,
                report={"version": 1, "daily": rows},
            )
        )
    prune(0)
    with database.begin() as connection:
        # Another replica already owns this transaction-scoped job.
        connection.execute(text("SELECT pg_advisory_xact_lock(473180251)"))
        prune(7)
        assert len(connection.execute(select(m.ExtraUsageRow)).all()) == 2
    prune(7)
    prune(7)
    with Session(database) as db:
        dates = select(m.DailyUserStats.date).where(m.DailyUserStats.user_email == email)
        assert db.scalars(dates).all() == [first]
        upload = db.scalars(select(m.ExtraUsageUpload)).one()
        assert upload.uploaded_at == midnight
        assert db.scalars(select(m.ExtraUsageRow.upload_id)).all() == [upload.id]
        assert db.get(m.OrgMember, email) is not None
        assert db.get(m.CollectorDevice, email).report["daily"] == rows[1:]


def test_overview_role_based_cost_visibility(client, database):
    day = dt.date.today() - dt.timedelta(days=1)
    with Session(database) as db, db.begin():
        db.add(
            m.DailyUserStats(
                date=day,
                user_email="analytics@example.org",
                cost_usd=12.5,
                input_tokens=73,
            )
        )
    params = {"from": day.isoformat(), "to": day.isoformat()}
    for user, trend in [
        ("admin", [{"date": day.isoformat(), "cost_usd": 12.5}]),
        ("analyst", None),
    ]:
        result = client.get("/api/overview", params=params, headers=identity(user))
        assert result.status_code == 200
        assert result.json()["kpis"]["input_tokens"] == 73
        assert result.json()["cost_trend"] == trend
