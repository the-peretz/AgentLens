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
        "slot",
        "token_hash",
        "report",
        "updated_at",
        "expires_at",
    }
    assert schema.get_pk_constraint("collector_devices")["constrained_columns"] == ["owner", "slot"]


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
        device = db.get(m.CollectorDevice, ("one@example.org", 1))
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


def test_device_slots_isolate_reports_and_credentials(client):
    owner = identity("multi")
    other = identity("neighbor")
    second = COLLECTOR + "?slot=2"
    first_token = pair(client, "multi")
    first = {"version": 1, "daily": [daily()]}
    assert client.post(UPLOAD, json=first, headers=bearer(first_token)).status_code == 200
    assert client.get(second, headers=owner).json() == {"paired": False}
    token = client.post(PAIR + "?slot=2", headers=owner).json()["token"]
    report = {"version": 1, "daily": [daily(1)]}
    assert client.post(UPLOAD, json=report, headers=bearer(token)).status_code == 200
    assert client.get(second, headers=other).json() == {"paired": False}
    client.delete(second, headers=other)
    assert client.get(second, headers=owner).json()["report"] == report
    assert client.get(COLLECTOR + "?slot=1", headers=owner).json()["report"] == first

    rotated = client.post(PAIR + "?slot=2", headers=owner).json()["token"]
    assert client.get(second, headers=owner).json()["report"] is None
    assert client.post(UPLOAD, json=report, headers=bearer(token)).status_code == 401
    assert client.post(UPLOAD, json=report, headers=bearer(rotated)).status_code == 200
    assert client.delete(second, headers=owner).json() == {"paired": False}
    assert client.post(UPLOAD, json=report, headers=bearer(rotated)).status_code == 401
    assert client.get(COLLECTOR, headers=owner).json()["report"] == first
    assert client.post(UPLOAD, json=first, headers=bearer(first_token)).status_code == 200


@pytest.mark.parametrize("slot", [0, 6, "bad"])
def test_invalid_device_slots(client, slot):
    for request, path in [(client.post, PAIR), (client.get, COLLECTOR), (client.delete, COLLECTOR)]:
        assert request(path, params={"slot": slot}, headers=identity("invalid")).status_code == 422


def test_expired_token_rejected_before_parsing(client, database):
    token = pair(client, "expired")
    with Session(database) as db, db.begin():
        device = db.get(m.CollectorDevice, ("expired@example.org", 1))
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
        saved = db.get(m.CollectorDevice, ("limited@example.org", 1)).report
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
        assert db.get(m.CollectorDevice, (email, 1)).report["daily"] == rows[1:]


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


def test_operations_access(client):
    path = "/api/overview/operations"
    assert client.get(path, headers=identity("member")).status_code == 403
    result = client.get(path, headers=identity("admin"))
    assert result.status_code == 200
    assert dt.datetime.fromisoformat(result.json()["as_of"]).tzinfo == dt.UTC
    assert result.json()["budget"]["state"] == "off"
    assert "@example.org" not in result.text


@pytest.mark.parametrize("value", ["-1", "NaN", "Infinity", "1e309", "1.001"])
def test_operations_invalid_budget(database, monkeypatch, value):
    from pydantic import ValidationError

    from app.config import Settings

    monkeypatch.setenv("MONTHLY_CLI_BUDGET_USD", value)
    with pytest.raises(ValidationError, match="monthly_cli_budget_usd"):
        Settings()


