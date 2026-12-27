"""Export only fictional records from a disposable AgentLens demo container."""

import datetime as dt
import json

from app.config import get_settings
from app.demo import SKILLS
from app.main import app
from fastapi.testclient import TestClient

if not get_settings().agentlens_demo:
    raise RuntimeError("Synthetic demo mode required")
today = dt.datetime.now(dt.timezone.utc).date()
output = {"date": str(today)}
with TestClient(app, base_url="http://localhost") as client:

    def fetch(path, **filters):
        response = client.get("/api/" + path, params=filters)
        response.raise_for_status()
        return response.json()

    output["groups"] = fetch("groups")
    output["overview/today"] = fetch("overview/today")
    for days in (7, 14, 30):
        window = {"from": today - dt.timedelta(days=days), "to": today}
        page = {k: fetch(k, **window) for k in ["overview", "skills", "mcp"]}
        for group in ("Product", "Platform"):
            page["overview/" + group] = fetch("overview", group=group, **window)
        for key in ("model", "user"):
            page["usage/" + key] = fetch("usage", group_by=key, **window)
        for name in SKILLS:
            for suffix in ("", "/flow"):
                path = "skills/" + name + suffix
                page[path] = fetch(path, **window)
        for name in ("design", "issues", "docs"):
            page["mcp/" + name] = fetch("mcp/" + name, **window)
        output[str(days)] = page
print(json.dumps(output, separators=(",", ":")))
