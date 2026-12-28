"""Static MCP bearer verification and bearer identity for exports."""

import hmac
import logging
from collections.abc import Sequence
from dataclasses import dataclass

from fastapi import Header, HTTPException
from mcp.server.auth.provider import AccessToken, TokenVerifier

from app.config import get_settings

STATIC_CLIENT_ID = "dashboard-bearer"
logger = logging.getLogger(__name__)


class StaticTokenVerifier(TokenVerifier):
    """Verifies a single static bearer token from settings/Secrets Manager.

    Fails CLOSED: an empty token raises at construction, so an unset env var
    can never be read as "authentication is off".
    """

    def __init__(self, token: str, scopes: Sequence[str] = ()) -> None:
        if not token or not token.strip():
            raise ValueError(
                "mcp_bearer_token is unset or empty; refusing to serve /mcp "
                "without authentication (set MCP_ENABLED=false to disable the "
                "MCP mount entirely)"
            )
        self._token = token
        self._scopes = list(scopes)

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(token.encode(), self._token.encode()):
            return None
        return AccessToken(
            token=token,
            client_id=STATIC_CLIENT_ID,
            scopes=list(self._scopes),
            subject=STATIC_CLIENT_ID,
        )


@dataclass(frozen=True)
class Principal:
    """The caller identity for /api/export/* -- either door, never both."""

    subject: str
    via: str  # "bearer" | "proxy"


_MISSING_CREDENTIAL_DETAIL = "missing bearer token or proxy identity header"
_INVALID_BEARER_DETAIL = "invalid bearer token"
_WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}


def require_export_identity(
    authorization: str | None = Header(default=None),
    x_forwarded_email: str | None = Header(default=None),
    x_auth_request_email: str | None = Header(default=None),
) -> Principal:
    """Accept EITHER a valid bearer token OR a proxy-identity header."""
    if authorization is not None:
        scheme, _, presented = authorization.partition(" ")
        if scheme.lower() == "bearer":
            expected = get_settings().mcp_bearer_token
            if not expected.strip() or not hmac.compare_digest(
                presented.encode(), expected.encode()
            ):
                raise HTTPException(
                    status_code=401,
                    detail=_INVALID_BEARER_DETAIL,
                    headers=_WWW_AUTHENTICATE,
                )
            return Principal(subject="dashboard-bearer", via="bearer")

    for candidate in (x_forwarded_email, x_auth_request_email):
        if candidate is not None and candidate.strip():
            return Principal(subject=candidate.strip(), via="proxy")

    raise HTTPException(
        status_code=401,
        detail=_MISSING_CREDENTIAL_DETAIL,
        headers=_WWW_AUTHENTICATE,
    )


def ingest_token_error(authorization: str | None, *, otlp: bool = False) -> tuple[int, str] | None:
    """Return the auth failure for an ingest request, or None when authorized."""
    settings = get_settings()
    expected = (settings.otlp_bearer_token if otlp else settings.ingest_bearer_token).strip()
    if not expected or expected == "REPLACE_ME":
        return 503, "ingest disabled"

    scheme, _, presented = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not presented or not hmac.compare_digest(
        presented.encode(), expected.encode()
    ):
        return 401, "invalid ingest token"
    return None


def require_ingest_token(authorization: str | None = Header(default=None)) -> None:
    """Require the configured write-only ingest bearer token."""
    error = ingest_token_error(authorization)
    if error is None:
        return
    status, detail = error
    raise HTTPException(
        status_code=status,
        detail=detail,
        headers=_WWW_AUTHENTICATE if status == 401 else None,
    )