def test_operations_summary(database):
    from decimal import Decimal

    from app.services.operations import operations_summary

    now = dt.datetime(2100, 3, 5, 12, tzinfo=dt.UTC)
    day = dt.timedelta(days=1)
    first = now.date().replace(day=1)
    with Session(database) as db:
        assert operations_summary(db, now, Decimal(0))["last_rollup"] is None
        for offset, job, status in [
            (-1, "users", "completed"),
            (0, "users", "completed"),
            (1, "users", "failed"),
            (2, "models", "completed"),
            (4, "users", "completed"),
        ]:
            db.add(
                m.RollupRun(run_date=first + offset * day, job=job, status=status, error="secret")
            )
        for offset, cost in [(-1, 100), (0, 1.255), (2, 1.145), (4, 100)]:
            db.add(
                m.DailyUserStats(
                    date=first + offset * day, user_email="private@example.org", cost_usd=cost
                )
            )
        for index, updated in enumerate([now - day, now - 2 * day, None, now]):
            db.add(
                m.CollectorDevice(
                    owner=f"private{index}@example.org",
                    token_hash=str(index) * 64,
                    updated_at=updated,
                    expires_at=now if index == 3 else now + day,
                    report={"secret": True},
                )
            )
        db.flush()
        assert operations_summary(db, now, Decimal("3")) == {
            "as_of": now.isoformat(),
            "last_rollup": "2100-03-01",
            "completed_days": 1,
            "expected_days": 4,
            "failed_days": 1,
            "collectors": {"recent": 1, "stale": 1, "waiting": 1},
            "budget": {"spent_usd": 2.4, "limit_usd": 3, "state": "warning"},
        }
        for limit, state in [("0", "off"), ("3.01", "normal"), ("2.40", "reached")]:
            assert operations_summary(db, now, Decimal(limit))["budget"]["state"] == state
        rollover = operations_summary(db, now.replace(day=1), Decimal("3"))
        assert rollover["last_rollup"] == "2100-02-28"
        assert (
            rollover["completed_days"] == rollover["expected_days"] == rollover["failed_days"] == 0
        )
        assert rollover["budget"]["spent_usd"] == 0
        assert rollover["budget"]["measured"] is False
        later = now.replace(month=4)
        db.add(m.DailyUserStats(date=later.date() - day, user_email="zero@example.org", cost_usd=0))
        db.flush()
        assert operations_summary(db, later, Decimal(0))["budget"]["measured"] is False
        db.rollback()


AUDIT = "/api/security/audit"


@pytest.fixture
def security(monkeypatch):
    monkeypatch.setattr(get_settings(), "security_emails", "security@example.org")
    return identity("security")


def test_audit_permissions_and_safe_events(client, security, monkeypatch):
    for viewer in ("member", "admin"):
        assert client.get(AUDIT, headers=identity(viewer)).status_code == 403
    before = client.get(AUDIT, headers=security).json()["events"]
    assert client.post(PAIR).status_code == 401
    assert client.post(PAIR, headers={**identity("member"), "Origin": "invalid"}).status_code == 403
    assert client.get("/api/export/private-path", headers=security).status_code == 404
    token = pair(client, "AUDITED")
    actor = identity("audited")
    assert client.delete(COLLECTOR, headers=actor).status_code == 200
    assert client.post("/api/seats/upload", headers=actor).status_code == 403
    assert client.post("/api/extra-usage/upload", headers=actor).status_code == 403
    monkeypatch.setattr(get_settings(), "ingest_bearer_token", "valid")
    spoof = {**identity("spoofed"), **bearer(token)}
    assert (
        client.post(
            "/api/ingest/budget?secret=query-secret",
            headers=spoof,
            json={"secret": "payload-secret"},
        ).status_code
        == 401
    )
    assert client.get("/api/export/users", headers=bearer(token)).status_code == 401
    path = "/api/export/users?from=2026-01-01&to=2026-01-02"
    assert client.get(path, headers=actor).status_code == 200
    response = client.get(AUDIT, headers=security)
    for marker in (token, "spoofed", "payload-secret", "private-path", "query-secret"):
        assert marker not in response.text
    events = response.json()["events"]
    assert events[7:] == before[:93]
    assert all(set(e) == {"occurred_at", "actor", "action", "status"} for e in events)
    assert [(e["actor"], e["action"], e["status"]) for e in events[:7]] == [
        ("audited@example.org", "export.users", 200),
        ("bearer (unverified x1)", "export.users", 401),
        ("ingest (unverified x1)", "ingest.budget", 401),
        ("audited@example.org", "extra-usage.upload", 403),
        ("audited@example.org", "seats.upload", 403),
        ("audited@example.org", "collector.revoke", 200),
        ("audited@example.org", "collector.pair", 200),
    ]


