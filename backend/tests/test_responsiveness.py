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
