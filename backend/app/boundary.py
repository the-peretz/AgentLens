"""Only the local OAuth2 Proxy can identify users in team mode."""

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse


class IdentityBoundary:
    def __init__(self, app, settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = Headers(scope=scope)
        path = scope["path"]
        identity = None
        if self.settings.agentlens_demo:
            if scope["method"] not in {"GET", "HEAD"}:
                return await JSONResponse({"detail": "Read-only demo"}, 403)(scope, receive, send)
            identity = "demo@example.org"
        elif (path.startswith("/api/") and path != "/api/health"
              and not path.startswith("/api/ingest/")
              and not (scope["method"] == "POST" and path == "/api/collector/snapshot")):
            # Uvicorn runs on loopback with proxy header processing disabled.
            peer = scope.get("client")
            emails = headers.getlist("x-forwarded-email")
            if peer and peer[0] == "127.0.0.1" and len(emails) == 1:
                email = emails[0].strip().lower()
                domain = self.settings.oidc_email_domain.strip().lower()
                if domain and email.count("@") == 1 and email.endswith("@" + domain):
                    identity = email
            # Export routes additionally authenticate the MCP static token.
            bearer_export = path.startswith("/api/export/") and headers.get(
                "authorization", ""
            ).lower().startswith("bearer ")
            if not identity and not bearer_export:
                return await JSONResponse({"detail": "Sign-in required"}, 401)(scope, receive, send)
            origins = {self.settings.public_base_url}
            if self.settings.extension_id:
                origins.add("chrome-extension://" + self.settings.extension_id)
            if scope["method"] not in {"GET", "HEAD"} and headers.get("origin") not in origins:
                return await JSONResponse({"detail": "Invalid origin"}, 403)(scope, receive, send)

        clean = [(k, v) for k, v in scope["headers"]
                 if k.lower() not in {b"x-forwarded-email", b"x-auth-request-email"}]
        if identity:
            clean.append((b"x-forwarded-email", identity.encode("latin-1")))

        async def protect_response(message):
            if message["type"] == "http.response.start":
                outgoing = MutableHeaders(scope=message)
                outgoing["X-Content-Type-Options"] = "nosniff"
                outgoing["X-Frame-Options"] = "DENY"
                outgoing["Referrer-Policy"] = "no-referrer"
                outgoing["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
                if not path.startswith("/assets/"):
                    outgoing["Cache-Control"] = "no-store"
            await send(message)

        await self.app(dict(scope, headers=clean), receive, protect_response)