def test_audit_scim_rejection(database, monkeypatch, security):
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "scim_enabled", True)
    monkeypatch.setattr(get_settings(), "scim_bearer_token", "valid")
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as http:
        assert (
            http.delete("/scim/v2/Users/private-id", headers=identity("spoofed")).status_code == 401
        )
        event = http.get(AUDIT, headers=security).json()["events"][0]
        assert event["action"] == "scim.users.delete"
        assert event["actor"] == "scim (unverified x1)"
        assert event["status"] == 401


def test_audit_retention_and_order(client, database, security, monkeypatch):
    monkeypatch.setattr(get_settings(), "retention_days", 1)
    midnight = dt.datetime.combine(dt.datetime.now(dt.UTC).date(), dt.time.min, dt.UTC)
    expired_actor = "audit-retention-expired@example.org"
    with Session(database) as db, db.begin():
        old = m.SecurityEvent(
            occurred_at=midnight - dt.timedelta(seconds=1),
            actor=expired_actor,
            action="collector.pair",
            status=200,
        )
        db.add(old)
        db.flush()
        expired_id = old.id
    response = client.get(AUDIT, headers=security)
    assert response.status_code == 200
    assert expired_actor not in {event["actor"] for event in response.json()["events"]}
    prune(1)
    with Session(database) as db, db.begin():
        assert db.get(m.SecurityEvent, expired_id) is None
        now = dt.datetime.now(dt.UTC)
        db.add_all(
            m.SecurityEvent(occurred_at=now, actor=str(i), action="collector.pair", status=200)
            for i in range(101)
        )
    events = client.get(AUDIT, headers=security).json()["events"]
    assert [e["actor"] for e in events] == [str(i) for i in range(100, 0, -1)]


def test_audit_write_failure_preserves_response(client, monkeypatch, caplog):
    from app import audit

    def fail(*args):
        raise RuntimeError("sensitive database detail")

    monkeypatch.setattr(audit, "record", fail)
    pair(client, "auditfailure")
    assert "Security event write failed" in caplog.text
    assert "sensitive database detail" not in caplog.text


def test_pull_request_search(client, database):
    date = dt.datetime(2020, 5, 1)
    with Session(database) as db:
        for number in range(1000, 1506):
            target = number == 1001
            db.add(
                m.ClaudePullRequest(
                    pr_url=f"https://github.com/example/project/pull/{number}",
                    number=number,
                    created_at=date - dt.timedelta(days=int(number == 1000)),
                    session_id=str(number),
                    title="Improve coverage by 5%" if target else "Regular change",
                    repo="example/Portal" if target else "example/project",
                    user_email="Reader@example.org" if target else "other@example.org",
                    github_login="Portal-dev" if target else "",
                    head_branch="feature/APP-512-update" if target else "",
                )
            )
        db.commit()

    def search(**params):
        return client.get(
            "/api/pull-requests/search",
            headers=identity("member"),
            params={"from": "2020-05-01", "to": "2020-05-01", **params},
        )

    first = search(limit=500)
    assert first.status_code == 200
    assert first.json()["total"] == 505
    assert [r["number"] for r in first.json()["pull_requests"]] == list(range(1505, 1005, -1))
    last = search(offset=500).json()
    assert [r["number"] for r in last["pull_requests"]] == [1005, 1004, 1003, 1002, 1001]
    assert search(offset=505).json() == {"total": 505, "pull_requests": []}
    for term in (" COVERAGE ", "#1001", "example/PORTAL", "READER@", "portal-DEV", "app-512", "%"):
        result = search(q=term).json()
        assert result["total"] == 1
        (row,) = result["pull_requests"]
        assert row["number"] == 1001
        assert row["cost_usd"] is None
    for invalid in ({"limit": 0}, {"limit": 501}, {"offset": -1}, {"q": "x" * 301}):
        assert search(**invalid).status_code == 422


