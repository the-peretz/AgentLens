"""Export fictional records only from the disposable snapshot-tour database."""

import datetime as dt
import json
import sys

from app.config import get_settings
from app.demo import PEOPLE, REPOS, SKILLS
from app.main import app
from fastapi.testclient import TestClient

settings = get_settings()
if (
    not settings.agentlens_demo
    or settings.database_url != "postgresql+psycopg://postgres@db/postgres"
):
    raise RuntimeError(
        "Run through scripts/snapshot-tour.py in the isolated demo network"
    )
today = dt.datetime.now(dt.timezone.utc).date()
output = {"date": str(today)}
emails = [name.split()[0].lower() + "@example.org" for name in PEOPLE]
with TestClient(app, base_url="http://localhost") as client:

    def fetch(path, optional=False, **filters):
        response = client.get("/api/" + path, params=filters)
        if optional and response.status_code == 404:
            return None
        if not response.is_success:
            print(
                path,
                filters,
                response.status_code,
                response.text[:180],
                file=sys.stderr,
            )
        response.raise_for_status()
        return response.json()

    for path in (
        "groups",
        "overview/today",
        "sessions/recent",
        "security/identity",
        "seats/multi-seat",
        "extra-usage/months",
    ):
        output[path] = fetch(path)
    for days in (30, 60, 90):
        output[f"extra-usage/{days}"] = fetch("extra-usage", days=days)
    for email in emails:
        path = f"seats/multi-seat/{email}/timeline"
        output[path] = fetch(path, optional=True)
    for days in (7, 14, 30):
        window = {"from": today - dt.timedelta(days=days), "to": today}
        page = {}
        for path in (
            "skills",
            "mcp",
            "repos",
            "context",
            "impact",
            "pull-requests",
            "findings",
            "model-usage/mix",
            "security/board",
            *(
                "cowork/" + s
                for s in (
                    "overview",
                    "users",
                    "models",
                    "tools",
                    "hooks",
                    "plugins",
                    "mcp",
                )
            ),
        ):
            page[path] = fetch(path, **window)
        for team in ("", "Platform", "Product"):
            group = {"group": team} if team else {}
            suffix = "/" + team if team else ""
            for path in (
                "overview",
                "security/inventory",
                "users",
                "tickets",
                "subagents",
                "sessions",
            ):
                options = (
                    {"limit": 1000} if path in {"users", "sessions", "tickets"} else {}
                )
                page[path + suffix] = fetch(path, **window, **group, **options)
            page["seats/adoption" + suffix] = fetch(
                "seats/adoption", days=days, **group
            )
            for agent in ("Explore", "Plan", "general-purpose"):
                path = "subagents/types/" + agent
                page[path + suffix] = fetch(path, optional=True, **window, **group)
        for key in ("model", "user"):
            page["usage/" + key] = fetch("usage", group_by=key, **window)
        for email in emails:
            for stem in (
                "users",
                "model-usage/user",
                "security/users",
                "subagents/users",
            ):
                path = f"{stem}/{email}"
                page[path] = fetch(path, optional=True, **window)
            page["pull-requests/" + email] = fetch(
                "pull-requests", user=email, **window
            )
        for repo in REPOS:
            page["repos/" + repo] = fetch("repos/" + repo, **window)
            page["pull-requests/" + repo] = fetch("pull-requests", repo=repo, **window)
        for name in SKILLS:
            for suffix in ("", "/flow"):
                path = "skills/" + name + suffix
                page[path] = fetch(path, **window)
        for name in ("design", "issues", "docs"):
            page["mcp/" + name] = fetch("mcp/" + name, **window)
        output[str(days)] = page
        print("Exported", days, "days", file=sys.stderr)
    full = output["30"]
    details = {}
    for session in full["sessions"]["sessions"] + output["sessions/recent"]["sessions"]:
        path = "sessions/" + session["session_id"]
        details[path] = fetch(path)
    for ticket in full["tickets"]["tickets"]:
        path = "tickets/" + ticket["key"]
        details[path] = fetch(path)
    for pr in full["pull-requests"]["pull_requests"]:
        url = pr["pr_url"]
        details["pull-requests/detail/" + url] = fetch("pull-requests/detail", url=url)
    output["details"] = details
print(json.dumps(output, separators=(",", ":")))
