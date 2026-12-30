"""The sync extension's options page, and what the Extra Usage page says about months."""

from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_dashboard import browser, demo, page  # noqa: F401

EXTENSION = Path(__file__).resolve().parents[2] / "tools/claude-sync-extension"
ORIGIN = "https://extension.example.org"
CHROME = """
window.stored = {};
window.chrome = {
  storage: {
    local: {
      get: async () => ({ ...window.stored }),
      set: async (values) => Object.assign(window.stored, values),
      remove: async (key) => delete window.stored[key],
    },
    onChanged: { addListener() {} },
  },
  alarms: { get: async () => undefined },
  runtime: { sendMessage: (message) => (window.sent = message) },
};
"""


@pytest.fixture
def options(browser):  # noqa: F811
    tabs = []

    def open_page(seats=(), usage=(), stored=None):
        names = {"/api/seats/orgs": list(seats), "/api/extra-usage/orgs": list(usage)}

        def serve(route):
            url = route.request.url
            if url.startswith("https://dashboard.example.org/"):
                body = {"orgs": names[url.removeprefix("https://dashboard.example.org")]}
                route.fulfill(
                    json=body,
                    headers={
                        "Access-Control-Allow-Origin": ORIGIN,
                        "Access-Control-Allow-Credentials": "true",
                    },
                )
                return
            path = EXTENSION / url.removeprefix(ORIGIN + "/")
            kind = "text/javascript" if path.suffix == ".js" else "text/html"
            route.fulfill(path=path, content_type=kind)

        tab = browser.new_page()
        tabs.append(tab)
        tab.set_default_timeout(8000)
        errors = []
        tab.on("pageerror", lambda error: errors.append(str(error)))
        tab.route("**/*", serve)
        tab.add_init_script(CHROME + f"window.stored = {stored or {}};")
        tab.goto(ORIGIN + "/options.html")
        expect(tab.get_by_role("button", name="Save mapping")).to_be_enabled()
        return tab, errors

    yield open_page
    for tab in tabs:
        tab.close()


def test_new_installation_can_name_organizations(options):
    tab, errors = options()
    tab.get_by_role("button", name="Add org").click()
    tab.get_by_label("Claude organization UUID").fill("00000000-0000-0000-0000-000000000001")
    tab.get_by_label("Seats organization").fill("  Example Team ")
    tab.get_by_label("Extra usage organization").fill("example team")
    tab.get_by_role("button", name="Save mapping").click()
    expect(tab.get_by_text("Mapping saved.")).to_be_visible()
    saved = tab.evaluate("window.stored.config.orgs[0]")
    assert (saved["seatsName"], saved["extraUsageName"]) == ("Example Team", "example team")
    expect(tab.get_by_text("New name")).to_have_count(0)
    tab.get_by_role("button", name="Run now").click()
    assert tab.evaluate("window.sent") == "run-now"
    assert not errors


def test_known_names_are_suggested_and_new_ones_flagged(options):
    org = {"uuid": "u1", "label": "One", "seatsName": "Corp", "extraUsageName": "corp"}
    tab, errors = options(["Corp"], ["corp"], {"config": {"orgs": [org]}})
    seats = tab.get_by_label("Seats organization")
    usage = tab.get_by_label("Extra usage organization")
    expect(seats).to_have_value("Corp")
    expect(tab.locator("#seats-org-names option")).to_have_attribute("value", "Corp")
    expect(tab.locator("#usage-org-names option")).to_have_attribute("value", "corp")
    expect(tab.get_by_text("New name")).to_have_count(0)
    usage.fill("Corp")  # extra usage names are not case sensitive
    expect(tab.get_by_text("New name")).to_have_count(0)
    seats.fill("corp")  # seats names are
    expect(tab.get_by_text("New name")).to_have_count(1)
    expect(tab.get_by_role("button", name="Run now")).to_be_disabled()
    expect(tab.get_by_text("Save your changes before running.")).to_be_visible()
    seats.fill("")
    expect(tab.get_by_text("New name")).to_have_count(0)
    assert not errors


def test_extra_usage_page_says_which_months_can_appear(page):  # noqa: F811
    page.goto("http://localhost/extra-usage")
    expect(page.get_by_text("can add only April, June, September and November")).to_be_visible()
