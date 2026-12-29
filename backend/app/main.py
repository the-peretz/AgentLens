import contextlib
import json
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api import (
    admin,
    analytics,
    collector,
    cowork,
    export,
    extra_usage,
    findings,
    groups,
    ingest,
    me,
    model_usage,
    otlp,
    overview,
    pull_requests,
    seats,
    security,
    sessions,
    subagents,
    tickets,
    usage,
    users,
)
from app.audit import AuditMiddleware
from app.boundary import IdentityBoundary
from app.config import get_settings
from app.mcp.oauth.settings import validate_mcp_oauth_settings
from app.mcp.oauth.upstream import UpstreamUnavailable
from app.mcp.server import build_mcp_server
from app.middleware import (
    BodySizeLimitMiddleware,
    CostRedactionMiddleware,
    IngestTokenMiddleware,
)
from app.scim.auth import ScimAuthError, require_configured_scim_token
from app.scim.router import router as scim_router
from app.scim.schemas import ScimError

DEFAULT_STATIC = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _derive_allowed_hosts(public_base_url: str) -> list[str]:
    """Derive the DNS-rebinding Host-header allowlist from `public_base_url`.

    `urlsplit(...).netloc` KEEPS the port (e.g. "dash.example.com:8443"). A
    reverse proxy that strips the port before forwarding sends a bare-hostname
    Host header, which would then match nothing -- the netloc-only entry
    isn't it, and appending ":*" to a netloc that already has a port produces
    an unmatchable "dash.example.com:8443:*". So this includes BOTH the
    netloc (exact, whatever it is) and the bare `.hostname` (which the SDK's
    own ":*"-suffix wildcarding then covers for any port). Order-preserving
    dedup (dict.fromkeys) because for a bare host with no port, netloc and
    hostname are the same string.
    """
    split = urlsplit(public_base_url)
    candidates = [split.netloc, split.hostname, "localhost", "127.0.0.1"]
    return list(dict.fromkeys(h for h in candidates if h))


