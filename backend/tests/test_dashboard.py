"""Run the production dashboard against the actual demo API without opening a port."""

import json
import os
import re
from urllib.parse import parse_qs, urlsplit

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
    budget = page.locator('input[name="budget"]')
    expect(budget).to_have_value("0")
    if provider == "github":
        for invalid in ("-1", "2.345"):
            budget.fill(invalid)
            assert not budget.evaluate("el => el.checkValidity()")
        budget.fill("123.45")
    with page.expect_download() as pending:
        page.get_by_role("button", name="Download private team.env").click()
    download = pending.value
    assert download.suggested_filename == "team.env"
    content = download.path().read_text().splitlines()
    download.delete()
    assert f"AUTH_PROVIDER='{provider}'" in content
    limit = "123.45" if provider == "github" else "0"
    assert f"MONTHLY_CLI_BUDGET_USD='{limit}'" in content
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


def open_setup(page, origin="http://localhost", *, wait_for_action=None):
    page.add_init_script("""
        window.copies = [];
        Object.defineProperty(navigator, 'clipboard', { value: {
            async writeText(text) {
                if (window.denyCopy) throw new Error('denied');
                window.copies.push(text);
            }
        } });
    """)
    page.goto(origin + "/personal")
    if wait_for_action:
        expect(page.get_by_role("button", name=wait_for_action)).to_be_visible()
    page.get_by_text("Collector setup", exact=True).click()
    expect(page.get_by_role("checkbox", name="Claude Code")).to_be_visible()


def expect_setup_blocked(page):
    expect(page.locator("code").filter(has_text="agentlens-background configure")).to_have_count(0)
    expect(page.locator("code").filter(has_text="agentlens-background run")).to_have_count(0)
    expect(page.get_by_role("button", name=re.compile("Copy (configure|run)"))).to_have_count(0)


