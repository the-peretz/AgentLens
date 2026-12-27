"""Run the production dashboard against the actual demo API without opening a port."""

import json
import os
import re
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from app.config import get_settings


@pytest.fixture(scope="module")
def demo(database):
    from app import demo as demo_data
    from app.main import DEFAULT_STATIC, create_app

    assert (DEFAULT_STATIC / "index.html").exists(), "Build the frontend before browser tests"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AGENTLENS_DEMO", "true")
        get_settings.cache_clear()
        demo_data.main()
        with TestClient(create_app(), base_url="http://localhost") as client:
            yield client
        get_settings.cache_clear()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(
            executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        )
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.fixture
def page(demo, browser):
    errors = []

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if url.netloc != "localhost" or request.method != "GET":
            errors.append(f"Unexpected {request.method} to {url.netloc}{url.path}")
            route.abort()
            return
        response = demo.get(request.url)
        if response.status_code >= 400:
            errors.append(f"{response.status_code} on {url.path}")
        route.fulfill(
            status=response.status_code,
            content_type=response.headers.get("content-type", "application/octet-stream"),
            body=response.content,
        )

    tab = browser.new_page(viewport={"width": 1440, "height": 1000}, timezone_id="UTC")
    tab.set_default_timeout(8000)
    tab.route("**/*", serve)
    tab.on("pageerror", lambda error: errors.append(str(error)))
    try:
        yield tab
    finally:
        tab.close()
    assert not errors


def test_demo_is_read_only_and_separates_spa_routes(demo):
    assert demo.get("/api/me").json()["demo"] is True
    assert demo.get("/connections").headers["content-type"].startswith("text/html")
    assert demo.get("/api/unknown").status_code == 404
    assert demo.post("/api/collector/pair").status_code == 403
    assert demo.post("/api/collector/snapshot").status_code == 403
    assert demo.get("/api/collector").status_code == 403


def test_overview_group_filter_and_skills(page):
    page.goto("http://localhost/")
    costs = page.get_by_label("Daily cost data").locator("li")
    expect(costs.first).to_contain_text("$")
    page.get_by_label("Group filter").select_option("Platform")
    expect(page).to_have_url(re.compile(r"[?&]group=Platform"))
    expect(page.get_by_text(re.compile(r"members · \d+ with telemetry"))).to_be_visible()
    page.get_by_role("navigation", name="Primary").get_by_role(
        "link", name="Skills", exact=True
    ).click()
    expect(page).to_have_url(re.compile(r"/skills(?:\?|$)"))
    expect(page.locator('main a[href^="/skills/"]').first).to_be_visible()


@pytest.mark.parametrize("provider", ["github", "google"])
def test_connections_private_export(page, provider):
    page.goto("http://localhost/connections")
    label = "Google" if provider == "google" else "GitHub App"
    page.get_by_role("button", name=label, exact=True).click()
    page.locator('input[type="url"]').fill("https://dashboard.example.org")
    values = {
        "domain": "example.org",
        "admin": "admin@example.org",
        "client": "example-client",
        "secret": "example-value",
        "retention": "30",
    }
    if provider == "github":
        values["org"] = "example-labs"
    for field, value in values.items():
        page.locator(f'input[name="{field}"]').fill(value)
    with page.expect_download() as pending:
        page.get_by_role("button", name="Download private team.env").click()
    download = pending.value
    assert download.suggested_filename == "team.env"
    content = download.path().read_text().splitlines()
    download.delete()
    assert f"AUTH_PROVIDER='{provider}'" in content
    assert "RETENTION_DAYS='30'" in content
    expect(page.locator('input[name="secret"]')).to_have_value("")
    assert "example-value" not in page.evaluate("JSON.stringify([localStorage, sessionStorage])")


def test_personal_reports_stay_local_and_can_be_cleared(page):
    page.goto("http://localhost/personal")
    row = {
        "date": "2026-01-01",
        "model": "hidden",
        "provider": "Codex",
        "input_tokens": 12,
        "output_tokens": 34,
        "records": 1,
    }
    picker = page.get_by_label("AgentLens JSON report")

    def load(rows):
        picker.set_input_files(
            {
                "name": "usage.json",
                "mimeType": "application/json",
                "buffer": json.dumps({"version": 1, "daily": rows}).encode(),
            }
        )

    load([row, row])
    expect(page.get_by_role("alert")).to_contain_text("Choose a version 1")
    load([row, dict(row, provider="Cursor")])
    expect(page.locator("tbody tr")).to_have_count(2)
    page.get_by_label("Provider", exact=True).select_option("Cursor")
    expect(page.locator("tbody tr")).to_have_count(1)
    expect(page.locator("tbody tr")).to_contain_text("Cursor")
    page.get_by_role("button", name="Clear report").click()
    expect(page.locator("tbody")).to_have_count(0)
