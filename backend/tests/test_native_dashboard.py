"""Real team API and Chromium, synthetic sender and ephemeral PostgreSQL only."""

import os
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from app.config import get_settings

ORIGIN = "https://dashboard.example.org"


def test_native_dashboard(database, monkeypatch):
    from app.main import create_app

    token = "synthetic-test-receiver"
    monkeypatch.setattr(get_settings(), "otlp_bearer_token", token)
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as client:
        now = time.time_ns()
        events = []
        for i in range(12):
            attrs = {
                "input_tokens": "103",
                "output_tokens": "29",
                "cost_usd": "0.014",
                "duration_ms": "840",
                "session.id": f"sample-{i // 3}",
            }
            events.append(
                {
                    "timeUnixNano": str(now - i),
                    "eventName": "claude_code.api_request",
                    "attributes": [
                        {"key": k, "value": {"stringValue": v}} for k, v in attrs.items()
                    ],
                }
            )

        def counter(name, value, kind=None):
            point = {"timeUnixNano": str(now), "asInt": str(value)}
            if kind:
                point["attributes"] = [{"key": "type", "value": {"stringValue": kind}}]
            return {
                "name": "claude_code." + name,
                "sum": {
                    "aggregationTemporality": 1,
                    "isMonotonic": True,
                    "dataPoints": [point],
                },
            }

        metrics = [
            counter("pull_request.count", 3),
            counter("commit.count", 7),
            counter("lines_of_code.count", 132, "added"),
            counter("lines_of_code.count", 41, "removed"),
            counter("session.count", 4),
            counter("token.usage", 1236, "input"),
            counter("token.usage", 348, "output"),
        ]
        spans = [
            {
                "name": "claude_code." + name,
                "startTimeUnixNano": str(now - duration * 1_000_000),
                "endTimeUnixNano": str(now),
                "traceId": "a" * 32,
                "spanId": f"{i:016x}",
            }
            for i, (name, duration) in enumerate(
                [
                    ("interaction", 1480),
                    ("llm_request", 840),
                    ("tool", 35),
                    ("hook", 10),
                ],
                start=1,
            )
        ]
        payloads = {
            "logs": {"resourceLogs": [{"scopeLogs": [{"logRecords": events}]}]},
            "metrics": {"resourceMetrics": [{"scopeMetrics": [{"metrics": metrics}]}]},
            "traces": {"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]},
        }
        for signal, payload in payloads.items():
            response = client.post(
                "/api/ingest/otlp/v1/" + signal,
                headers={"Authorization": "Bearer " + token},
                json=payload,
            )
            assert response.status_code == 200 and response.json() == {}

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
            )
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 940}, timezone_id="UTC")
                page.set_default_timeout(8000)
                errors = []

                def serve(route):
                    url = urlsplit(route.request.url)
                    if url.hostname != "dashboard.example.org" or route.request.method != "GET":
                        errors.append("Unexpected request")
                        route.abort()
                        return
                    result = client.get(
                        route.request.url, headers={"X-Forwarded-Email": "admin@example.org"}
                    )
                    if result.status_code >= 400:
                        errors.append(url.path)
                    route.fulfill(
                        status=result.status_code,
                        body=result.content,
                        content_type=result.headers.get("content-type"),
                    )

                page.route("**/*", serve)
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.goto(ORIGIN)
                expect(page.get_by_text("1,236", exact=False).first).to_be_visible()
                expect(page.get_by_role("link", name="Pull Requests")).to_have_count(0)
                page.get_by_role("navigation").get_by_role(
                    "link", name="Telemetry Coverage"
                ).click()
                expect(page.get_by_text("Receiver enabled", exact=True)).to_be_visible()
                expect(page.get_by_text("1,236", exact=False).first).to_be_visible()
                expect(page.get_by_text("1,236", exact=True)).to_have_count(2)
                expect(page.get_by_text("2,472", exact=True)).to_have_count(0)
                expect(page.get_by_text("Interactions", exact=True)).to_be_visible()
                assert "sample-0" not in page.locator("body").inner_text()
                assert not errors
                if os.getenv("CAPTURE_COVERAGE") == "1":
                    page.evaluate("document.fonts.ready")
                    page.mouse.move(0, 0)
                    page.screenshot(
                        path=Path(__file__).resolve().parents[2]
                        / "docs/images/telemetry-coverage.png",
                        animations="disabled",
                    )
            finally:
                browser.close()
