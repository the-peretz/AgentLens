"""Bearer auth for the SCIM 2.0 ingestion endpoints.

A DISTINCT token from mcp_bearer_token: the SCIM token is handed to identity provider
and can WRITE identity data; the MCP token is handed to humans and only reads.
Neither should ever be usable as the other.
"""

import hmac

from fastapi import Header

from app.config import Settings, get_settings


class ScimAuthError(Exception):
    """SCIM authentication error; handled by a custom exception handler."""

    pass


def verify_scim_token(presented: str, expected: str) -> bool:
    if not expected or not expected.strip():
        return False
    return hmac.compare_digest(presented.encode(), expected.encode())


def require_scim_token(authorization: str | None = Header(default=None)) -> None:
    scheme, _, presented = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not verify_scim_token(
        presented, get_settings().scim_bearer_token
    ):
        raise ScimAuthError("invalid or missing bearer token")


def require_configured_scim_token(settings: Settings) -> None:
    if not settings.scim_bearer_token or not settings.scim_bearer_token.strip():
        raise ValueError(
            "scim_bearer_token is unset or empty; refusing to serve /scim "
            "without authentication (set SCIM_ENABLED=false to disable the "
            "SCIM mount entirely)"
        )
