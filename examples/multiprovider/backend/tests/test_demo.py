import os
import secrets
from collections import Counter

import pytest
from app import app, connect, migrate, reset, seed
from events import Event, insert_event
from fastapi.testclient import TestClient
from pydantic import ValidationError
from testcontainers.community.postgres import PostgresContainer


@pytest.fixture(scope="module")
def database():
    with pytest.MonkeyPatch.context() as env:
        for key in list(os.environ):
            if key.startswith("PG"):
                env.delenv(key)
        with PostgresContainer(
            "postgres:16-alpine",
            username="tester",
            password=secrets.token_hex(16),
            dbname="demo_test",
            driver=None,
        ) as pg:
            env.setenv("PGHOST", pg.get_container_host_ip())
            env.setenv("PGPORT", str(pg.get_exposed_port(5432)))
            env.setenv("PGDATABASE", pg.dbname)
            env.setenv("PGUSER", pg.username)
            env.setenv("PGPASSWORD", pg.password)
            yield


def test_demo_api(database):
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        url = "/api/sessions"
        sessions = client.get(url).json()["sessions"]
        assert Counter(row["provider"] for row in sessions) == {
            "claude": 2,
            "codex": 2,
            "cursor": 2,
        }
        assert sum(row["input_tokens"] or 0 for row in sessions) == 600
        for row in sessions:
            assert (
                row["input_tokens"]
                == {"claude": 100, "codex": 200, "cursor": None}[row["provider"]]
            )
        with connect() as db:
            seed(db)
            assert dict(
                db.execute("SELECT event_type, count(*) FROM events GROUP BY event_type").fetchall()
            ) == {
                "session_start": 6,
                "usage": 4,
            }
        assert client.get(url).json()["sessions"] == sessions
        day = client.get(url + "?provider=codex&start=2026-01-05&end=2026-01-05")
        assert [row["started_at"] for row in day.json()["sessions"]] == ["2026-01-05T00:00:00Z"]
        before = client.get(url + "?end=2026-01-04").json()["sessions"]
        assert [row["started_at"] for row in before] == ["2026-01-04T23:59:59Z"]
        assert client.get(url + "?start=2026-01-08").json() == {"sessions": []}
        for params in ("provider=secret", "end=bad", "start=2026-01-06&end=2026-01-01"):
            assert client.get(url + "?" + params).status_code == 422


START = {
    "version": 1,
    "provider": "claude",
    "source_event_id": "start",
    "session_id": "extra",
    "occurred_at": "2026-01-01T10:00:00Z",
    "event_type": "session_start",
}


@pytest.mark.parametrize(
    "change",
    [
        {"version": 2},
        {"version": True},
        {"provider": "other"},
        {"source_event_id": ""},
        {"session_id": " "},
        {"occurred_at": "2026-01-01T10:00:00"},
        {"occurred_at": "2026-01-01X10:00:00Z"},
        {"occurred_at": "2026-01-01T10:00:00+01:00"},
        {"event_type": "unknown"},
        {"prompt": "private"},
        {"actor": "other"},
        {"input_tokens": 1},
        {"event_type": "usage", "input_tokens": -1},
        {"event_type": "usage", "input_tokens": "1"},
        {"event_type": "usage", "input_tokens": True},
    ],
)
def test_reject_invalid_event(change):
    with pytest.raises(ValidationError):
        Event.model_validate(START | change)


def test_scoped_retries_and_reset(database):
    with connect() as db:
        migrate(db)
        start = Event.model_validate(START)
        insert_event(db, "other", "sample", start)
        insert_event(db, "demo", "sample", start)
        insert_event(db, "demo", "sample", start)
        insert_event(db, "demo", "second", start)
        insert_event(db, "demo", "sample", Event.model_validate(START | {"provider": "codex"}))
        with pytest.raises(ValueError, match="conflict"):
            insert_event(db, "demo", "sample", Event.model_validate(START | {"model": "changed"}))
        db.execute("DELETE FROM events WHERE event_type = 'usage'")
        migrate(db)
        assert db.execute("SELECT count(*) FROM events").fetchone() == (10,)
        reset(db)
        assert dict(
            db.execute("SELECT installation, count(*) FROM events GROUP BY installation").fetchall()
        ) == {
            "demo": 10,
            "other": 1,
        }


def test_password_file(database, monkeypatch, tmp_path):
    password = tmp_path / "password"
    password.write_text(os.environ["PGPASSWORD"] + "\n")
    monkeypatch.delenv("PGPASSWORD")
    monkeypatch.setenv("PGPASSWORD_FILE", str(password))
    with connect() as db:
        assert db.execute("SELECT current_database()").fetchone() == ("demo_test",)
