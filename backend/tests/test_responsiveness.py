"""The server keeps answering while slow work runs, and fails in ways callers can act on."""

import asyncio
import datetime as dt
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from psycopg import errors
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DataError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.auth import STATIC_CLIENT_ID
from app.config import get_settings

MCP_TOKEN = "test-mcp"
INGEST_TOKEN = "test-ingest"
ORIGIN = "https://dashboard.example.org"
MCP_HEADERS = {
    "Authorization": f"Bearer {MCP_TOKEN}",
    "Accept": "application/json, text/event-stream",
}


@pytest.fixture
def client(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("MCP_ENABLED", "true")
    monkeypatch.setenv("MCP_BEARER_TOKEN", MCP_TOKEN)
    monkeypatch.setenv("INGEST_BEARER_TOKEN", INGEST_TOKEN)
    monkeypatch.setenv("CORALOGIX_QUERY_URL", "https://telemetry.example.org/query")
    get_settings.cache_clear()
    # One `with` block, so that concurrent requests share one event loop.
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as http:
        yield http
    get_settings.cache_clear()


class Gate:
    """A stand-in for slow blocking work: holds its thread until released."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()

    def hold(self):
        self.entered.set()
        self.release.wait(5)


def health_during(client, gate, slow_request):
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(slow_request)
        try:
            assert gate.entered.wait(5), "the slow request never started"
            started = time.monotonic()
            assert client.get("/api/health").status_code == 200
            elapsed = time.monotonic() - started
        finally:
            gate.release.set()
        response = pending.result(10)
    assert elapsed < 1
    return response


def call_tool(client, name, **arguments):
    response = client.post(
        "/mcp",
        headers=MCP_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    )
    assert response.status_code == 200, response.text
    body = response.text
    if response.headers["content-type"].startswith("text/event-stream"):
        body = [line[5:] for line in body.splitlines() if line.startswith("data:")][-1]
    return json.loads(body)["result"]


def test_health_answers_during_a_slow_tool_call(client, monkeypatch):
    from app.mcp import server

    gate = Gate()

    class SlowClient:
        def query(self, *args, **kwargs):
            gate.hold()
            return [{"n": 1}]

    monkeypatch.setattr(server, "_client_factory", SlowClient)
    result = health_during(
        client, gate, lambda: call_tool(client, "run_dataprime_query", query="source logs")
    )
    assert not result.get("isError")
    assert json.loads(result["content"][0]["text"])["row_count"] == 1


@pytest.mark.parametrize(
    "path, parser",
    [
        ("/api/ingest/seats", "app.api.ingest.parse_members_csv"),
        ("/api/ingest/extra-usage", "app.api.ingest.parse_extra_usage_csv"),
        ("/api/seats/upload", "app.api.seats.parse_members_csv"),
        ("/api/extra-usage/upload", "app.api.extra_usage.parse_extra_usage_csv"),
    ],
)
def test_health_answers_during_a_slow_upload(client, monkeypatch, path, parser):
    gate = Gate()

    def slow_parse(text):
        gate.hold()
        return [{"spend_usd": 1.0}]

    monkeypatch.setattr(parser, slow_parse)
    headers = (
        {"Authorization": f"Bearer {INGEST_TOKEN}"}
        if path.startswith("/api/ingest/")
        else {"X-Forwarded-Email": "admin@example.org", "Origin": ORIGIN}
    )
    response = health_during(
        client,
        gate,
        lambda: client.post(
            path,
            headers=headers,
            files={"file": ("export.csv", b"a,b\n")},
            data={"org_name": "Example", "window_days": "30"},
        ),
    )
    assert response.status_code == 200, response.text
    assert response.json()["preview"] is True


@pytest.mark.parametrize(
    "client_id, subject, admin",
    [
        (STATIC_CLIENT_ID, STATIC_CLIENT_ID, True),
        ("oauth-client", "admin@example.org", True),
        ("oauth-client", "member@example.org", False),
    ],
)
def test_tool_threads_see_the_caller(client, client_id, subject, admin):
    from app.mcp.server import build_mcp_server

    server, _ = build_mcp_server(get_settings())

    async def call():
        token = AccessToken(token="t", client_id=client_id, scopes=[], subject=subject)
        reset = auth_context_var.set(AuthenticatedUser(token))
        try:
            return await server.call_tool("extra_usage_months", {})
        finally:
            auth_context_var.reset(reset)

    if admin:
        assert not asyncio.run(call()).is_error
    else:
        with pytest.raises(Exception, match="extra_usage_months"):
            asyncio.run(call())


def test_concurrent_telemetry_queries_stay_paced(monkeypatch):
    from app.coralogix import client as coralogix

    pauses = []
    together = threading.Barrier(2)

    def respond(request):
        return httpx.Response(200, text="")

    api = coralogix.DataPrimeClient(
        api_key="test", url="https://telemetry.example.org", transport=httpx.MockTransport(respond)
    )
    monkeypatch.setattr(coralogix, "_sleep", pauses.append)
    now = dt.datetime.now(dt.UTC)

    def query():
        together.wait(5)
        api.query("source logs", now, now)

    with ThreadPoolExecutor(2) as pool:
        for pending in [pool.submit(query), pool.submit(query)]:
            pending.result(10)
    assert len(pauses) == 1


def meet(barrier):
    """Line two uploads up. One that has to wait its turn never arrives, so give up."""
    try:
        barrier.wait(1)
    except threading.BrokenBarrierError:
        pass


def upload_rosters_together(client, *uploads):
    def upload(members, data):
        rows = "".join(f"Member,{email},user,active,Standard\n" for email in members)
        return client.post(
            "/api/ingest/seats",
            headers={"Authorization": f"Bearer {INGEST_TOKEN}"},
            files={"file": ("members.csv", "Name,Email,Role,Status,Seat Tier\n" + rows)},
            data={"commit": "true", **data},
        )

    with ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(upload, *args) for args in uploads]
        return [item.result(30) for item in pending]


@pytest.fixture
def empty_rosters(database):
    def clear():
        with database.begin() as conn:
            for table in ("member_snapshots", "org_members", "claude_orgs"):
                conn.execute(text(f"DELETE FROM {table}"))

    clear()
    yield
    clear()


def test_parallel_uploads_of_shared_members_both_succeed(client, empty_rosters, monkeypatch):
    barrier = threading.Barrier(2)
    flush = Session.flush
    met = set()

    def flush_then_meet(session, *args, **kwargs):
        wrote = bool(session.new or session.dirty)
        flush(session, *args, **kwargs)
        # Pause each upload once, while it holds the first rows that it wrote.
        if wrote and session not in met:
            met.add(session)
            meet(barrier)

    monkeypatch.setattr(Session, "flush", flush_then_meet)
    members = [f"member{n:03}@example.org" for n in range(400)]
    responses = upload_rosters_together(
        client,
        (members, {"org_name": "Example One"}),
        (members[::-1], {"org_name": "Example Two"}),
    )
    assert [response.status_code for response in responses] == [200, 200]


def test_parallel_uploads_can_register_the_same_organisation(client, empty_rosters, monkeypatch):
    from app.models import ClaudeOrg

    barrier = threading.Barrier(2)
    get = Session.get

    def get_then_meet(session, entity, *args, **kwargs):
        row = get(session, entity, *args, **kwargs)
        if entity is ClaudeOrg:
            meet(barrier)
        return row

    monkeypatch.setattr(Session, "get", get_then_meet)
    upload = (
        ["member@example.org"],
        {"org_name": "Example", "org_uuid": "00000000-0000-4000-8000-000000000001"},
    )
    responses = upload_rosters_together(client, upload, upload)
    assert [response.status_code for response in responses] == [200, 200]


OTLP_TOKEN = "test-native"


@pytest.fixture
def collector(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("OTLP_BEARER_TOKEN", OTLP_TOKEN)
    get_settings.cache_clear()
    with database.begin() as conn:
        conn.execute(text("DELETE FROM daily_native_observations"))
        conn.execute(text("DELETE FROM daily_otlp_diagnostics"))
    yield TestClient(
        create_app(),
        headers={"Authorization": f"Bearer {OTLP_TOKEN}"},
        raise_server_exceptions=False,
    )
    get_settings.cache_clear()


def export_log(client):
    record = {"eventName": "claude_code.user_prompt", "timeUnixNano": str(time.time_ns())}
    return client.post(
        "/api/ingest/otlp/v1/logs",
        json={"resourceLogs": [{"scopeLogs": [{"logRecords": [record]}]}]},
    )


def test_export_is_retryable_while_the_database_is_down(collector, monkeypatch):
    down = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")
    monkeypatch.setattr("app.api.otlp.get_engine", lambda: down)
    response = export_log(collector)
    assert response.status_code == 503
    assert int(response.headers["retry-after"]) > 0
    # A batch that can never be accepted keeps its final status.
    malformed = collector.post(
        "/api/ingest/otlp/v1/logs", content=b"{", headers={"Content-Type": "application/json"}
    )
    assert malformed.status_code == 400


def test_export_survives_closed_pool_connections(collector, database):
    assert export_log(collector).status_code == 200
    admin = create_engine(database.url, poolclass=NullPool)
    with admin.begin() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
        )
    assert export_log(collector).status_code == 200


@pytest.mark.parametrize(
    "error",
    [
        ProgrammingError("insert", {}, Exception("undefined column")),
        DataError("insert", {}, Exception("value out of range")),
        OperationalError("insert", {}, errors.ProgramLimitExceeded("too large")),
    ],
)
def test_export_errors_that_would_repeat_are_not_retryable(collector, monkeypatch, error):
    def fail(*args):
        raise error

    monkeypatch.setattr("app.api.otlp.record_export", fail)
    assert export_log(collector).status_code == 500


@pytest.mark.parametrize(
    "name, arguments, reason",
    [
        ("query_usage", {"from_date": "May", "to_date": "June"}, "dates must be YYYY-MM-DD"),
        ("run_dataprime_query", {"query": "source metrics"}, "spans"),
        ("get_user_activity", {
            "email": "nobody@example.org", "from_date": "2026-01-01", "to_date": "2026-01-02",
        }, "no activity for nobody@example.org"),
    ],
)
def test_tool_input_errors_reach_the_client(client, name, arguments, reason):
    result = call_tool(client, name, **arguments)
    assert result["isError"]
    assert reason in result["content"][0]["text"]


def test_tool_crashes_give_the_client_only_a_reference(client, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("secret-table does not exist")

    monkeypatch.setattr("app.services.extra_usage.months_overview", fail)
    result = call_tool(client, "extra_usage_months")
    message = result["content"][0]["text"]
    assert result["isError"]
    assert "correlation id" in message
    assert "secret-table" not in message


def test_documented_claude_metrics_raise_no_issue(collector, database):
    typed = {"token.usage": "input", "lines_of_code.count": "added"}
    names = [
        "session.count",
        "lines_of_code.count",
        "pull_request.count",
        "commit.count",
        "cost.usage",
        "token.usage",
        "code_edit_tool.decision",
        "active_time.total",
    ]
    metrics = [
        {
            "name": "claude_code." + name,
            "sum": {
                "aggregationTemporality": 1,
                "dataPoints": [
                    {
                        "asInt": "1",
                        "timeUnixNano": str(time.time_ns()),
                        "attributes": [
                            {"key": "type", "value": {"stringValue": typed.get(name, "")}}
                        ],
                    }
                ],
            },
        }
        for name in names
    ]
    response = collector.post(
        "/api/ingest/otlp/v1/metrics",
        json={"resourceMetrics": [{"scopeMetrics": [{"metrics": metrics}]}]},
    )
    assert response.status_code == 200
    assert response.json() == {}
    with database.connect() as conn:
        counts = conn.execute(text("SELECT accepted, rejected FROM daily_otlp_diagnostics")).one()
    assert tuple(counts) == (7, 0)
