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


def utc_today():
    return dt.datetime.now(dt.UTC).date()


def patch_json(page, demo, pattern, change):  # noqa: F811
    def serve(route):
        data = demo.get(route.request.url).json()
        change(data)
        route.fulfill(json=data)

    page.route(pattern, serve)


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
