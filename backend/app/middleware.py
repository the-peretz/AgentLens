"""Response-side cost redaction for non-admin /api/* requests.

Pure ASGI on purpose: BaseHTTPMiddleware wraps EVERY response in its own
streaming machinery, which is exactly what the /mcp SSE path and the
/api/export streaming path must never pass through. Here, untargeted scopes
are forwarded verbatim with zero buffering.
"""

import json
import logging
import re

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth import ingest_token_error
from app.viewer import request_is_admin

SMALL_BODY_PATHS = frozenset(
    {"/register", "/token", "/revoke", "/api/ingest/budget", "/api/collector/snapshot"}
)
BODY_TOO_LARGE_DETAIL = "request body too large"
logger = logging.getLogger(__name__)


class BodySizeLimitMiddleware:
    """Reject oversized request bodies before app parsing or buffering."""

    def __init__(
        self,
        app: ASGIApp,
        max_body_bytes: int = 5_242_880,
        small_body_limit_bytes: int = 65_536,
    ) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.small_body_limit_bytes = small_body_limit_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = (
            self.small_body_limit_bytes
            if scope["path"] in SMALL_BODY_PATHS
            else self.max_body_bytes
        )
        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                declared_length = -1
            if declared_length < 0 or declared_length > limit:
                response = JSONResponse(
                    {"detail": BODY_TOO_LARGE_DETAIL}, status_code=413
                )
                await response(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return

        received_bytes = 0
        response_started = False
        over_limit = False

        async def guarded_receive() -> Message:
            nonlocal received_bytes, over_limit
            if over_limit:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > limit:
                    over_limit = True
                    if response_started:
                        logger.error(
                            "request body exceeded limit after response started"
                        )
                    return {"type": "http.disconnect"}
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if over_limit:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, guarded_receive, tracked_send)
        except Exception:
            if not over_limit:
                raise
            if response_started:
                logger.exception("app failed after oversized request response started")
        if over_limit and not response_started:
            response = JSONResponse({"detail": BODY_TOO_LARGE_DETAIL}, status_code=413)
            await response(scope, receive, send)

REDACT_KEY_PATTERN = re.compile(r"cost|spend|usd|spender", re.IGNORECASE)


class IngestTokenMiddleware:
    """Reject unauthenticated ingest requests before framework body parsing."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/ingest/"):
            await self.app(scope, receive, send)
            return
        authorization = Headers(scope=scope).get("authorization")
        error = ingest_token_error(
            authorization, otlp=scope["path"].startswith("/api/ingest/otlp/")
        )
        if error is None:
            await self.app(scope, receive, send)
            return
        status, detail = error
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        from starlette.responses import JSONResponse

        response = JSONResponse({"detail": detail}, status_code=status, headers=headers)
        await response(scope, receive, send)


def redact_cost_keys(value: object) -> object:
    if isinstance(value, dict):
        return {
            k: (None if REDACT_KEY_PATTERN.search(k) else redact_cost_keys(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_cost_keys(v) for v in value]
    return value


class CostRedactionMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if (
            not path.startswith("/api/")
            or path.startswith("/api/export/")
            or path.startswith("/api/ingest/")
        ):
            await self.app(scope, receive, send)
            return
        if request_is_admin(Headers(scope=scope)):
            await self.app(scope, receive, send)
            return

        passthrough = False
        start_message: Message | None = None
        chunks: list[bytes] = []

        async def buffered_send(message: Message) -> None:
            nonlocal passthrough, start_message
            if passthrough:
                await send(message)
                return
            if message["type"] == "http.response.start":
                ctype = Headers(raw=message["headers"]).get("content-type", "")
                if ctype.startswith("application/json"):
                    start_message = message
                else:
                    passthrough = True
                    await send(message)
                return
            if message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                assert start_message is not None
                body = b"".join(chunks)
                try:
                    redacted = json.dumps(
                        redact_cost_keys(json.loads(body)), separators=(",", ":")
                    ).encode()
                except ValueError:
                    redacted = body
                headers = MutableHeaders(raw=start_message["headers"])
                headers["content-length"] = str(len(redacted))
                await send(start_message)
                await send({"type": "http.response.body", "body": redacted})
                return
            await send(message)

        await self.app(scope, receive, buffered_send)