def test_telemetry_visibility(database):
    from app.services.telemetry import available_signals

    with Session(database) as db:
        for model in (m.DailySkillStats, m.ClaudePullRequest, m.SessionSummary, m.DailyUserStats):
            db.query(model).delete()
        db.add(m.DailyUserStats(date=dt.date(2026, 1, 1), user_email="a@example.org",
                                sessions=2, input_tokens=50, cost_usd=3))
        db.flush()
        initial = available_signals(db)
        assert {"users", "session-counts", "input"} <= set(initial)
        assert not {"output", "billing", "errors", "tool-calls"} & set(initial)
        assert "billing" in available_signals(db, admin=True)
        assert not {"skills", "pull-requests", "tickets", "sessions"} & set(initial)
        db.add(m.SessionSummary(session_id="visible", branch="feature/APP-123",
                                started_at=dt.datetime(2026, 1, 1)))
        db.add(m.DailySkillStats(date=dt.date(2026, 1, 1), user_email="a@example.org",
                                 skill_name="review", invocations=1))
        db.flush()
        assert {"skills", "sessions", "tickets"} <= set(available_signals(db))
        db.query(m.DailySkillStats).delete()
        assert "skills" not in available_signals(db)


def test_partial_fields_are_independent_by_source_and_role(database):
    from app.services.telemetry import available_signals

    date = dt.date(2026, 1, 1)
    with Session(database) as db:
        for model in (
            m.DailyModelStats, m.SessionSummary, m.SessionModelUsage,
            m.DailySkillStats, m.DailySkillTokenStats, m.DailyUserStats,
        ):
            db.query(model).delete()
        db.add_all([
            m.DailyUserStats(date=date, user_email="a@example.org", cost_usd=2),
            m.DailyModelStats(date=date, model="a", output_tokens=4),
            m.SessionSummary(session_id="one", input_tokens=2, cost_usd=4),
            m.SessionModelUsage(date=date, session_id="one", model="a", requests=1,
                                cost_usd=0, output_tokens=3),
            m.DailySkillStats(date=date, skill_name="test", user_email="a@example.org"),
            m.DailySkillTokenStats(date=date, skill_name="test", user_email="a@example.org",
                                   output_tokens=1),
        ])
        db.flush()
        member = set(available_signals(db))
        assert {"model-output", "session-input", "session-model-output", "skill-output"} <= member
        assert not any(name.endswith("billing") for name in member)
        admin = set(available_signals(db, admin=True))
        assert {"billing", "session-billing"} <= admin
        assert not {
            "session-output", "session-model-billing", "skill-billing", "model-billing",
            "model-input", "session-model-input", "output",
        } & admin


def test_partial_fields_export(client, database):
    date = dt.date(2026, 1, 1)
    with Session(database) as db:
        db.query(m.DailyUserStats).delete()
        db.query(m.DailyModelStats).delete()
        db.add(m.DailyUserStats(date=date, user_email="a@example.org", input_tokens=1))
        db.add(m.DailyModelStats(date=date, model="test", output_tokens=2, cost_usd=1))
        db.commit()

    def export(path, viewer="admin", **params):
        response = client.get(
            f"/api/export/{path}", headers=identity(viewer),
            params={"from": date, "to": date, **params},
        )
        assert response.status_code == 200
        if params.get("format") == "json":
            return set(response.json()[0])
        return set(response.text.splitlines()[0].split(","))

    assert {"input_tokens", "output_tokens", "cost_usd", "cache_read_tokens"} <= export("usage")
    assert export("usage", measured_only=True) == {"date", "key", "output_tokens", "cost_usd"}
    assert export("usage", "member", format="json", measured_only=True) == {
        "date", "key", "output_tokens",
    }
    assert export("usage", group_by="user", measured_only=True) == {"date", "key", "input_tokens"}
    assert export("users", measured_only=True) == {"user_email", "user_name", "last_seen", "tokens"}
