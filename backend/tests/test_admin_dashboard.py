"""Exercise the production workspace bundle with isolated, synthetic team data."""

import datetime as dt
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from app.config import get_settings
from app.integrations import reports
from app.models import AutomationDelivery, NativeObservation
from app.services.diagnostics import record_export

ORIGIN = "https://dashboard.example.org"


def test_workspace(database, monkeypatch):
    from app.main import create_app

    settings = get_settings()
    monkeypatch.setattr(settings, "workspace_org", "Northstar")
    monkeypatch.setattr(settings, "workspace_team", "Engineering")
    monkeypatch.setattr(settings, "workspace_members", "admin@example.org,member@example.org")
    monkeypatch.setattr(settings, "otlp_bearer_token", "synthetic")
    monkeypatch.setattr(reports, "configured_channels", lambda: {"email": True, "slack": False})
    monkeypatch.setattr(reports, "_email", lambda *args, **kwargs: None)
    monkeypatch.setattr(reports, "_slack", lambda *args, **kwargs: None)
    with (
        TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as client,
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 980}, timezone_id="UTC")
            page.set_default_timeout(5000)
            errors = []
            admin_calls = []
            email = "admin@example.org"
            demo = False
            fail_save = True
            fail_preview = False

            def serve(route):
                req = route.request
                url = urlsplit(req.url)
                if url.hostname != "dashboard.example.org" or (
                    req.method != "GET"
                    and (url.path != "/api/admin/automation" or req.method != "PUT")
                ):
                    errors.append(req.url)
                    route.abort()
                    return
                if url.path.startswith("/api/admin/"):
                    admin_calls.append(url.path)
                if (fail_save and req.method == "PUT") or (
                    fail_preview and url.path.endswith("/preview")
                ):
                    route.fulfill(status=503, json={})
                    return
                result = client.request(
                    req.method,
                    req.url,
                    headers={
                        "X-Forwarded-Email": email,
                        **{k: v for k, v in req.headers.items() if k in ("origin", "content-type")},
                    },
                    content=req.post_data_buffer,
                )
                if result.status_code >= 400:
                    errors.append((url.path, result.status_code))
                if url.path == "/api/me" and demo:
                    route.fulfill(json={**result.json(), "demo": True})
                    return
                route.fulfill(
                    status=result.status_code,
                    body=result.content,
                    content_type=result.headers.get("content-type"),
                )

            page.route("**/*", serve)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(ORIGIN + "/connections")
            page.locator("main").get_by_role("link", name="Open workspace").click()
            for label in (
                "Northstar",
                "Engineering",
                "Confirm access",
                "Connect a source",
                "Verify activity",
                "Spend unavailable",
                "cost_usd",
            ):
                expect(page.get_by_text(label).first).to_be_visible()
            expect(page.get_by_text("Missing", exact=True)).to_have_count(3)
            now = dt.datetime.now(dt.UTC)
            with database.begin() as conn:
                yesterday = now - dt.timedelta(days=1)
                record_export(conn, "metrics", now - dt.timedelta(days=2), 0, 2, 1, None)
                record_export(conn, "logs", now, 0, 1, 0, None)
                conn.execute(
                    NativeObservation.__table__.insert().values(
                        fingerprint="a" * 64,
                        date=yesterday.date(),
                        occurred_at=yesterday,
                        signal="logs",
                        name="api_request",
                        measures={
                            "cost_usd": 395.20,
                            "requests": 1,
                            "input_tokens": 1200,
                            "output_tokens": 100,
                            "tool_calls": 2,
                        },
                    )
                )
                conn.execute(
                    AutomationDelivery.__table__.insert().values(
                        kind="daily",
                        period=yesterday.date().isoformat(),
                        channel="email",
                        created_at=yesterday,
                        status="sent",
                    )
                )
            page.get_by_role("button", name="Refresh diagnostics").click()
            expect(page.get_by_text("Stale", exact=True)).to_be_visible()
            expect(page.get_by_text("Fresh", exact=True)).to_be_visible()
            expect(page.get_by_text("No new records in 24 hours", exact=False)).to_be_visible()
            expect(page.get_by_label("Slack reports")).to_be_disabled()
            save = page.get_by_role("button", name="Save changes")
            fail_preview = True
            page.get_by_label("Spend source").select_option("logs")
            expect(page.get_by_text("Preview unavailable", exact=False)).to_be_visible()
            expect(page.get_by_label("Email reports")).to_be_disabled()
            fail_preview = False
            page.get_by_role("button", name="Retry preview").click()
            page.get_by_label("Monthly budget").fill("550.25")
            page.get_by_label("Warning (%)").fill("65")
            page.get_by_label("Frequency").select_option("daily")
            expect(page.get_by_label("Weekday")).to_have_count(0)
            page.get_by_label("Frequency").select_option("weekly")
            page.get_by_label("Weekday").select_option("4")
            page.get_by_label("Hour (UTC)").select_option("14")
            expect(page.get_by_text("Warning at 65%", exact=False)).to_be_visible()
            page.get_by_label("Email reports").check()
            page.get_by_label("Email alerts").check()
            save.click()
            expect(page.get_by_text("Couldn’t save", exact=False)).to_be_visible()
            fail_save = False
            save.click()
            expect(page.get_by_text("Changes saved", exact=True)).to_be_visible()
            page.reload()
            expect(page.get_by_label("Email reports")).to_be_checked()
            expect(page.get_by_label("Email alerts")).to_be_checked()
            expect(page.get_by_label("Weekday")).to_have_value("4")
            expect(page.get_by_label("Hour (UTC)")).to_have_value("14")
            expect(page.get_by_text("Warning at 65%", exact=False)).to_be_visible()
            expect(page.get_by_text("sent", exact=True)).to_be_visible()
            expect(page.get_by_text("spend: $395.20", exact=False)).to_be_visible()
            if now.day > 1:
                expect(page.get_by_text("$395.20 spent", exact=True)).to_be_visible()
                expect(page.get_by_text("Budget warning", exact=True)).to_be_visible()
            if os.getenv("CAPTURE_WORKSPACE") == "1":
                page.evaluate("document.fonts.ready")
                page.mouse.move(0, 0)
                page.screenshot(
                    path=Path(__file__).resolve().parents[2] / "docs/images/workspace.png",
                    animations="disabled",
                    full_page=True,
                )
            page.set_viewport_size({"width": 375, "height": 800})
            expect(save).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            fail_preview = True
            page.get_by_label("Spend source").select_option("metrics")
            expect(page.get_by_text("Preview unavailable", exact=False)).to_be_visible()
            expect(save).to_be_disabled()
            pause = page.get_by_role("button", name="Pause all delivery")
            pause.click()
            expect(page.get_by_text("Changes saved", exact=True)).to_be_visible()
            page.reload()
            expect(page.get_by_text("Preview unavailable", exact=False)).to_be_visible()
            expect(page.get_by_label("Spend source")).to_have_value("logs")
            expect(page.get_by_label("Monthly budget")).to_have_value("550.25")
            expect(page.get_by_label("Email reports")).not_to_be_checked()
            expect(page.get_by_label("Email alerts")).not_to_be_checked()
            expect(pause).to_have_count(0)
            expect(page.get_by_text("1 export · 1 accepted", exact=False)).to_be_visible()
            for email, demo in (("member@example.org", False), ("admin@example.org", True)):
                admin_calls.clear()
                page.goto(ORIGIN + "/workspace")
                expect(page.get_by_text("Self-hosted admins only")).to_be_visible()
                expect(page.get_by_role("link", name="Workspace")).to_have_count(0)
                assert not admin_calls
            assert not errors
        finally:
            browser.close()
