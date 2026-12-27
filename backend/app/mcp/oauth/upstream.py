"""HTTP client for the configured identity provider OpenID Connect provider."""

import hmac
import logging
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

from app.config import get_settings

logger = logging.getLogger(__name__)


class UpstreamRejected(Exception):
    """The upstream provider rejected an OAuth grant."""


class UpstreamUnavailable(Exception):
    """The upstream provider could not be reached reliably."""


@dataclass(frozen=True)
class UpstreamTokens:
    id_token: str | None
    refresh_token: str | None


class OIDCUpstream:
    def __init__(
        self,
        *,
        issuer: str,
        client_id: str,
        client_secret: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._issuer = issuer
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = http
        self._owns_http = http is None
        self._discovery: dict | None = None
        self._discovery_at = 0.0
        self._jwks: jwt.PyJWKSet | None = None
        self._jwks_at = 0.0
        self._last_unknown_kid_refresh = 0.0

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=5.0)
        return self._http

    async def aclose(self) -> None:
        if self._owns_http and self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _get_json(self, url: str) -> dict:
        try:
            response = await self._client().get(url)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("invalid upstream document")
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            if isinstance(exc, httpx.TimeoutException):
                reason = "upstream_timeout"
            elif isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500:
                reason = "upstream_5xx"
            else:
                reason = "discovery_incomplete"
            logger.info("MCP OAuth upstream failure: %s", reason)
            raise UpstreamUnavailable(reason) from exc

    async def _get_discovery(self) -> dict:
        if self._discovery is None or time.monotonic() - self._discovery_at >= 3600:
            discovery = await self._get_json(self._issuer.rstrip("/") + "/.well-known/openid-configuration")
            if discovery.get("issuer") != self._issuer:
                logger.info("MCP OAuth upstream failure: issuer_mismatch")
                raise UpstreamUnavailable("issuer_mismatch")
            self._discovery = discovery
            self._discovery_at = time.monotonic()
        return self._discovery

    async def authorization_url(
        self, *, state: str, code_challenge: str, nonce: str, redirect_uri: str
    ) -> str:
        endpoint = (await self._get_discovery()).get("authorization_endpoint")
        if not isinstance(endpoint, str):
            logger.info("MCP OAuth upstream failure: discovery_incomplete")
            raise UpstreamUnavailable("invalid_discovery")
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self._client_id,
                "redirect_uri": redirect_uri,
                "scope": "openid email offline_access",
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "nonce": nonce,
            }
        )
        return f"{endpoint}{'&' if '?' in endpoint else '?'}{query}"

    async def _post_tokens(self, data: dict[str, str]) -> UpstreamTokens:
        try:
            endpoint = (await self._get_discovery()).get("token_endpoint")
            if not isinstance(endpoint, str):
                logger.info("MCP OAuth upstream failure: discovery_incomplete")
                raise UpstreamUnavailable("invalid_discovery")
            response = await self._client().post(
                endpoint,
                data={**data, "client_id": self._client_id, "client_secret": self._client_secret},
            )
        except httpx.HTTPError as exc:
            reason = (
                "upstream_timeout"
                if isinstance(exc, httpx.TimeoutException)
                else "upstream_transport_error"
            )
            logger.info("MCP OAuth upstream failure: %s", reason)
            raise UpstreamUnavailable(reason) from exc
        if response.status_code >= 400:
            error: object = None
            if response.status_code in (400, 401):
                try:
                    error = response.json().get("error")
                except (ValueError, AttributeError):
                    pass
                if error == "invalid_grant":
                    logger.info("MCP OAuth upstream failure: upstream_invalid_grant")
                    raise UpstreamRejected("invalid_grant")
                if error == "invalid_client":
                    logger.info("MCP OAuth upstream failure: upstream_invalid_client")
                    raise UpstreamUnavailable("invalid_client")
            reason = "upstream_5xx" if response.status_code >= 500 else "upstream_http_error"
            logger.info("MCP OAuth upstream failure: %s", reason)
            raise UpstreamUnavailable("http_error")
        try:
            body = response.json()
            id_token = body.get("id_token")
            refresh_token = body.get("refresh_token")
            if (id_token is not None and not isinstance(id_token, str)) or (
                refresh_token is not None and not isinstance(refresh_token, str)
            ):
                raise ValueError("invalid token fields")
            return UpstreamTokens(id_token, refresh_token)
        except (ValueError, AttributeError) as exc:
            logger.info("MCP OAuth upstream failure: upstream_invalid_token_response")
            raise UpstreamUnavailable("invalid_token_response") from exc

    async def exchange_code(
        self, *, code: str, code_verifier: str, redirect_uri: str
    ) -> UpstreamTokens:
        return await self._post_tokens(
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
            }
        )

    async def refresh(self, refresh_token: str) -> UpstreamTokens:
        return await self._post_tokens(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}
        )

    async def _get_jwks(self, *, force: bool = False) -> jwt.PyJWKSet:
        if force or self._jwks is None or time.monotonic() - self._jwks_at >= 3600:
            discovery = await self._get_discovery()
            uri = discovery.get("jwks_uri")
            if not isinstance(uri, str):
                logger.info("MCP OAuth upstream failure: discovery_incomplete")
                raise UpstreamUnavailable("invalid_discovery")
            try:
                self._jwks = jwt.PyJWKSet.from_dict(await self._get_json(uri))
            except (jwt.PyJWKSetError, KeyError, ValueError) as exc:
                logger.info("MCP OAuth upstream failure: jwks_invalid")
                raise UpstreamUnavailable("jwks_invalid") from exc
            self._jwks_at = time.monotonic()
        return self._jwks

    async def verify_id_token(self, id_token: str, *, nonce: str | None) -> str:
        header = jwt.get_unverified_header(id_token)
        kid = header.get("kid")
        keys = await self._get_jwks()
        key = next((item for item in keys.keys if item.key_id == kid), None)
        if key is None:
            now = time.monotonic()
            if now - self._last_unknown_kid_refresh >= 60:
                self._last_unknown_kid_refresh = now
                keys = await self._get_jwks(force=True)
                key = next((item for item in keys.keys if item.key_id == kid), None)
        if key is None:
            raise UpstreamUnavailable("jwks_invalid")
        payload = jwt.decode(
            id_token,
            key.key,
            algorithms=["RS256"],
            issuer=self._issuer,
            audience=self._client_id,
            leeway=30,
            options={"require": ["exp", "iat", "iss", "aud"]},
        )
        if nonce is not None and not hmac.compare_digest(
            str(payload.get("nonce", "")).encode(), nonce.encode()
        ):
            raise ValueError("nonce mismatch")
        email = payload.get("email")
        if not isinstance(email, str) or not email.strip():
            raise ValueError("missing email")
        email = email.strip().lower()
        if payload.get("email_verified") is not True:
            raise ValueError("OIDC requires a verified email")
        if email.rpartition("@")[2] != get_settings().oidc_email_domain.strip().lower():
            raise ValueError("Email domain not allowed")
        return email
