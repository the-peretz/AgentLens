"""Check a built demo locally or on GitHub Pages with a disposable Chromium context."""

import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

directory = Path(__file__).resolve().parent
dist = directory.parent / "dist-tour"
origin = sys.argv[1] if len(sys.argv) > 1 else "http://localhost/AgentLens/"


def local(route):
    url = urlsplit(route.request.url)
    target = (dist / (url.path.removeprefix("/AgentLens/") or "index.html")).resolve()
    if url.hostname == "localhost" and dist in target.parents and target.is_file():
        route.fulfill(path=target)
    else:
        route.abort()


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    )
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 640})
        if os.getenv("RENDER_PREVIEW") == "1":
            page.goto((directory / "preview.html").as_uri())
            page.evaluate("document.fonts.ready")
            page.screenshot(path=directory / "public/social-preview.png")
        if len(sys.argv) == 1:
            page.route("**/*", local)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda msg: errors.append(msg.text[:140]) if msg.type == "error" else None,
        )
        page.set_default_timeout(10000)
        requests = []
        page.on("request", lambda request: requests.append(urlsplit(request.url).path))

        def loaded(chunk):
            return any(f"/{chunk}-" in path and path.endswith(".js") for path in requests)

        page.goto(origin)
        expect(page.get_by_label("Operations")).to_contain_text("$800.00")
        page.get_by_label("Group filter").select_option("Product")
        expect(page.get_by_text("6 members", exact=False).first).to_be_visible()
        page.get_by_role("button", name="7 days").click()
        page.get_by_role("button", name="Customize").click()
        page.get_by_label("View name").fill("Weekly")
        page.get_by_role("button", name="Save view").click()
        page.get_by_label("Group filter").select_option("")
        page.get_by_role("button", name="30 days").click()
        page.get_by_role("button", name="Apply Weekly").click()
        expect(page.get_by_label("Group filter")).to_have_value("Product")
        expect(page.get_by_role("button", name="7 days")).to_have_attribute("aria-pressed", "true")
        assert not any(loaded(name) for name in (
            "Skills", "SkillDetail", "sample-7", "sample-14", "sample-30",
            "sample-common", "sample-details"
        )), requests
        page.get_by_role("link", name="Skills", exact=True).click()
        expect(page.locator("h1")).to_have_text("Skills")
        expect(page.get_by_text("review", exact=True).first).to_be_visible()
        assert loaded("Skills") and loaded("sample-7"), requests
        assert not loaded("SkillDetail") and not loaded("sample-30"), requests
        assert not loaded("sample-14"), requests
        with page.expect_request("**/sample-14-*.js"):
            page.get_by_role("button", name="14 days").click()
        page.get_by_role("button", name="7 days").click()
        page.get_by_text("review", exact=True).first.click()
        expect(page.locator("h1")).to_have_text("review")
        assert loaded("SkillDetail"), requests
        page.get_by_role("link", name="MCP Health").click()
        page.get_by_text("docs", exact=True).first.click()
        expect(page.locator("h1")).to_have_text("docs")
        page.get_by_role("link", name="Usage", exact=True).first.click()
        expect(page.get_by_text("Cost", exact=False).first).to_be_visible()
        page.get_by_role("button", name="30 days").click()
        workspace = page.locator(".workspace")

        def visit(label):
            page.locator("nav").get_by_role("link", name=label, exact=True).click()

        for label, content in {
            "Security": "Coverage",
            "Seat Adoption": "Total active seats",
            "Extra Usage": "Total extra spend",
            "Impact": "Lines added",
            "Tickets": "Median",
            "Repos & Context": "Repositories",
            "Desktop": "Telemetry from",
            "Findings": "Medium severity",
            "Users": "Export CSV",
            "Sessions": "History",
            "Subagents": "Launches",
        }.items():
            visit(label)
            expect(workspace).to_contain_text(content)
            if label == "Security":
                events = workspace.get_by_role("table", name="Recent security events")
                expect(events).to_contain_text("collector.pair")
                workspace.get_by_role("searchbox", name="Search security events").fill("401")
                expect(events).to_contain_text("ingest.budget")
                expect(events).not_to_contain_text("collector.pair")
            if label == "Impact":
                page.get_by_label("Minutes saved per PR").fill("15")
                page.get_by_label("Hourly value (USD)").fill("80")
                expect(page.get_by_label("PR ROI scenario")).to_contain_text("Break-even")
            assert not page.locator("input[type=password],input[type=file]").count()

        visit("Pull Requests")
        search = workspace.get_by_role("searchbox", name="Search pull requests")
        workspace.get_by_role("button", name="Next →").click()
        expect(workspace).to_contain_text("Showing 26–")
        search.fill("example/")
        expect(workspace).to_contain_text("Showing 1–25")
        search.fill("no-such-pull-request")
        expect(workspace).to_contain_text("No matching pull requests.")
        workspace.get_by_role("button", name="Clear search").click()
        expect(search).to_have_value("")
        expect(workspace.get_by_role("table", name="PRs Claude opened")).to_be_visible()

        assert loaded("sample-30") and not loaded("sample-details"), requests
        for section, detail in {
            "tickets": "Last activity",
            "sessions": "Duration",
            "repos": "Contributors",
            "users": "API errors",
        }.items():
            visit("Pull Requests")
            expect(workspace).to_contain_text("Median cost")
            workspace.locator('a[href*="/pull-requests/"]').first.click()
            expect(workspace).to_contain_text("Tokens in / out")
            if section == "tickets":
                assert loaded("sample-details"), requests
                page.reload()
                expect(workspace).to_contain_text("Tokens in / out")
            workspace.locator(f'a[href*="/{section}/"]').first.click()
            expect(workspace).to_contain_text(detail)

        page.get_by_role("button", name="Walkthrough", exact=True).click()
        page.locator("video").evaluate("""v => new Promise((resolve,reject) => {
            if (v.currentTime > 0) return resolve();
            v.ontimeupdate = () => { if (v.currentTime > 0) resolve() };
            setTimeout(() => reject(new Error("Playback failed: " + v.error?.message)),10000);
        })""")
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Menu", exact=True).click()
        visit("Overview")
        expect(page.get_by_role("heading", name="Overview")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not page.locator("input[type=password]").count()
        expect(page.locator('meta[property="og:image"]')).to_have_attribute(
            "content", "https://the-peretz.github.io/AgentLens/social-preview.png"
        )
        assert not any("/api/" in path or path.endswith(".json") for path in requests), requests
        print(
            "All 16 sections, PR drill-downs, filters, video and mobile navigation passed"
        )
    finally:
        print("Page errors", locals().get("errors", [])[:4])
        browser.close()
    assert not errors
