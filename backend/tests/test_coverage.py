"""Coverage is scoped to visible observations, never to the sender's identity."""

import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from test_otlp import BASE, SECRET, TOKEN, batch, counter, event, span

from app.cache import cache
from app.config import get_settings
from app.models import DailyUserStats, NativeObservation

URL = "/api/telemetry/coverage"
DAY = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=2)
NEXT = DAY + dt.timedelta(days=1)
EMPTY = {"count": 0, "latest_at": None, "measures": {}}


@pytest.fixture
def client(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("OTLP_BEARER_TOKEN", TOKEN)
    monkeypatch.setenv("SECURITY_EMAILS", "security@example.org")
    get_settings.cache_clear()
    cache.clear()
    with database.begin() as conn:
        conn.execute(delete(NativeObservation))
        conn.execute(delete(DailyUserStats))
    yield TestClient(create_app(), client=("127.0.0.1", 4000))
    get_settings.cache_clear()


def export(client, signal, *records):
    response = client.post(
        BASE + signal, json=batch(signal, *records), headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert response.status_code == 200
    assert response.json() == {}
    cache.clear()  # totals are otherwise cached for a minute


def coverage(client, role="member", start=DAY, end=dt.date.today()):
    response = client.get(
        URL,
        params={"from": start, "to": end},
        headers={"X-Forwarded-Email": role + "@example.org"},
    )
    assert response.status_code == 200
    assert SECRET not in response.text and TOKEN not in response.text
    return response.json()


def test_empty_and_access(client, monkeypatch):
    assert client.get(URL).status_code == 401
    headers = {"X-Forwarded-Email": "member@example.org"}
    assert client.get(URL, headers=headers).status_code == 422
    assert client.get(URL, headers=headers, params={"from": NEXT, "to": DAY}).status_code == 422
    assert coverage(client) == {
        "receiver_enabled": True,
        "native": dict.fromkeys(["logs", "metrics", "traces"], EMPTY),
        "custom_signals": [],
    }
    monkeypatch.delenv("OTLP_BEARER_TOKEN")
    get_settings.cache_clear()
    assert coverage(client)["receiver_enabled"] is False


def test_partial_and_retry(client):
    records = [
        event("api_request", input_tokens=0, duration_ms=0, **{"session.id": SECRET}),
        event("api_request", duration_ms=20, **{"session.id": SECRET}),
        event("api_request", **{"session.id": "second"}),
        event("tool_result", duration_ms=300),
    ]
    export(client, "logs", *records)
    export(client, "logs", *records)
    native = coverage(client)["native"]
    assert native["logs"]["count"] == 4
    assert native["logs"]["measures"] == {
        "input_tokens": 0,
        "requests": 3,
        "timed_requests": 2,
        "avg_request_duration_ms": 10,
        "distinct_sessions": 2,
        "tool_calls": 1,
    }
    assert native["metrics"] == native["traces"] == EMPTY


def test_mixed_sources(database, client):
    with database.begin() as conn:
        conn.execute(
            DailyUserStats.__table__.insert(),
            dict(date=DAY, user_email="user@example.org", input_tokens=123, cost_usd=5),
        )
    export(client, "logs", event("api_request", input_tokens=20))
    export(client, "metrics", counter(value=20), counter(value=5), counter("pull_request.count", 1))
    export(client, "traces", span("llm_request"), span("tool"))
    data = coverage(client)
    assert set(data["custom_signals"]) == {"users", "input"}
    assert "billing" in coverage(client, "admin")["custom_signals"]
    assert data["native"]["logs"]["measures"] == {"requests": 1, "input_tokens": 20}
    assert data["native"]["metrics"]["measures"] == {"input_tokens": 25, "pull_requests": 1}
    assert data["native"]["traces"]["measures"] == {
        "requests": 1,
        "timed_requests": 1,
        "avg_request_duration_ms": 5,
        "tool_calls": 1,
    }


def test_restricted_records_do_not_affect_counts_or_latest(client):
    export(client, "metrics", counter("cost.usage", 0), counter("code_edit_tool.decision", 3))
    export(client, "logs", event("safety_event"), event("permission_mode_changed"))
    member = coverage(client)["native"]
    assert member["logs"] == member["metrics"] == EMPTY
    admin = coverage(client, "admin")["native"]
    assert admin["logs"] == EMPTY
    assert admin["metrics"]["count"] == 1
    assert admin["metrics"]["measures"] == {"cost_usd": 0}
    security = coverage(client, "security")["native"]
    assert security["metrics"]["count"] == 1
    assert security["metrics"]["measures"] == {"tool_decisions": 3}
    assert security["logs"]["measures"] == {"safety_events": 1, "permission_changes": 1}
    export(client, "logs", event("api_request", cost_usd=1.25))
    for role in ("member", "security"):
        assert coverage(client, role)["native"]["logs"]["measures"].get("cost_usd") is None
    assert coverage(client, "admin")["native"]["logs"]["measures"]["cost_usd"] == 1.25


def test_inclusive_utc_days_and_latest_outside_range(client):
    midnight = dt.datetime.combine(NEXT, dt.time(), tzinfo=dt.UTC)
    ns = int(midnight.timestamp()) * 10**9
    records = [
        dict(event("user_prompt"), timeUnixNano=str(ns + offset))
        for offset in (-86400 * 10**9, -1000, 0)
    ]
    export(client, "logs", *records)
    previous = DAY - dt.timedelta(days=1)
    for start, end, count in [(previous, previous, 0), (DAY, DAY, 2), (DAY, NEXT, 3)]:
        logs = coverage(client, start=start, end=end)["native"]["logs"]
        assert logs["count"] == count
        assert logs["measures"] == ({"prompts": count} if count else {})
        assert dt.datetime.fromisoformat(logs["latest_at"]) == midnight
