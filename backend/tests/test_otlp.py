"""Synthetic Claude OTLP/HTTP exports against a fresh PostgreSQL database."""

import gzip
import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings, get_settings
from app.retention import prune

BASE = "/api/ingest/otlp/v1/"
TOKEN = "test-native"
SECRET = "very-private-content"


@pytest.fixture
def client(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("OTLP_BEARER_TOKEN", TOKEN)
    monkeypatch.setenv("INGEST_BEARER_TOKEN", "other-ingest")
    get_settings.cache_clear()
    with database.begin() as conn:
        conn.execute(text("DELETE FROM daily_native_observations"))
    yield TestClient(create_app(), headers={"Authorization": f"Bearer {TOKEN}"})
    get_settings.cache_clear()


def test_disabled(database):
    from app.main import create_app

    assert TestClient(create_app()).post(BASE + "logs", content=b"bad").status_code == 503


def test_demo(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("AGENTLENS_DEMO", "true")
    get_settings.cache_clear()
    demo = TestClient(create_app(), base_url="http://localhost")
    get_settings.cache_clear()
    assert demo.post(BASE + "logs", content=b"bad").status_code == 403


def test_token_isolation(database):
    with pytest.raises(ValueError, match="distinct"):
        Settings(otlp_bearer_token=TOKEN, ingest_bearer_token=TOKEN)


def test_auth_before_decode(client):
    for token in ("wrong", "other-ingest"):
        response = client.post(
            BASE + "logs", headers={"Authorization": f"Bearer {token}"}, content=b"bad"
        )
        assert response.status_code == 401
    assert client.post("/api/ingest/budget", content=b"bad").status_code == 401


def attrs(**values):
    return [{"key": key, "value": {"stringValue": str(value)}} for key, value in values.items()]


def batch(signal, *records):
    item = {"logs": "logRecords", "metrics": "metrics", "traces": "spans"}[signal]
    signal = "spans" if signal == "traces" else signal
    return {
        "resource" + signal.title(): [
            {
                "resource": {"attributes": attrs(**{"user.email": SECRET})},
                "scope" + signal.title(): [{item: list(records)}],
            }
        ]
    }


def event(name, **values):
    return {
        "eventName": "claude_code." + name,
        "attributes": attrs(**values),
        "timeUnixNano": str(time.time_ns()),
        "body": {"stringValue": SECRET},
    }


def counter(name="token.usage", value=0, temporality=1, kind="input"):
    return {
        "name": "claude_code." + name,
        "sum": {
            "aggregationTemporality": temporality,
            "isMonotonic": True,
            "dataPoints": [
                {
                    "asDouble": value,
                    "timeUnixNano": str(time.time_ns()),
                    "attributes": attrs(type=kind),
                }
            ],
        },
    }


def span(name):
    now = time.time_ns()
    return {
        "name": "claude_code." + name,
        "startTimeUnixNano": str(now),
        "endTimeUnixNano": str(now + 5000000),
        "attributes": attrs(tool_name=SECRET),
        "traceId": "a" * 32,
        "spanId": "b" * 16,
    }


def rows(database):
    with database.connect() as conn:
        return conn.execute(text("SELECT * FROM daily_native_observations")).mappings().all()


@pytest.mark.parametrize("binary", [True, False])
@pytest.mark.parametrize("signal", ["logs", "metrics", "traces"])
def test_replay_and_privacy(client, database, binary, signal):
    from google.protobuf.json_format import ParseDict
    from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
    from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
        ExportMetricsServiceRequest,
    )
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    record, message, expected = {
        "logs": (
            event(
                "api_request",
                cost_usd=0,
                output_tokens=2,
                prompt=SECRET,
                **{"session.id": SECRET, "model": SECRET},
            ),
            ExportLogsServiceRequest(),
            {"cost_usd": 0, "output_tokens": 2, "requests": 1},
        ),
        "metrics": (counter(), ExportMetricsServiceRequest(), {"input_tokens": 0}),
        "traces": (span("tool"), ExportTraceServiceRequest(), {"tool_calls": 1, "duration_ms": 5}),
    }[signal]
    payload = batch(signal, record)
    if binary:
        data = ParseDict(payload, message).SerializeToString()
        media = "application/x-protobuf"
    else:
        data = json.dumps(payload).encode()
        media = "application/json"
    for _ in range(2):
        response = client.post(
            BASE + signal,
            content=gzip.compress(data),
            headers={"Content-Type": media, "Content-Encoding": "gzip"},
        )
        assert response.status_code == 200
        assert response.headers["content-type"] == media
        assert response.content == (b"" if binary else b"{}")
    (row,) = rows(database)
    assert row.signal == signal
    assert row.measures == expected
    assert row.date == row.occurred_at.date()
    assert SECRET not in repr(row)
    if signal == "logs":
        assert len(row.session_hash) == 64


def test_logs(client, database):
    log = event("unused", **{"event.name": "api_error", "error": SECRET})
    del log["eventName"]
    payload = batch(
        "logs",
        log,
        event("tool_decision", decision="reject"),
        event("tool_result", tool_name="Agent", tool_parameters=SECRET),
        event("skill_activated"),
        event("permission_mode_changed"),
        event("mcp_server_connection", status="failed"),
        event("user_prompt", prompt=SECRET),
        event(SECRET),
        event("api_request", cost_usd="NaN"),
        event("api_request", input_tokens=-1),
        event(
            "api_request",
            duration_ms="1e9999",
        ),
        event("api_request", input_tokens=1.1),
    )
    response = client.post(BASE + "logs", json=payload)
    assert response.json()["partialSuccess"]["rejectedLogRecords"] == "5"
    result = {row.name: row.measures for row in rows(database)}
    assert SECRET not in repr(result)
    assert result["api_error"]["api_errors"] == 1
    assert result["tool_result"]["subagents"] == result["skill_activated"]["skills"] == 1
    assert result["tool_decision"]["rejections"] == 1
    assert result["permission_mode_changed"]["permission_changes"] == 1
    assert result["mcp_server_connection"]["mcp_failures"] == 1


def test_metrics(client, database):
    payload = batch(
        "metrics",
        counter(temporality=2),
        counter(value=-1),
        counter(kind=SECRET),
        counter("session.count", 2),
        counter("pull_request.count", 1),
        counter("lines_of_code.count", 8, kind="removed"),
        counter("cost.usage", 0.3),
        counter("commit.count", 4),
    )
    response = client.post(BASE + "metrics", json=payload)
    assert response.json()["partialSuccess"]["rejectedDataPoints"] == "3"
    assert {k: v for row in rows(database) for k, v in row.measures.items()} == {
        "sessions": 2,
        "pull_requests": 1,
        "lines_removed": 8,
        "cost_usd": 0.3,
        "commits": 4,
    }


def test_spans(client, database):
    payload = batch("traces", *(span(s) for s in ("interaction", "llm_request", "hook", SECRET)))
    response = client.post(BASE + "traces", json=payload)
    assert response.json()["partialSuccess"]["rejectedSpans"] == "1"
    assert {row.name for row in rows(database)} == {"interaction", "llm_request", "hook"}


def test_limits(client, database):
    oversized = b" " * (get_settings().max_body_bytes + 1)
    for content, encoding in [(oversized, "identity"), (gzip.compress(oversized), "gzip")]:
        assert (
            client.post(
                BASE + "logs",
                content=content,
                headers={"Content-Type": "application/json", "Content-Encoding": encoding},
            ).status_code
            == 413
        )
    payload = batch("logs", *([event("api_request")] * 2001))
    assert client.post(BASE + "logs", json=payload).status_code == 413
    assert not rows(database)


@pytest.mark.parametrize("media", ["application/json", "application/x-protobuf"])
def test_malformed(client, media):
    response = client.post(BASE + "logs", content=SECRET, headers={"Content-Type": media})
    assert response.status_code == 400
    assert SECRET not in response.text


def test_retention(client, database, monkeypatch):
    old = event("api_request")
    old["timeUnixNano"] = str(time.time_ns() - 3 * 86400 * 10**9)
    data = batch("logs", old)
    assert client.post(BASE + "logs", json=data).status_code == 200
    assert len(rows(database)) == 1
    prune(2)
    assert not rows(database)
    monkeypatch.setattr(get_settings(), "retention_days", 2)
    response = client.post(BASE + "logs", json=data)
    assert response.json()["partialSuccess"]["rejectedLogRecords"] == "1"
    assert not rows(database)


def test_invocations_and_completions_are_separate(client, database):
    data = batch(
        "logs",
        event("skill_activated"),
        event("tool_result", tool_name="Skill"),
        event("subagent_completed"),
    )
    assert client.post(BASE + "logs", json=data).json() == {}
    assert {row.name: row.measures for row in rows(database)} == {
        "tool_result": {"skill_calls": 1, "tool_calls": 1},
        "skill_activated": {"skills": 1},
        "subagent_completed": {"subagent_completions": 1},
    }


def test_dimensions_and_utc_midnight(client, database):
    metric = counter(value=4, kind="cacheRead")
    point = metric["sum"]["dataPoints"][0]
    point["timeUnixNano"] = "1767311999999999999"
    metric["sum"]["dataPoints"].append(
        dict(point, attributes=attrs(type="cacheRead", model=SECRET))
    )
    data = batch("metrics", metric)
    for _ in range(2):
        assert client.post(BASE + "metrics", json=data).json() == {}
    result = rows(database)
    assert len(result) == 2
    assert all(str(row.date) == "2026-01-01" for row in result)
    assert all(row.measures == {"cache_read_tokens": 4} for row in result)
    assert SECRET not in repr(result)


def test_malformed_attributes(client, database):
    log = event("api_request")
    log["attributes"] = [{"key": "input_tokens", "value": {"arrayValue": {}}}]
    data = batch("logs", log)
    response = client.post(BASE + "logs", json=data)
    assert response.json()["partialSuccess"]["rejectedLogRecords"] == "1"
    assert not rows(database)


def test_clock_skew(client, database):
    now = time.time_ns()
    near = event("user_prompt")
    near["timeUnixNano"] = str(now + 60 * 10**9)
    future = event("user_prompt")
    future["timeUnixNano"] = str(now + 3600 * 10**9)
    response = client.post(BASE + "logs", json=batch("logs", near, future))
    assert response.json()["partialSuccess"]["rejectedLogRecords"] == "1"
    late = span("tool")
    late["endTimeUnixNano"] = future["timeUnixNano"]
    response = client.post(BASE + "traces", json=batch("traces", late))
    assert response.json()["partialSuccess"]["rejectedSpans"] == "1"
    assert len(rows(database)) == 1


def test_mcp_status_required(client, database):
    payload = batch(
        "logs",
        event("mcp_server_connection"),
        event("mcp_server_connection", status=SECRET),
        event("mcp_server_connection", status="connected"),
        event("mcp_server_connection", status="disconnected"),
    )
    response = client.post(BASE + "logs", json=payload)
    assert response.json()["partialSuccess"]["rejectedLogRecords"] == "2"
    assert {key for row in rows(database) for key in row.measures} == {
        "mcp_connections",
        "mcp_disconnects",
    }


def test_replay_across_resources_and_scopes(client, database):
    metric = counter("session.count", 1)
    payload = {
        "resourceMetrics": [
            {
                "resource": {"attributes": attrs(**{"host.name": SECRET + host})},
                "scopeMetrics": [
                    {"scope": {"name": SECRET + scope}, "metrics": [metric]} for scope in ("A", "B")
                ],
            }
            for host in ("1", "2")
        ]
    }
    for _ in range(2):
        assert client.post(BASE + "metrics", json=payload).json() == {}
    result = rows(database)
    assert len(result) == 4
    assert all(row.session_hash is None and row.measures == {"sessions": 1} for row in result)
    assert SECRET not in repr(result)