def test_collector_setup_local_sources_and_copy(page):
    open_setup(page)
    expect(page.get_by_role("combobox", name="Device")).to_have_count(0)
    expect(page.get_by_text("agentlens-collector --json", exact=True)).to_be_visible()
    expect(
        page.get_by_text("python -m pip install agentlens-collector", exact=True)
    ).to_be_visible()
    flags = {
        "Claude Code": '--claude "$HOME/.claude/projects"',
        "Codex": '--codex "$HOME/.codex/sessions"',
        "Cursor": '--cursor "$HOME/Downloads/cursor-usage.csv"',
    }
    for name in flags:
        expect(page.get_by_role("checkbox", name=name)).not_to_be_checked()
    expect_setup_blocked(page)
    command = "agentlens-background configure"
    for name, flag in flags.items():
        page.get_by_role("checkbox", name=name).check()
        command += " " + flag
        expect(page.get_by_text(command, exact=True)).to_be_visible()
        expect(page.get_by_text("Copied", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Copy configure").click()
        expect(page.get_by_text("Copied", exact=True)).to_be_visible()
        assert page.evaluate("window.copies.at(-1)") == command
    expect(page.get_by_text("agentlens-background run", exact=True)).to_be_visible()
    page.evaluate("window.denyCopy = true")
    page.get_by_role("button", name="Copy run").click()
    expect(page.get_by_text(re.compile("copy manually", re.I))).to_be_visible()
    for name in flags:
        page.get_by_role("checkbox", name=name).uncheck()
    expect_setup_blocked(page)


def team_viewer(route):
    route.fulfill(json={"email": "member@example.org", "demo": False})


def test_collector_setup_pending_and_failed_status(page):
    viewer, status = [], []
    page.route("**/api/me", viewer.append)
    page.route("**/api/collector", status.append)
    open_setup(page)
    page.get_by_role("checkbox", name="Codex").check()
    expect_setup_blocked(page)
    with page.expect_request("**/api/collector"):
        team_viewer(viewer.pop())
    expect(page.get_by_role("button", name="Checking…")).to_be_visible()
    page.get_by_text("Collector setup", exact=True).click()
    page.get_by_role("checkbox", name="Codex").check()
    expect_setup_blocked(page)
    status.pop().fulfill(status=503)
    expect(page.get_by_role("button", name="Retry")).to_be_visible()
    expect_setup_blocked(page)


def test_collector_setup_pairing_and_private_token(page):
    pending = []
    page.route("**/api/me", team_viewer)
    page.route("**/api/collector", lambda route: route.fulfill(json={"paired": False}))
    page.route("**/api/collector/pair", pending.append)
    open_setup(page, "https://localhost", wait_for_action="Pair device")
    page.get_by_role("checkbox", name="Codex").check()
    command = 'agentlens-background configure --codex "$HOME/.codex/sessions"'
    expect(page.get_by_text(command, exact=True)).to_be_visible()
    pair = page.get_by_role("button", name="Pair device")
    with page.expect_request("**/api/collector/pair"):
        pair.click()
    expect(pair).to_be_disabled()
    expect_setup_blocked(page)
    token = "private-test-token"
    pending.pop().fulfill(json={"token": token})
    expect(page.get_by_label(re.compile("private token"))).to_have_value(token)
    expect(page.get_by_text(token)).to_have_count(0)
    command += " --team 'https://localhost'"
    expect(page.get_by_text(command, exact=True)).to_be_visible()
    for action in ("install", "configure", "run"):
        page.get_by_role("button", name=f"Copy {action}").click()
    assert page.evaluate("window.copies") == [
        "python -m pip install agentlens-collector",
        command,
        "agentlens-background run",
    ]


def test_collector_switch_devices(page):
    pending = []
    page.route("**/api/me", team_viewer)
    row = dict(date="2026-01-01", provider="Codex", model="hidden", records=1,
               input_tokens=23, output_tokens=17)
    report = {"version": 1, "daily": [row]}
    page.route(
        "**/api/collector", lambda route: route.fulfill(json={"paired": True, "report": report})
    )
    page.route("**/api/collector?slot=2", lambda route: route.fulfill(json={"paired": False}))
    page.route("**/api/collector/pair?slot=2", pending.append)
    open_setup(page, "https://localhost", wait_for_action="Load latest report")
    selector = page.get_by_role("combobox", name="Device")
    expect(selector).to_have_value("1")
    expect(selector.locator("option")).to_have_text([f"Device {i}" for i in range(1, 6)])
    page.get_by_role("button", name="Load latest report").click()
    expect(page.locator("tbody tr")).to_contain_text("Codex")
    selector.select_option("1")
    expect(page.locator("tbody tr")).to_contain_text("Codex")
    selector.select_option("2")
    expect(page.locator("tbody")).to_have_count(0)
    with page.expect_request("**/api/collector/pair?slot=2"):
        page.get_by_role("button", name="Pair device").click()
    expect(selector).to_be_disabled()
    pending.pop().fulfill(json={"token": "second-token"})
    token = page.get_by_label(re.compile("private token"))
    expect(token).to_have_value("second-token")
    selector.select_option("1")
    expect(token).to_have_count(0)
    expect(page.get_by_role("button", name="Load latest report")).to_be_visible()


def test_collector_setup_paired_http(page):
    page.route("**/api/me", team_viewer)
    page.route("**/api/collector", lambda route: route.fulfill(json={"paired": True}))
    open_setup(page, wait_for_action="Load latest report")
    page.get_by_role("checkbox", name="Codex").check()
    expect(page.get_by_text(re.compile("HTTPS"))).to_be_visible()
    expect_setup_blocked(page)


def test_collector_setup_viewer_failure(page):
    page.route("**/api/me", lambda route: route.fulfill(status=503))
    open_setup(page)
    page.get_by_role("checkbox", name="Cursor").check()
    expect(page.get_by_text("Couldn’t verify your account. Reload to try again.")).to_be_visible(
        timeout=10000
    )
    expect_setup_blocked(page)


def test_collector_setup_malformed_status(page):
    responses = iter([{}, {"paired": "false"}, {"paired": True}, {"paired": None}])
    page.route("**/api/me", team_viewer)
    page.route("**/api/collector", lambda route: route.fulfill(json=next(responses)))
    open_setup(page, "https://localhost", wait_for_action="Retry")
    page.get_by_role("checkbox", name="Codex").check()
    expect_setup_blocked(page)
    retry = page.get_by_role("button", name="Retry")
    retry.click()
    expect(page.get_by_role("alert")).to_be_visible()
    expect_setup_blocked(page)
    retry.click()
    expect(page.get_by_role("button", name="Copy configure")).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Revoke and delete").click()
    expect(page.get_by_role("alert")).to_be_visible()
    expect_setup_blocked(page)


def test_collector_setup_ignores_tokens_outside_pairing(page):
    page.route("**/api/me", team_viewer)
    page.route(
        "**/api/collector",
        lambda route: route.fulfill(
            json={"paired": route.request.method == "GET", "token": "unexpected-token"}
        ),
    )
    page.goto("https://localhost/personal")
    expect(page.get_by_role("button", name="Load latest report")).to_be_visible()
    token = page.get_by_label(re.compile("private token"))
    expect(token).to_have_count(0)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Revoke and delete").click()
    expect(page.get_by_role("button", name="Pair device")).to_be_visible()
    expect(token).to_have_count(0)


@pytest.mark.parametrize(
    "viewer", [{"email": None}, {"demo": False, "email": " "}, {"demo": False, "email": 42}]
)
def test_collector_setup_invalid_viewer(page, viewer):
    page.route("**/api/me", lambda route: route.fulfill(json=viewer))
    open_setup(page)
    page.get_by_role("checkbox", name="Codex").check()
    expect(page.get_by_text("Couldn’t verify your account. Reload to try again.")).to_be_visible()
    expect_setup_blocked(page)


def test_collector_setup_anonymous_viewer(page):
    page.route("**/api/me", lambda route: route.fulfill(json={"email": None, "demo": False}))
    open_setup(page)
    page.get_by_role("checkbox", name="Codex").check()
    command = 'agentlens-background configure --codex "$HOME/.codex/sessions"'
    expect(page.get_by_text(command, exact=True)).to_be_visible()


def test_collector_setup_invalid_pair_response(page):
    page.route("**/api/me", team_viewer)
    page.route("**/api/collector", lambda route: route.fulfill(json={"paired": False}))
    page.route("**/api/collector/pair", lambda route: route.fulfill(json={"token": " "}))
    open_setup(page, "https://localhost", wait_for_action="Pair device")
    page.get_by_role("checkbox", name="Codex").check()
    page.get_by_role("button", name="Pair device").click()
    expect(page.get_by_role("alert")).to_be_visible()
    expect(page.get_by_label(re.compile("private token"))).to_have_count(0)
    expect_setup_blocked(page)


def open_pull_requests(page):
    page.goto("http://localhost/")
    page.get_by_role("navigation", name="Primary").get_by_role(
        "link", name="Pull Requests", exact=True
    ).click()
    expect(page).to_have_url(re.compile(r"/pull-requests(?:\?|$)"))


def test_pull_request_details(page):
    open_pull_requests(page)
    preset = page.get_by_role("button", name="7d", exact=True)
    expect(preset).to_be_visible()
    expect(page.get_by_text("Median cost", exact=True)).to_be_visible()
    table = page.get_by_role("table", name="PRs Claude opened")
    table.locator('a[href^="/pull-requests/"]').first.click()
    expect(page.get_by_text("Tokens in / out", exact=True)).to_be_visible()
    expect(preset).to_have_count(0)


def test_pull_request_search_as_member(page, demo):
    def limited_results(route):
        data = demo.get(route.request.url).json()
        data["pull_requests"] = data["pull_requests"][:2]
        data["pull_requests"][0].update(
            title="Improve pagination",
            number=81234,
            repo="sample/Portal",
            user_email="reader@example.org",
            github_login="portal-dev",
            ticket_keys=["APP-512"],
            cost_usd=983.76,
        )
        data["summary"]["prs"] = 2
        route.fulfill(json=data)

    page.route("**/api/me", team_viewer)
    page.route("**/api/pull-requests?*", limited_results)
    open_pull_requests(page)
    search = page.get_by_role("searchbox", name="Search pull requests")
    expect(search).to_be_visible()
    main = page.locator("main")
    expect(main).not_to_contain_text(re.compile(r"cost|\$", re.I))
    table = page.get_by_role("table", name="PRs Claude opened")
    links = table.locator('a[href^="/pull-requests/"]')
    for term in ("#81234", "  PAGIN  ", "app-512", "READER@", "SAMPLE/portal", "PORTAL-DEV"):
        search.fill(term)
        expect(links).to_have_text(["Improve pagination"])
    count = main.get_by_role("status")
    expect(count).to_have_text("1 of 2 pull requests")
    search.fill("983.76")
    expect(count).to_have_text("0 of 2 pull requests")
    expect(page.get_by_text("No matching pull requests.")).to_be_visible()
    expect(main.get_by_text("2", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Clear search").click()
    expect(search).to_have_value("")
    expect(links).to_have_count(2)
    expect(count).to_have_text("2 of 2 pull requests")


def test_pull_request_search_truncated(page, demo):
    requests = []
    rows = []

    def summary(route):
        data = demo.get(route.request.url).json()
        rows[:] = [
            {**data["pull_requests"][0], "pr_url": f"https://github.com/sample/repo/pull/{i}"}
            for i in range(25)
        ]
        data["pull_requests"] = rows
        data["summary"]["prs"] = 26
        route.fulfill(json=data)

    def search(route):
        params = parse_qs(urlsplit(route.request.url).query)
        term = params.get("q", [""])[0]
        offset = int(params["offset"][0])
        requests.append((term, offset))
        if offset and requests.count((term, offset)) == 1:
            route.fulfill(status=503, json={"detail": "Unavailable"})
            return
        matches = [{**rows[0], "title": "Older result"}] if term or offset else rows
        route.fulfill(json={"pull_requests": matches, "total": 1 if term else 26})

    page.route("**/api/pull-requests?*", summary)
    page.route("**/api/pull-requests/search?*", search)
    open_pull_requests(page)
    page.get_by_role("button", name="Next results").click()
    retry = page.get_by_role("button", name="Retry", exact=True)
    expect(retry).to_be_visible()
    expect(page.get_by_role("button", name="Previous results")).to_be_enabled()
    retry.click()
    expect(page.get_by_text("Older result", exact=True)).to_be_visible()
    page.get_by_role("searchbox", name="Search pull requests").fill(" OLDER ")
    expect(page.locator("main").get_by_role("status")).to_have_text("1 of 26 pull requests")
    assert requests == [("", 0), ("", 25), ("", 25), ("older", 0)]
    page.get_by_role("button", name="Clear search").click()
    expect(page.get_by_text("Older result", exact=True)).to_have_count(0)


@pytest.mark.parametrize(
    ("state", "spent", "result"),
    [
        ("warning", 80, "$20.00 remaining"),
        ("reached", 105, "$5.00 over"),
        ("off", 80, "MONTHLY_CLI_BUDGET_USD"),
    ],
)
def test_operations_budget(page, state, spent, result):
    data = {
        "as_of": "2026-09-05T12:00:00Z",
        "last_rollup": "2026-09-03",
        "expected_days": 4,
        "completed_days": 2,
        "failed_days": 1,
        "collectors": {"recent": 3, "stale": 2, "waiting": 1},
        "budget": {"state": state, "spent_usd": spent, "limit_usd": 0 if state == "off" else 100},
    }
    page.route("**/api/overview/operations", lambda route: route.fulfill(json=data))
    page.goto("http://localhost/?group=Platform")
    panel = page.get_by_label("Operations")
    expect(panel).to_contain_text(result)
    for text in ("Partial spend", "2026-09-03", "1 failed", "1 missing", "3 recent", "2 stale"):
        expect(panel).to_contain_text(text)
    if state == "off":
        expect(panel.get_by_role("alert")).to_have_count(0)
    else:
        expect(panel.get_by_role("alert")).to_contain_text(f"Budget {state}")


@pytest.mark.parametrize(("state", "limit"), [("off", 0), ("normal", 100)])
def test_operations_unmeasured_spend(page, state, limit):
    data = {
        "last_rollup": None,
        "expected_days": 4,
        "completed_days": 0,
        "failed_days": 0,
        "collectors": {"recent": 0, "stale": 0, "waiting": 0},
        "budget": {"state": state, "spent_usd": 0, "limit_usd": limit, "measured": False},
    }
    page.route("**/api/overview/operations", lambda route: route.fulfill(json=data))
    page.goto("http://localhost/")
    panel = page.get_by_label("Operations")
    expect(panel).to_contain_text("Spend unavailable")
    expect(panel).not_to_contain_text("$0.00")
    expect(panel).not_to_contain_text("remaining")
    expect(panel).not_to_contain_text("Partial spend")
    expect(panel.get_by_role("progressbar")).to_have_count(0)


def test_operations_and_roi_hidden_from_members(page):
    requests = []
    page.route("**/api/me", team_viewer)
    page.on("request", lambda request: requests.append(urlsplit(request.url).path))
    page.goto("http://localhost/")
    expect(page.get_by_text("Sessions today", exact=True)).to_be_visible()
    expect(page.get_by_label("Operations")).to_have_count(0)
    assert "/api/overview/operations" not in requests
    page.goto("http://localhost/impact")
    expect(page.get_by_label("PRs Claude opened")).to_be_visible()
    expect(page.get_by_label("PR ROI scenario")).to_have_count(0)


def open_roi_scenario(page, demo, *, sessions, cost):
    def summary(route):
        data = demo.get(route.request.url).json()
        data["pull_requests"] = []
        data["summary"].update(prs=10, sessions=sessions, cost_usd=cost)
        route.fulfill(json=data)

    page.route("**/api/pull-requests?*", summary)
    page.goto("http://localhost/impact")
    return page.get_by_label("PR ROI scenario")


def test_roi_without_linked_sessions(page, demo):
    panel = open_roi_scenario(page, demo, sessions=0, cost=0)
    expect(panel).to_contain_text("No sessions linked to these PRs")
    expect(panel).not_to_contain_text("$0.00")
    expect(panel.get_by_role("spinbutton")).to_have_count(0)


@pytest.mark.parametrize("cost", [100, 0])
def test_roi_scenario(page, demo, cost):
    panel = open_roi_scenario(page, demo, sessions=10, cost=cost)
    minutes = panel.get_by_label("Minutes saved per PR")
    hourly = panel.get_by_label("Hourly value (USD)")
    expect(minutes).to_have_value("")
    expect(hourly).to_have_value("")
    minutes.fill("15")
    hourly.fill("80")
    expect(panel).to_contain_text("Time value $200.00")
    if cost:
        for result in ("Net value $100.00", "ROI 100%", "Break-even 7.5 min/PR"):
            expect(panel).to_contain_text(result)
    else:
        expect(panel).to_contain_text("Net value $200.00")
        expect(panel).to_contain_text("ROI unavailable")
    for field, invalid in ((hourly, "0"), (minutes, "-1"), (minutes, "1e308")):
        field.fill(invalid)
        expect(panel).not_to_contain_text(re.compile("Time value|Infinity|NaN"))
        field.fill("80")


def test_audit_demo(page, demo, database):
    from sqlalchemy import text

    path = "/api/export/users?from=2026-01-01&to=2026-01-02"
    assert demo.get(path).status_code == 200
    with database.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM security_events")) == 0
    page.goto("http://localhost/security")
    expect(page.get_by_text("Recent security events", exact=True)).to_be_visible()
    expect(page.get_by_text("Organization-wide", exact=False).first).to_be_visible()
    expect(page.get_by_text("No security events yet.")).to_be_visible()


def test_dashboard_view_layout_and_filters(page):
    page.goto("http://localhost/?from=2026-02-01&to=2026-02-07&group=Platform")
    customize = page.get_by_role("button", name="Customize")
    customize.click(timeout=2500)
    page.get_by_role("button", name="Move Today down").click()
    page.get_by_role("checkbox", name="Charts").uncheck()
    page.get_by_label("View name").fill("  Team review  ")
    page.get_by_role("button", name="Save view").click()
    page.reload()
    customize.click()
    sections = page.locator("[data-dashboard-section]")
    expect(sections.first).to_have_attribute("data-dashboard-section", "operations")
    expect(page.get_by_text("API errors", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Reset layout").click()
    expect(sections.first).to_have_attribute("data-dashboard-section", "today")
    expect(page.get_by_text("API errors", exact=True)).to_be_visible()

    page.goto("http://localhost/?keep=1")
    customize.click()
    expect(sections.first).to_have_attribute("data-dashboard-section", "today")
    page.get_by_role("button", name="Apply Team review").click()
    expect(page.get_by_label("Group filter")).to_have_value("Platform")
    assert parse_qs(urlsplit(page.url).query) == {
        "from": ["2026-02-01"], "to": ["2026-02-07"], "group": ["Platform"], "keep": ["1"]
    }
    expect(sections.first).to_have_attribute("data-dashboard-section", "operations")
    expect(page.get_by_text("API errors", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Delete Team review").click()
    page.reload()
    customize.click()
    expect(page.get_by_role("button", name="Apply Team review")).to_have_count(0)


def test_dashboard_view_validation_and_roles(page):
    page.goto("http://localhost/?group=Platform")
    customize = page.get_by_role("button", name="Customize")
    customize.click(timeout=2500)
    page.get_by_label("View name").fill("Original")
    page.get_by_role("button", name="Save view").click()
    key = "agentlens:dashboard:v1:demo:demo@example.org"
    state = json.loads(page.evaluate("key => localStorage.getItem(key)", key))
    state["views"][0]["group"] = "Former group"
    state["views"].append(dict(state["views"][0], name="Invalid", to="2026-02-30"))
    state["layout"] = {"order": ["unknown", "operations", "operations"], "hidden": 42}
    page.evaluate("([key, data]) => localStorage.setItem(key, data)", [key, json.dumps(state)])
    viewer = {"email": "demo@example.org", "demo": True, "is_admin": False}
    page.route("**/api/me", lambda route: route.fulfill(json=viewer))
    page.reload()
    customize.click()
    expect(page.locator("[data-dashboard-section]")).to_have_count(4)
    expect(page.get_by_role("button", name="Apply Invalid")).to_have_count(0)
    page.get_by_role("button", name="Apply Original").click()
    expect(page.get_by_label("Group filter")).to_have_value("")
    expect(page.get_by_text("Operations", exact=True)).to_have_count(0)
    expect(page.get_by_label("Operations")).to_have_count(0)
    expect(page.get_by_text("Cost today", exact=True)).to_have_count(0)
    expect(page.get_by_text("Cost trend", exact=True)).to_have_count(0)
    for email, demo in [("other@example.org", True), ("demo@example.org", False)]:
        viewer.update(email=email, demo=demo)
        page.reload()
        customize.click()
        expect(page.get_by_role("button", name="Apply Original")).to_have_count(0)


def test_dashboard_view_storage_denied(page):
    page.add_init_script("""Object.defineProperty(window, "localStorage", {
        get() { throw new DOMException("Blocked", "SecurityError"); }
    })""")
    page.goto("http://localhost/")
    page.get_by_role("button", name="Customize").click(timeout=2500)
    page.get_by_role("checkbox", name="Today").uncheck()
    expect(page.get_by_text("Active users today", exact=True)).to_have_count(0)
    expect(page.get_by_text("Changes last until you leave Overview.")).to_be_visible()


def test_dashboard_view_changes_from_another_tab(page):
    page.goto("http://localhost/")
    page.get_by_role("button", name="Customize").click()
    page.get_by_label("View name").fill("Original")
    page.get_by_role("button", name="Save view").click()
    key = "agentlens:dashboard:v1:demo:demo@example.org"
    with page.expect_popup() as popup:
        page.evaluate("() => { window.open('about:blank') }")
    other = popup.value
    try:
        other.evaluate("""key => {
            const state = JSON.parse(localStorage.getItem(key));
            state.views.push({...state.views[0], name: "New"});
            localStorage.setItem(key, JSON.stringify(state));
        }""", key)
        expect(page.get_by_role("button", name="Apply New")).to_be_visible()
        page.get_by_role("checkbox", name="Charts").uncheck()
        other.evaluate("""key => {
            const state = JSON.parse(localStorage.getItem(key));
            state.views = state.views.filter(v => v.name !== "Original");
            localStorage.setItem(key, JSON.stringify(state));
        }""", key)
        page.get_by_label("View name").fill("Final")
        page.get_by_role("button", name="Save view").click()
        assert other.evaluate(
            "key => JSON.parse(localStorage.getItem(key)).views.map(v => v.name)", key
        ) == ["New", "Final"]
    finally:
        other.close()


def test_telemetry_visibility(page):
    page.route("**/api/me", team_viewer)
    signals = ["users", "session-counts"]
    page.route("**/api/telemetry", lambda route: route.fulfill(json=signals))
    page.goto("http://localhost/")
    nav = page.get_by_role("navigation", name="Primary")
    expect(nav.get_by_role("link", name="Users", exact=True)).to_be_visible()
    for label in ["Skills", "MCP Health", "Pull Requests", "Desktop", "Subagents", "Tickets"]:
        expect(nav.get_by_role("link", name=label, exact=True)).to_have_count(0)
    expect(page.get_by_text("Top skills", exact=True)).to_have_count(0)
    expect(page.get_by_text("Subagents", exact=True)).to_have_count(0)
    expect(page.get_by_text("Total sessions", exact=True)).to_be_visible()
    for label in ["Input tokens", "Output tokens", "API errors", "Error rate"]:
        expect(page.get_by_text(label, exact=True)).to_have_count(0)
    expect(nav.get_by_role("link", name="Connections")).to_be_visible()
    page.goto("http://localhost/skills")
    expect(page.get_by_text("No matching telemetry has been received.")).to_be_visible()
    signals.append("skills")
    page.reload()
    expect(nav.get_by_role("link", name="Skills", exact=True)).to_be_visible()
    page.goto("http://localhost/")
    expect(page.get_by_text("Top skills", exact=True)).to_be_visible()
    expect(page.get_by_text("Top models", exact=True)).to_have_count(0)

    signals.clear()
    page.reload()
    expect(page.get_by_text("No CLI activity rollups yet.", exact=False)).to_be_visible()
    expect(nav.get_by_role("link", name="Users", exact=True)).to_have_count(0)
    expect(page.locator("[data-dashboard-section]")).to_have_count(0)
    expect(nav.get_by_role("link", name="Personal usage")).to_be_visible()


def coverage_fixture(page, *, admin=False, security=False, custom=()):
    viewer = dict(email="member@example.org", demo=False, is_admin=admin, is_security=security)
    native = {
        name: dict(count=0, latest_at=None, measures={})
        for name in ("logs", "metrics", "traces")
    }
    data = dict(receiver_enabled=True, custom_signals=list(custom), native=native)
    page.route("**/api/me", lambda route: route.fulfill(json=viewer))
    page.route("**/api/telemetry", lambda route: route.fulfill(json=list(custom)))
    page.route("**/api/telemetry/coverage?*", lambda route: route.fulfill(json=data))
    return data


def test_coverage_empty_and_partial(page):
    data = coverage_fixture(page)
    data["receiver_enabled"] = False
    page.goto("http://localhost/telemetry-coverage?from=2026-02-01&to=2026-02-07")
    expect(page.get_by_text("Receiver disabled")).to_be_visible(timeout=2500)
    expect(page.get_by_text("No retained activity")).to_have_count(3)
    expect(page.get_by_role("link", name="Setup guide")).to_have_attribute(
        "href", re.compile(r"the-peretz/AgentLens/blob/main/docs/native-telemetry.md$")
    )
    data["receiver_enabled"] = True
    data["native"]["logs"]["latest_at"] = "2026-02-03T10:30:00Z"
    with page.expect_request("**/api/telemetry/coverage?*") as request:
        page.get_by_role("button", name="7d").click()
    assert parse_qs(urlsplit(request.value.url).query) == parse_qs(urlsplit(page.url).query)
    expect(page.get_by_text("No records in range")).to_be_visible()
    expect(page.get_by_text("2026-02-03 10:30 UTC", exact=False)).to_be_visible()


@pytest.mark.parametrize("admin,security", [(True, False), (False, True), (False, False)])
def test_coverage_native_roles(page, admin, security):
    data = coverage_fixture(page, admin=admin, security=security)
    data["native"]["metrics"].update(
        count=4, latest_at="2026-02-03T10:30:00Z",
        measures=dict(input_tokens=0, cost_usd=2.34, safety_events=2, pull_requests=3),
    )
    page.goto("http://localhost/?from=2026-02-01&to=2026-02-07")
    section = page.locator('[data-dashboard-section="native"]')
    expect(section).to_contain_text("Native Claude activity", timeout=2500)
    expect(section.locator("dd", has_text=re.compile("^0$"))).to_have_count(1)
    expect(section).not_to_contain_text("Output tokens")
    expect(page.get_by_text("No CLI activity rollups", exact=False)).to_have_count(0)
    expect(section.get_by_text("$2.34")).to_have_count(int(admin))
    expect(section.get_by_text("Safety events")).to_have_count(int(security))
    page.get_by_role("navigation", name="Primary").get_by_text("Telemetry Coverage").click()
    expect(page).to_have_url(re.compile(r"telemetry-coverage\?from=2026-02-01&to=2026-02-07"))
    expect(page.get_by_text("searchable pull requests", exact=False)).to_be_visible()
    expect(page.get_by_text("$2.34")).to_have_count(int(admin))
    expect(page.get_by_text("Safety events")).to_have_count(int(security))
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.get_by_text("Input tokens", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_coverage_mixed_layout_migration(page):
    data = coverage_fixture(page, custom=["users", "session-counts"])
    for name, requests in [("logs", 17), ("traces", 19)]:
        data["native"][name].update(
            count=requests, latest_at="2026-02-03T10:30:00Z", measures=dict(requests=requests)
        )
    page.add_init_script("""localStorage.setItem('agentlens:dashboard:v1:live:member@example.org',
        JSON.stringify({layout: {order: ['kpis','today','operations','charts','rankings'],
                                hidden: ['today']}}))""")
    page.goto("http://localhost/?from=2026-02-01&to=2026-02-07&group=Platform")
    section = page.locator('[data-dashboard-section="native"]')
    expect(section).to_contain_text("Organization-wide", timeout=2500)
    expect(section.locator("dd")).to_have_text(["17", "19"])
    expect(page.get_by_text("Total sessions", exact=True)).to_be_visible()
    expect(page.get_by_text("Sessions today", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Customize").click()
    page.get_by_role("checkbox", name="Native Claude activity").uncheck()
    expect(section).to_have_count(0)


def test_coverage_demo_is_read_only(page):
    page.goto("http://localhost/telemetry-coverage")
    expect(page.get_by_text("Read-only demo")).to_be_visible(timeout=2500)
    expect(page.get_by_role("link", name="Team deployment guide")).to_have_attribute(
        "href", re.compile(r"the-peretz/AgentLens/blob/main/docs/self-hosting.md$")
    )
    expect(page.get_by_text("Synthetic rollups", exact=False)).to_be_visible()
    expect(page.locator("main")).not_to_contain_text("Enable the receiver")
    expect(page.locator("main")).not_to_contain_text("Ask an administrator")


def test_coverage_rollup_sources(page):
    data = coverage_fixture(page)
    data["native"]["logs"].update(
        count=2, latest_at="2026-02-03T10:30:00Z", measures=dict(skills=1, subagents=1)
    )
    page.goto("http://localhost/telemetry-coverage?from=2026-02-01&to=2026-02-07")
    main = page.locator("main")
    expect(main).to_contain_text("Coralogix rollups", timeout=2500)
    expect(main).to_contain_text("Skill activations")
    expect(main).to_contain_text("Agent tool calls")
    expect(main).not_to_contain_text("Connect a collector")


@pytest.mark.parametrize("admin", [True, False])
def test_partial_fields_usage(page, admin):
    coverage_fixture(page, admin=admin, custom=[
        "models", "model-output", "users", "input", "billing",
    ])
    page.goto("http://localhost/usage")
    expect(page.get_by_text("Token breakdown per day")).to_be_visible()
    expect(page.get_by_test_id("usage-legend-output_tokens")).to_be_visible()
    expect(page.get_by_test_id("usage-legend-input_tokens")).to_have_count(0)
    expect(page.get_by_text("Cache-hit ratio")).to_have_count(0)
    expect(page.get_by_text("Cost per day by model")).to_have_count(0)
    page.get_by_role("button", name="By user").click()
    expect(page.get_by_test_id("usage-legend-input_tokens")).to_be_visible()
    expect(page.get_by_test_id("usage-legend-output_tokens")).to_have_count(0)
    expect(page.get_by_text("Cost per day by user")).to_have_count(int(admin))


def test_partial_fields_session_and_skill(page):
    coverage_fixture(page, admin=True, custom=["sessions", "skills", "billing", "input"])
    page.goto("http://localhost/skills")
    expect(page.get_by_text("Invocations", exact=True).first).to_be_visible()
    expect(page.get_by_text("Tokens (approx)", exact=True)).to_have_count(0)
    expect(page.get_by_text("Cost (approx)", exact=True)).to_have_count(0)
    page.goto("http://localhost/sessions")
    expect(page.get_by_text("Started", exact=True).first).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(re.compile(r"cost|tokens|\$", re.I))
    expect(page.locator('a[href^="/users/"]')).to_have_count(0)


def test_partial_fields_pr_uses_session_models_only(page):
    coverage_fixture(page, admin=True, custom=[
        "pull-requests", "sessions", "session-billing", "session-model-input",
    ])
    page.goto("http://localhost/pull-requests")
    table = page.get_by_role("table", name="PRs Claude opened")
    expect(table).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(re.compile(r"cost|\$", re.I))
    for path in ("users", "repos", "tickets"):
        expect(table.locator(f'a[href^="/{path}/"]')).to_have_count(0)
    table.locator('a[href^="/pull-requests/"]').first.click()
    expect(page.get_by_text("Input tokens", exact=True)).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(re.compile(r"cost|\$|tokens in / out", re.I))
    page.goto("http://localhost/impact")
    expect(page.get_by_label("PRs Claude opened")).to_be_visible()
    expect(page.get_by_label("PR ROI scenario")).to_have_count(0)


def test_partial_fields_export_demo(page):
    page.goto("http://localhost/usage")
    with page.expect_download() as download, page.expect_request("**/api/export/usage?*") as req:
        page.get_by_role("button", name="Export CSV").click()
    assert parse_qs(urlsplit(req.value.url).query)["measured_only"] == ["true"]
    assert "cost_usd" in download.value.path().read_text().splitlines()[0]