class SPAStaticFiles(StaticFiles):
    """Serve the SPA entry point for client-side routes missing from the build."""

    async def get_response(self, path: str, scope: Scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            path_ = scope["path"]
            is_non_spa = any(
                path_ == prefix or path_.startswith(prefix + "/")
                for prefix in ("/api", "/mcp", "/scim")
            )
            if exc.status_code != 404 or is_non_spa:
                raise
            return await super().get_response("index.html", scope)


def create_app(
    static_dir: Path | None = None,
    bearer_token: str | None = None,
    mcp_enabled: bool | None = None,
) -> FastAPI:
    settings = get_settings()
    validate_mcp_oauth_settings(settings)
    token = bearer_token if bearer_token is not None else settings.mcp_bearer_token
    enabled = mcp_enabled if mcp_enabled is not None else settings.mcp_enabled

    if settings.scim_enabled:
        require_configured_scim_token(settings)

    mcp = None
    mcp_asgi_app = None
    mcp_upstream = None
    if enabled:
        mcp, mcp_upstream = build_mcp_server(
            settings.model_copy(update={"mcp_bearer_token": token})
        )
        allowed_hosts = _derive_allowed_hosts(settings.public_base_url)
        mcp_asgi_app = mcp.streamable_http_app(
            stateless_http=True,
            transport_security=TransportSecuritySettings(
                allowed_hosts=[*allowed_hosts, *(f"{h}:*" for h in allowed_hosts)],
                allowed_origins=[f"http://{h}" for h in allowed_hosts]
                + [f"https://{h}" for h in allowed_hosts],
            ),
        )

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        from sqlalchemy import text

        from app.db import get_engine

        with get_engine().connect() as conn:
            demo_database = conn.scalar(
                text("SELECT to_regclass('agentlens_demo_marker') IS NOT NULL")
            )
            if demo_database != settings.agentlens_demo:
                raise RuntimeError("Use separate databases for team and demo mode")
        from app.retention import retention
        from app.services.automation import scheduler

        async with retention(settings), scheduler(settings):
            if mcp is None:
                yield
                return
            async with mcp.session_manager.run():
                try:
                    yield
                finally:
                    if mcp_upstream is not None:
                        await mcp_upstream.aclose()

    app = FastAPI(title="AgentLens", lifespan=lifespan)
    app.state.mcp_upstream = mcp_upstream
    app.add_middleware(CostRedactionMiddleware)
    app.add_middleware(IngestTokenMiddleware)
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_body_bytes=settings.max_body_bytes,
        small_body_limit_bytes=settings.small_body_limit_bytes,
    )

    if not settings.agentlens_demo:
        app.add_middleware(AuditMiddleware, scim_enabled=settings.scim_enabled)
    app.add_middleware(IdentityBoundary, settings=settings)
    if settings.agentlens_demo:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(ScimAuthError)
    async def scim_auth_error_handler(request: Request, exc: ScimAuthError) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:Error"],
                "status": "401",
                "detail": str(exc),
            },
        )

    @app.exception_handler(ScimError)
    async def scim_error_handler(request: Request, exc: ScimError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.body)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(admin.router)
    app.include_router(overview.router)
    app.include_router(usage.router)
    app.include_router(users.router)
    app.include_router(sessions.router)
    app.include_router(analytics.router)
    app.include_router(seats.router)
    app.include_router(seats.admin_router)
    app.include_router(extra_usage.router)
    app.include_router(export.router)
    app.include_router(cowork.router)
    app.include_router(findings.router)
    app.include_router(me.router)
    app.include_router(groups.router)
    app.include_router(model_usage.router)
    app.include_router(pull_requests.router)
    app.include_router(tickets.router)
    app.include_router(security.router)
    app.include_router(subagents.router)
    app.include_router(collector.router)
    app.include_router(ingest.router)
    app.include_router(otlp.router)

    if settings.scim_enabled:
        app.include_router(scim_router)

    @app.get("/api", include_in_schema=False)
    @app.get("/api/{path:path}", include_in_schema=False)
    def unknown_api_route(path: str = "") -> None:
        raise HTTPException(status_code=404)

    if mcp_asgi_app is not None:
        for sub_route in mcp_asgi_app.routes:
            sub_path = getattr(sub_route, "path", None)
            if sub_path is None:  # pragma: no cover - defensive; SDK routes are Route/Mount
                continue
            if sub_path == "/.well-known/oauth-authorization-server" and isinstance(
                sub_route, Route
            ):
                route_app = sub_route.app

                async def oauth_metadata_auth_methods(
                    scope: Scope, receive: Receive, send: Send, inner: ASGIApp = route_app
                ) -> None:
                    messages = []

                    async def capture_send(message):
                        messages.append(message)

                    await inner(scope, receive, capture_send)
                    response_start = next(
                        message for message in messages if message["type"] == "http.response.start"
                    )
                    content_type = next(
                        (
                            value.lower()
                            for name, value in response_start["headers"]
                            if name.lower() == b"content-type"
                        ),
                        b"",
                    )
                    if response_start["status"] != 200 or b"application/json" not in content_type:
                        for message in messages:
                            await send(message)
                        return
                    body = b"".join(
                        message.get("body", b"")
                        for message in messages
                        if message["type"] == "http.response.body"
                    )
                    metadata = json.loads(body)
                    metadata["token_endpoint_auth_methods_supported"] = ["none"]
                    if "revocation_endpoint" in metadata:
                        metadata["revocation_endpoint_auth_methods_supported"] = ["none"]
                    rewritten = json.dumps(metadata).encode()
                    for message in messages:
                        if message["type"] == "http.response.start":
                            headers = [
                                (name, value)
                                for name, value in message["headers"]
                                if name.lower() != b"content-length"
                            ]
                            headers.append((b"content-length", str(len(rewritten)).encode()))
                            message = {**message, "headers": headers}
                            await send(message)
                        elif message["type"] == "http.response.body":
                            message = {**message, "body": rewritten, "more_body": False}
                            await send(message)

                sub_route.app = oauth_metadata_auth_methods
            if sub_path in {"/register", "/token", "/authorize", "/revoke"} and isinstance(
                sub_route, Route
            ):
                route_app = sub_route.app

                async def oauth_error_boundary(
                    scope: Scope,
                    receive: Receive,
                    send: Send,
                    inner: ASGIApp = route_app,
                    path: str = sub_path,
                ) -> None:
                    response_started = False

                    async def tracked_send(message):
                        nonlocal response_started
                        if message["type"] == "http.response.start":
                            response_started = True
                        await send(message)

                    try:
                        if scope.get("method") == "POST" and path == "/revoke":
                            chunks = []
                            while True:
                                message = await receive()
                                chunks.append(message.get("body", b""))
                                if not message.get("more_body", False):
                                    break
                            body = b"".join(chunks)
                            fields = parse_qsl(body.decode(), keep_blank_values=True)
                            if not any(key == "client_secret" for key, _ in fields):
                                fields.append(("client_secret", ""))
                                body = urlencode(fields).encode()
                            delivered = False

                            async def replay_receive():
                                nonlocal delivered
                                if delivered:
                                    return {"type": "http.request", "body": b"", "more_body": False}
                                delivered = True
                                return {"type": "http.request", "body": body, "more_body": False}

                            scope = dict(scope)
                            scope["headers"] = [
                                (
                                    name,
                                    str(len(body)).encode()
                                    if name.lower() == b"content-length"
                                    else value,
                                )
                                for name, value in scope.get("headers", [])
                            ]
                            receive = replay_receive
                        await inner(scope, receive, tracked_send)
                    except UpstreamUnavailable:
                        if response_started:
                            raise
                        await JSONResponse({"error": "temporarily_unavailable"}, status_code=503)(
                            scope, receive, send
                        )

                sub_route.app = oauth_error_boundary
            app.router.routes.append(Route(sub_path, endpoint=mcp_asgi_app, name="mcp"))

    static = static_dir if static_dir is not None else DEFAULT_STATIC
    if static.is_dir():
        app.mount("/", SPAStaticFiles(directory=static, html=True), name="spa")
    return app


app = create_app()
