"""Self-hosted diagnostics against synthetic OTLP exports."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_otlp import BASE, SECRET, TOKEN, batch, event

from app.config import get_settings
from app.retention import prune

PATH = "/api/admin/diagnostics"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("WORKSPACE_ORG", "Acme")
    monkeypatch.setenv("WORKSPACE_TEAM", "Research")
    monkeypatch.setenv("WORKSPACE_MEMBERS", "admin@example.org,user@example.org")
    monkeypatch.setenv("OTLP_BEARER_TOKEN", TOKEN)
    get_settings.cache_clear()
    yield TestClient(
        create_app(),
        base_url="https://dashboard.example.org",
        client=("127.0.0.1", 3000),
        headers={"X-Forwarded-Email": "admin@example.org"},
    )
    get_settings.cache_clear()


def test_admin_only(client):
    assert client.get(PATH, headers={"X-Forwarded-Email": "user@example.org"}).status_code == 403
    response = client.get(PATH)
    assert response.status_code == 200
    data = response.json()
    assert data["workspace"] == {"org": "Acme", "team": "Research"}
    assert data["configured"]["otlp"]
    assert data["steps"] and not all(step["complete"] for step in data["steps"])
    assert "collectors" in data["operations"] and "budget" not in data["operations"]


def test_demo(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("AGENTLENS_DEMO", "true")
    get_settings.cache_clear()
    demo = TestClient(create_app(), base_url="http://localhost")
    assert demo.get(PATH).status_code == 403
    get_settings.cache_clear()


def logs(client):
    response = client.get(PATH)
    assert response.status_code == 200
    for secret in (TOKEN, SECRET, "example.org", "postgresql"):
        assert secret not in response.text
    return next(row for row in response.json()["signals"] if row["signal"] == "logs")


def test_authenticated_errors_and_partial_success(client, database):
    url = BASE + "logs"
    assert client.post(url, content=SECRET).status_code == 401
    assert logs(client)["last_received_at"] is None
    assert client.post(url, content=SECRET, headers=AUTH).status_code == 415
    assert client.post(url, json=SECRET, headers=AUTH).status_code == 400
    bad = logs(client)
    assert bad["unsupported"] == bad["malformed"] == 1
    assert bad["status"] == "missing" and bad["issues"]
    partial = batch("logs", event("api_request", cost_usd=0), event(SECRET))
    assert client.post(url, json=partial, headers=AUTH).status_code == 200
    assert client.post(url, json=batch("logs", event("user_prompt")), headers=AUTH).is_success
    fresh = logs(client)
    assert fresh["status"] == "fresh"
    assert fresh["accepted"] == 2 and fresh["rejected"] == 1
    assert "cost_usd" not in fresh["missing_fields"]
    assert "input_tokens" in fresh["missing_fields"]
    with database.begin() as conn:
        conn.execute(
            text("""
            UPDATE daily_otlp_diagnostics SET date = current_date - 2,
                last_accepted_at = now() - interval '2 days',
                last_received_at = now() - interval '2 days'
        """)
        )
        conn.execute(text("UPDATE daily_native_observations SET date = current_date - 8"))
    assert logs(client)["status"] == "stale"
    assert "cost_usd" in logs(client)["missing_fields"]
    assert client.post(url, json=partial, headers=AUTH).is_success
    assert logs(client)["status"] == "stale"
    prune(1)
    with database.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM daily_otlp_diagnostics")) == 1
        conn.execute(text("UPDATE daily_otlp_diagnostics SET date = current_date - 7"))
    assert client.post(url, content=SECRET, headers=AUTH).status_code == 415
    with database.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM daily_otlp_diagnostics")) == 1
