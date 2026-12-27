"""Viewer identity for /api/* -- who is looking, and are they a cost admin.

oauth2-proxy authenticates every browser request and injects the user's email
as a request header. The header pair read here (X-Forwarded-Email first,
X-Auth-Request-Email second) deliberately mirrors `require_export_identity`
in app/auth.py, which has accepted the same pair since exports shipped.

This module is an HTTP adapter (like app/api/*): raising HTTPException here
is fine; services still never do.
"""

import hmac
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException
from starlette.datastructures import Headers

from app.config import get_settings


@dataclass(frozen=True)
class Viewer:
    email: str | None
    is_admin: bool
    is_security: bool = False


def admin_email_set() -> frozenset[str]:
    return frozenset(
        e.strip().lower() for e in get_settings().admin_emails.split(",") if e.strip()
    )


def security_email_set() -> frozenset[str]:
    return frozenset(
        e.strip().lower() for e in get_settings().security_emails.split(",") if e.strip()
    )


def _resolve_email(x_forwarded_email: str | None, x_auth_request_email: str | None) -> str | None:
    for candidate in (x_forwarded_email, x_auth_request_email):
        if candidate is not None and candidate.strip():
            return candidate.strip().lower()
    dev = get_settings().dev_viewer_email
    if dev.strip():
        return dev.strip().lower()
    return None


def get_viewer(
    x_forwarded_email: str | None = Header(default=None),
    x_auth_request_email: str | None = Header(default=None),
) -> Viewer:
    email = _resolve_email(x_forwarded_email, x_auth_request_email)
    return Viewer(
        email=email,
        is_admin=email is not None and email in admin_email_set(),
        is_security=email is not None and email in security_email_set(),
    )


def require_admin(viewer: Viewer = Depends(get_viewer)) -> Viewer:
    if not viewer.is_admin:
        raise HTTPException(status_code=403, detail="admin only")
    return viewer


def require_security(viewer: Viewer = Depends(get_viewer)) -> Viewer:
    if not viewer.is_security:
        raise HTTPException(status_code=403, detail="security team only")
    return viewer


def request_is_admin(headers: Headers) -> bool:
    """Admin check for the redaction middleware, from raw request headers.

    A valid bearer counts as admin ("bearer = admin" per the spec): the token
    is handed out selectively and MCP/CLI consumers must keep full data. The
    compare mirrors app/auth.py: emptiness checked BEFORE compare_digest
    (b"" == b"" is True), bytes not str, scheme case-insensitive.
    """
    authorization = headers.get("authorization")
    if authorization:
        scheme, _, presented = authorization.partition(" ")
        expected = get_settings().mcp_bearer_token
        if (
            scheme.lower() == "bearer"
            and expected.strip()
            and hmac.compare_digest(presented.encode(), expected.encode())
        ):
            return True
    email = _resolve_email(
        headers.get("x-forwarded-email"), headers.get("x-auth-request-email")
    )
    return email is not None and email in admin_email_set()
