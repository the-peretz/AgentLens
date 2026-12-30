"""Overview comparisons and averages, UTC date ranges, and dashboard navigation."""

import datetime as dt
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect
from sqlalchemy.orm import Session
from test_dashboard import browser, demo, page  # noqa: F401 (shared fixtures)

from app import models as m


@pytest.mark.parametrize(
    ("today", "until", "current", "previous"),
    [
        ((2001, 4, 1), (2001, 4, 1), 0, 0),
        ((2001, 4, 5), (2001, 4, 5), 400, 400),
        ((2001, 4, 30), (2001, 4, 30), 2900, 2900),
        ((2001, 4, 20), (2001, 4, 10), 1000, 1000),
        ((2001, 4, 20), (2001, 3, 10), 0, 0),
        # February is shorter than the part of March that has completed.
        ((2001, 3, 31), (2001, 3, 31), 3000, 2800),
    ],
)
def test_previous_month_covers_the_same_days(
    database, monkeypatch, today, until, current, previous
):
    from app.services import overview

    today, until = dt.date(*today), dt.date(*until)

    class Today(dt.date):
        @classmethod
        def today(cls):
            return today

    monkeypatch.setattr(overview, "dt", SimpleNamespace(date=Today, timedelta=dt.timedelta))
    with Session(database) as db:
        day = dt.date(2001, 1, 1)
        while day < today:
            db.add(m.DailyUserStats(date=day, user_email="steady@example.org", cost_usd=100))
            day += dt.timedelta(days=1)
        db.flush()
        kpis = overview.overview_stats(db, since=until, until=until)["kpis"]
        db.rollback()
    assert (kpis["cost_mtd"], kpis["cost_prev_month"]) == (current, previous)


@pytest.mark.parametrize(
    ("quiet_day_recorded", "group", "current", "previous"),
    [
        # Yesterday (3 April) is not rolled up yet: compare 1-2 April.
        (False, None, 200, 200),
        # 3 April was rolled up and had no usage: it counts as a day.
        (True, None, 200, 300),
        # A group with no recent rows still compares the company's rolled-up days.
        (False, {"early@example.org"}, 100, 200),
    ],
)
def test_previous_month_stops_at_the_last_rolled_up_day(
    database, monkeypatch, quiet_day_recorded, group, current, previous
):
    from app.services import overview

    class Today(dt.date):
        @classmethod
        def today(cls):
            return dt.date(2001, 4, 4)

    monkeypatch.setattr(overview, "dt", SimpleNamespace(date=Today, timedelta=dt.timedelta))
    with Session(database) as db:
        for email, day, last in (
            ("steady@example.org", dt.date(2001, 3, 1), dt.date(2001, 4, 2)),
            ("early@example.org", dt.date(2001, 3, 1), dt.date(2001, 3, 2)),
            ("early@example.org", dt.date(2001, 4, 1), dt.date(2001, 4, 1)),
        ):
            while day <= last:
                db.add(m.DailyUserStats(date=day, user_email=email, cost_usd=100))
                day += dt.timedelta(days=1)
        db.add(m.RollupRun(run_date=dt.date(2001, 4, 3), job="users",
                           status="completed" if quiet_day_recorded else "failed"))
        db.flush()
        until = dt.date(2001, 4, 4)
        kpis = overview.overview_stats(db, since=until, until=until, emails=group)["kpis"]
        db.rollback()
    if group is None:
        # "early" adds 100 on 1-2 March and on 1 April.
        current, previous = current + 100, previous + 200
    assert (kpis["cost_mtd"], kpis["cost_prev_month"]) == (current, previous)


def test_context_files_reports_the_total(database):
    from app.services import analytics

    day = dt.date(2001, 1, 1)
    with Session(database) as db:
        for i in range(250):
            db.add(m.DailyContextStats(
                date=day, file_path=f"/work/example/rules-{i}.md",
                memory_type="Project", sessions_loaded=i + 1,
            ))
        db.flush()
        result = analytics.context_files(db, since=day, until=day)
        empty = analytics.context_files(db, since=dt.date(2000, 1, 1), until=dt.date(2000, 1, 1))
        db.rollback()
    assert result["total"] == 250
    assert len(result["files"]) == 200
    assert result["files"][0]["sessions_loaded"] == 250
    assert empty == {"files": [], "total": 0}


def utc_today():
    return dt.datetime.now(dt.UTC).date()


def patch_json(page, demo, pattern, change):  # noqa: F811
    def serve(route):
        data = demo.get(route.request.url).json()
        change(data)
        route.fulfill(json=data)

    page.route(pattern, serve)


def test_cost_comparison_is_labelled_as_the_same_days(page, demo):  # noqa: F811
    month = utc_today().replace(day=1).isoformat()
    patch_json(page, demo, "**/api/overview?*", lambda data: data["kpis"].update(
        cost_mtd=800, cost_prev_month=400, cost_mtd_month=month
    ))
    page.goto("http://localhost/")
    expect(page.get_by_text("vs same days last month ($400.00)")).to_be_visible()


