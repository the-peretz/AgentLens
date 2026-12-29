"""Record only named operations after the identity boundary has sanitized headers."""

import datetime as dt
import logging
import re

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.db import get_engine
from app.models import SecurityEvent

log = logging.getLogger(__name__)

ACTIONS = {
    ("PUT", "/api/admin/automation"): "automation.update",
    ("POST", "/api/collector/pair"): "collector.pair",
    ("DELETE", "/api/collector"): "collector.revoke",
    ("POST", "/api/seats/upload"): "seats.upload",
    ("POST", "/api/extra-usage/upload"): "extra-usage.upload",
    ("POST", "/api/extra-usage/budget"): "extra-usage.budget",
    ("POST", "/api/ingest/seats"): "ingest.seats",
    ("POST", "/api/ingest/extra-usage"): "ingest.extra-usage",
    ("POST", "/api/ingest/budget"): "ingest.budget",
}
for resource in (
    "users",
    "sessions",
    "usage",
    "skills",
    "repos",
    "impact",
    "mcp",
    "seats",
    "pull-requests",
    "subagents",
):
    ACTIONS["GET", f"/api/export/{resource}"] = f"export.{resource}"

SCIM_ACTIONS = {
    (method, resource): f"scim.{resource.lower()}.{method.lower()}"
    for resource in ("Users", "Groups")
    for method in ("POST", "PUT", "PATCH", "DELETE")
}


def record(actor: str, action: str, status: int, occurred_at: dt.datetime) -> None:
    with Session(get_engine()) as db, db.begin():
        db.add(SecurityEvent(actor=actor, action=action, status=status, occurred_at=occurred_at))


class AuditMiddleware:
    def __init__(self, app: ASGIApp, scim_enabled: bool):
        self.app = app
        self.scim_enabled = scim_enabled

    def action_for(self, method: str, path: str) -> str | None:
        if self.scim_enabled and path.startswith("/scim/"):
            match = re.fullmatch(r"/scim/v2/(Users|Groups)(/[^/]+)?", path)
            if not match:
                return None
            resource, item = match.groups()
            # POST targets a collection, while updates and deletes require an ID.
            if (method == "POST" and item) or (method != "POST" and not item):
                return None
            return SCIM_ACTIONS.get((method, resource))
        return ACTIONS.get((method, path))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        action = self.action_for(scope["method"], scope["path"])
        if not action:
            return await self.app(scope, receive, send)

        headers = Headers(scope=scope)
        actor = headers.get("x-forwarded-email")
        if action.startswith("scim."):
            actor = "scim"
        elif action.startswith("ingest."):
            actor = "ingest"
        elif action.startswith("export.") and headers.get("authorization", "").lower().startswith(
            "bearer "
        ):
            actor = "bearer"

        status = 500
        occurred_at = dt.datetime.now(dt.UTC)

        async def capture(message: Message) -> None:
            nonlocal status, occurred_at
            if message["type"] == "http.response.start":
                status = message["status"]
                occurred_at = dt.datetime.now(dt.UTC)
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            if actor:
                try:
                    await run_in_threadpool(record, actor, action, status, occurred_at)
                except Exception:
                    log.error("Security event write failed")
