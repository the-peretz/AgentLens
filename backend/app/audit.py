"""Record only named operations after the identity boundary has sanitized headers."""

import datetime as dt
import logging
import re

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth import ingest_token_error, require_export_identity
from app.config import get_settings
from app.db import get_engine
from app.models import SecurityEvent
from app.scim.auth import verify_scim_token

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


def record_unverified(source: str, action: str, status: int, occurred_at: dt.datetime) -> None:
    """Count refused requests that carried no valid credential: one row per
    action, status and hour, holding the time of the first one."""
    hour = occurred_at.replace(minute=0, second=0, microsecond=0)
    prefix = f"{source} (unverified x"
    with Session(get_engine()) as db, db.begin():
        # Serialises writers of one row across workers until the transaction ends.
        key = f"audit:{action}:{status}:{hour.isoformat()}"
        db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
        event = db.scalar(
            select(SecurityEvent)
            .where(
                SecurityEvent.occurred_at >= hour,
                SecurityEvent.occurred_at < hour + dt.timedelta(hours=1),
                SecurityEvent.action == action,
                SecurityEvent.status == status,
                SecurityEvent.actor.startswith(prefix, autoescape=True),
            )
            .limit(1)
        )
        if event is None:
            db.add(SecurityEvent(
                actor=f"{prefix}1)", action=action, status=status, occurred_at=occurred_at
            ))
        else:
            event.actor = f"{prefix}{int(event.actor[len(prefix):-1]) + 1})"


def has_credential(action: str, headers: Headers) -> bool:
    """Whether the caller signed in or presented the token this route expects."""
    # Only the identity boundary can set this header by the time it arrives here.
    if headers.get("x-forwarded-email"):
        return True
    authorization = headers.get("authorization")
    if action.startswith("ingest."):
        return ingest_token_error(authorization) is None
    if action.startswith("scim."):
        scheme, _, presented = (authorization or "").partition(" ")
        expected = get_settings().scim_bearer_token
        return scheme.lower() == "bearer" and verify_scim_token(presented, expected)
    try:
        require_export_identity(authorization, None, None)
    except HTTPException:
        return False
    return True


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
                    refused = status >= 400 and not has_credential(action, headers)
                    write = record_unverified if refused else record
                    await run_in_threadpool(write, actor, action, status, occurred_at)
                except Exception:
                    log.error("Security event write failed")