@pytest.mark.parametrize(
    ("first", "last", "total", "average"),
    [
        (2, 1, 68, 34),  # two completed days
        (7, 0, 70, 10),  # the 7-day preset: today has not completed
        (3, 3, 12, 12),  # a single day
    ],
)
def test_daily_average_counts_completed_days(page, demo, first, last, total, average):  # noqa: F811
    patch_json(page, demo, "**/api/overview?*",
               lambda data: data["kpis"].update(total_sessions=total))
    start, end = (utc_today() - dt.timedelta(days=n) for n in (first, last))
    page.goto(f"http://localhost/?from={start}&to={end}")
    expect(page.get_by_text(f"{average} / day avg", exact=True)).to_be_visible()


def test_overview_links_keep_the_selected_dates(page):  # noqa: F811
    end = utc_today() - dt.timedelta(days=1)
    query = f"?from={end - dt.timedelta(days=6)}&to={end}"
    page.goto("http://localhost/" + query)
    main = page.locator("main")
    for name in ("View usage →", "All skills →"):
        expect(main.get_by_role("link", name=name)).to_have_attribute(
            "href", re.compile(re.escape(query) + "$")
        )
    model = main.locator('a[href^="/usage"]').filter(has=page.locator("span.font-mono"))
    expect(model.first).to_have_attribute("href", "/usage" + query)
    skill = main.locator('a[href^="/skills/"]').first
    expect(skill).to_have_attribute("href", re.compile(r"^/skills/[^?]+" + re.escape(query)))
    skill.click()
    expect(page).to_have_url(re.compile(r"/skills/[^?]+" + re.escape(query) + "$"))


def test_skill_flow_opens_the_mcp_server(page):  # noqa: F811
    page.goto("http://localhost/")
    page.locator('main a[href^="/skills/"]').first.click()
    query = urlsplit(page.url).query
    page.get_by_role("button", name="Load graph").click()
    node = page.locator('main svg a[href^="/mcp"]').first
    expect(node).to_have_attribute("href", re.compile(r"^/mcp-health/[^/?]+"))
    href = node.get_attribute("href")
    assert urlsplit(href).query == query
    node.click()
    expect(page).to_have_url("http://localhost" + href)
    expect(page.get_by_role("link", name="← MCP Health")).to_be_visible()


@pytest.mark.parametrize("path", ["/no-such-page", "/skills/a/b"])
def test_unknown_address_shows_not_found_with_navigation(page, path):  # noqa: F811
    page.goto("http://localhost/")
    # Navigate inside the app; the server answers some unknown paths itself.
    page.evaluate(
        "path => { history.pushState({}, '', path); dispatchEvent(new PopStateEvent('popstate')) }",
        path,
    )
    expect(page.locator("main").get_by_text("Page not found")).to_be_visible()
    page.locator("main").get_by_role("link", name="Return to Overview").click()
    expect(page.get_by_text("Top skills", exact=True)).to_be_visible()
    expect(page.get_by_role("navigation", name="Primary")).to_be_visible()


@pytest.mark.parametrize(
    ("zone", "hour"), [("America/Los_Angeles", 5), ("Pacific/Auckland", 20)]
)
def test_date_ranges_follow_utc(demo, browser, zone, hour):  # noqa: F811
    today = utc_today()

    def serve(route):
        response = demo.get(route.request.url)
        route.fulfill(
            status=response.status_code,
            content_type=response.headers.get("content-type"),
            body=response.content,
        )

    def days_back(days):
        return (today - dt.timedelta(days=days)).isoformat()

    tab = browser.new_page(timezone_id=zone)
    try:
        tab.set_default_timeout(8000)
        tab.route("**/*", serve)
        tab.clock.set_fixed_time(dt.datetime.combine(today, dt.time(hour), dt.UTC))
        with tab.expect_request("**/api/overview?*") as request:
            tab.goto("http://localhost/")
        sent = parse_qs(urlsplit(request.value.url).query)
        assert (sent["from"], sent["to"]) == ([days_back(30)], [today.isoformat()])
        expect(tab.get_by_role("button", name="30d")).to_have_attribute("aria-pressed", "true")
        tab.get_by_role("button", name="7d").click()
        expect(tab).to_have_url(f"http://localhost/?from={days_back(7)}&to={today}")
        expect(tab.get_by_role("button", name="7d")).to_have_attribute("aria-pressed", "true")
    finally:
        tab.close()


def test_context_files_table_says_it_is_cut_off(page):  # noqa: F811
    files = [
        {"file_path": f"/work/example/rules-{i}.md", "memory_type": "Project",
         "sessions_loaded": 300 - i}
        for i in range(200)
    ]
    page.route("**/api/context?*", lambda route: route.fulfill(
        json={"files": files, "total": 1250}
    ))
    page.goto("http://localhost/repos")
    expect(page.get_by_text("Showing the 200 most loaded of 1,250 files")).to_be_visible()


def test_budget_off_points_to_the_workspace_page(page, demo):  # noqa: F811
    patch_json(page, demo, "**/api/overview/operations", lambda data: data.update(
        budget={"state": "off", "spent_usd": 870, "limit_usd": 0}
    ))
    page.goto("http://localhost/")
    panel = page.get_by_label("Operations")
    expect(panel).to_contain_text("Budget off")
    expect(panel).not_to_contain_text("MONTHLY_CLI_BUDGET_USD")
    expect(panel.get_by_role("link", name="Workspace page")).to_have_attribute("href", "/workspace")
