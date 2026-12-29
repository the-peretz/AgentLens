"""Dashboard OAuth authorization server backed by opaque, hashed credentials."""

import base64
import hashlib
import logging
import secrets
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlparse

import jwt
from cryptography.fernet import Fernet, InvalidToken
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.auth import StaticTokenVerifier
from app.config import get_settings
from app.mcp.oauth.upstream import OIDCUpstream, UpstreamRejected, UpstreamUnavailable
from app.models import OAuthAuthCode, OAuthClient, OAuthGrant, OAuthPendingLogin
from app.models import OAuthToken as StoredToken

logger = logging.getLogger(__name__)
MCP_SCOPE = "mcp"
CALLBACK_PATH = "/oauth/callback"
ACCESS_TTL = 3600
CODE_TTL = 60
PENDING_TTL = 600
GRANT_TTL = 2592000
UNUSED_CLIENT_TTL = 86400
IDLE_CLIENT_TTL = 2592000
CLIENT_CAP = 5000
REUSE_GRACE = 60


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class DashboardOAuthProvider:
    def __init__(
        self,
        *,
        public_base_url: str,
        upstream: OIDCUpstream,
        static: StaticTokenVerifier,
        fernet: Fernet,
        session_factory: Callable[[], AbstractContextManager[Session]],
        clock: Callable[[], float] = time.time,
    ):
        self.public_base_url = public_base_url.rstrip("/")
        self._upstream = upstream
        self._static = static
        self._fernet = fernet
        self._session_factory = session_factory
        self._clock = clock

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), UTC).replace(tzinfo=None)

    def _prune(self, db: Session) -> None:
        now = self._now()
        db.execute(delete(OAuthPendingLogin).where(OAuthPendingLogin.expires_at <= now))
        db.execute(delete(OAuthAuthCode).where(OAuthAuthCode.expires_at <= now))
        db.execute(
            delete(StoredToken).where(
                (StoredToken.expires_at <= now)
                | StoredToken.grant_id.in_(
                    select(OAuthGrant.id).where(
                        (OAuthGrant.revoked_at.is_not(None))
                        | (OAuthGrant.created_at <= now - timedelta(seconds=GRANT_TTL))
                    )
                )
            )
        )
        db.execute(
            delete(OAuthClient).where(
                (
                    (OAuthClient.last_used_at.is_(None))
                    & (OAuthClient.created_at < now - timedelta(seconds=UNUSED_CLIENT_TTL))
                )
                | (OAuthClient.last_used_at < now - timedelta(seconds=IDLE_CLIENT_TTL))
            )
        )

    def _apply_reuse_policy(self, db: Session, row: StoredToken, grant: OAuthGrant) -> None:
        used_at = row.used_at
        if (
            used_at is not None
            and (self._now() - used_at).total_seconds() < REUSE_GRACE
            and grant.revoked_at is None
            and grant.created_at + timedelta(seconds=GRANT_TTL) > self._now()
        ):
            logger.info("MCP OAuth refresh failure: refresh_concurrent_reuse")
            return
        if grant.revoked_at is None:
            grant.revoked_at = self._now()
            db.commit()
        logger.info("MCP OAuth refresh failure: refresh_token_reuse")

    @staticmethod
    def _loopback(uri: str) -> bool:
        parsed = urlparse(uri)
        return (
            parsed.scheme == "http"
            and parsed.fragment == ""
            and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        )

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self._session_factory() as db:
            row = db.get(OAuthClient, client_id)
            return OAuthClientInformationFull.model_validate(row.client_info) if row else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        client_info.token_endpoint_auth_method = "none"
        client_info.client_secret = None
        client_info.client_secret_expires_at = None
        if not client_info.redirect_uris or any(
            not self._loopback(str(uri)) for uri in client_info.redirect_uris
        ):
            raise RegistrationError("invalid_redirect_uri")
        with self._session_factory() as db:
            self._prune(db)
            if (db.scalar(select(func.count()).select_from(OAuthClient)) or 0) >= CLIENT_CAP:
                raise UpstreamUnavailable("client_capacity")
            data = client_info.model_dump(mode="json", exclude_none=True)
            row = OAuthClient(
                client_id=client_info.client_id,
                client_info=data,
                created_at=self._now(),
                last_used_at=None,
            )
            db.add(row)
            db.commit()

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        expected_resource = f"{self.public_base_url}/mcp"
        if params.resource is not None and str(params.resource) != expected_resource:
            raise AuthorizeError("invalid_target")
        with self._session_factory() as db:
            self._prune(db)
            state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                .rstrip(b"=")
                .decode()
            )
            redirect = str(params.redirect_uri)
            db.add(
                OAuthPendingLogin(
                    state_hash=_hash(state),
                    client_id=client.client_id,
                    redirect_uri=redirect,
                    redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                    code_challenge=params.code_challenge,
                    client_state=params.state,
                    scopes=[MCP_SCOPE],
                    resource=expected_resource if params.resource is not None else None,
                    upstream_code_verifier=verifier,
                    nonce=nonce,
                    expires_at=self._now() + timedelta(seconds=PENDING_TTL),
                )
            )
            db.commit()
        try:
            return await self._upstream.authorization_url(
                state=state,
                code_challenge=challenge,
                nonce=nonce,
                redirect_uri=self.public_base_url + CALLBACK_PATH,
            )
        except UpstreamUnavailable as exc:
            logger.info("MCP OAuth authorization unavailable: upstream_unavailable")
            raise AuthorizeError("temporarily_unavailable") from exc

    async def complete_login(
        self, *, state: str | None, code: str | None, error: str | None
    ) -> str | None:
        if not state:
            return None
        with self._session_factory() as db:
            row = db.get(OAuthPendingLogin, _hash(state))
            if row is None or row.expires_at <= self._now():
                if row is not None:
                    db.delete(row)
                    db.commit()
                return None
            db.delete(row)
            db.commit()
            values = (
                row.client_id,
                row.redirect_uri,
                row.redirect_uri_provided_explicitly,
                row.code_challenge,
                row.client_state,
                row.scopes,
                row.resource,
                row.upstream_code_verifier,
                row.nonce,
            )
        (
            client_id,
            redirect_uri,
            explicit,
            challenge,
            client_state,
            scopes,
            resource,
            verifier,
            nonce,
        ) = values
        if error:
            return construct_redirect_uri(redirect_uri, error="access_denied", state=client_state)
        try:
            tokens = await self._upstream.exchange_code(
                code=code or "",
                code_verifier=verifier,
                redirect_uri=self.public_base_url + CALLBACK_PATH,
            )
        except UpstreamUnavailable:
            logger.info("MCP OAuth callback failure: upstream_unavailable")
            return construct_redirect_uri(redirect_uri, error="server_error", state=client_state)
        except UpstreamRejected:
            logger.info("MCP OAuth callback failure: upstream_rejected")
            return construct_redirect_uri(redirect_uri, error="access_denied", state=client_state)
        try:
            email = (
                await self._upstream.verify_id_token(tokens.id_token, nonce=nonce)
                if tokens.id_token
                else None
            )
        except UpstreamUnavailable:
            logger.info("MCP OAuth callback failure: upstream_unavailable")
            return construct_redirect_uri(redirect_uri, error="server_error", state=client_state)
        except (jwt.PyJWTError, ValueError):
            email = None
        if email is None:
            logger.info("MCP OAuth callback failure: invalid_id_token")
            return construct_redirect_uri(redirect_uri, error="access_denied", state=client_state)
        if not tokens.refresh_token:
            logger.info("MCP OAuth callback failure: missing_refresh_token")
            return construct_redirect_uri(redirect_uri, error="server_error", state=client_state)
        ours = secrets.token_urlsafe(32)
        with self._session_factory() as db:
            db.add(
                OAuthAuthCode(
                    code_hash=_hash(ours),
                    client_id=client_id,
                    email=email,
                    redirect_uri=redirect_uri,
                    redirect_uri_provided_explicitly=explicit,
                    code_challenge=challenge,
                    scopes=scopes,
                    resource=resource,
                    upstream_refresh_enc=self._fernet.encrypt(
                        tokens.refresh_token.encode()
                    ).decode(),
                    expires_at=self._now() + timedelta(seconds=CODE_TTL),
                )
            )
            db.commit()
        return construct_redirect_uri(redirect_uri, code=ours, state=client_state)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        with self._session_factory() as db:
            row = db.get(OAuthAuthCode, _hash(authorization_code))
            if row is None or row.client_id != client.client_id or row.expires_at <= self._now():
                return None
            return AuthorizationCode(
                code=authorization_code,
                client_id=row.client_id,
                scopes=row.scopes,
                expires_at=row.expires_at.replace(tzinfo=UTC).timestamp(),
                code_challenge=row.code_challenge,
                redirect_uri=cast(AnyUrl, row.redirect_uri),
                redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
                resource=row.resource,
                subject=row.email,
            )

    def _issue(self, db: Session, grant: OAuthGrant) -> OAuthToken:
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = self._now()
        db.add_all(
            [
                StoredToken(
                    token_hash=_hash(access),
                    kind="access",
                    grant_id=grant.id,
                    expires_at=now + timedelta(seconds=ACCESS_TTL),
                ),
                StoredToken(
                    token_hash=_hash(refresh),
                    kind="refresh",
                    grant_id=grant.id,
                    expires_at=now + timedelta(seconds=GRANT_TTL),
                ),
            ]
        )
        return OAuthToken(
            access_token=access,
            token_type="Bearer",
            expires_in=ACCESS_TTL,
            refresh_token=refresh,
            scope=MCP_SCOPE,
        )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        failure = False
        result: OAuthToken | None = None
        with self._session_factory() as db:
            self._prune(db)
            code_hash = _hash(authorization_code.code)
            row = db.get(OAuthAuthCode, code_hash)
            if (
                row is None
                or row.client_id != client.client_id
                or row.expires_at <= self._now()
                or not get_settings().allows_email(row.email)
            ):
                failure = True
            else:
                consumed = cast(
                    CursorResult[Any],
                    db.execute(
                        delete(OAuthAuthCode).where(
                            OAuthAuthCode.code_hash == code_hash,
                            OAuthAuthCode.client_id == client.client_id,
                            OAuthAuthCode.expires_at > self._now(),
                        )
                    ),
                )
                if consumed.rowcount != 1:
                    failure = True
                else:
                    grant = OAuthGrant(
                        id=secrets.token_hex(16),
                        client_id=row.client_id,
                        email=row.email,
                        upstream_refresh_enc=row.upstream_refresh_enc,
                        created_at=self._now(),
                        revoked_at=None,
                    )
                    db.add(grant)
                    client_row = db.get(OAuthClient, client.client_id)
                    if client_row:
                        client_row.last_used_at = self._now()
                    result = self._issue(db, grant)
                    db.commit()
        if failure:
            raise TokenError("invalid_grant")
        assert result is not None
        return result

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        with self._session_factory() as db:
            row = db.get(StoredToken, _hash(refresh_token))
            if row is None or row.kind != "refresh":
                return None
            grant = db.get(OAuthGrant, row.grant_id)
            if grant is None or grant.client_id != client.client_id:
                return None
            if row.used_at is not None:
                self._apply_reuse_policy(db, row, grant)
                return None
            if (
                grant.revoked_at is not None
                or grant.created_at + timedelta(seconds=GRANT_TTL) <= self._now()
                or row.expires_at <= self._now()
            ):
                return None
            return RefreshToken(
                token=refresh_token,
                client_id=client.client_id,
                scopes=[MCP_SCOPE],
                expires_at=int(row.expires_at.replace(tzinfo=UTC).timestamp()),
                subject=grant.email,
            )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        token_hash = _hash(refresh_token.token)
        failure: Exception | None = None
        upstream_refresh: str | None = None
        grant_id: str | None = None
        recent_reuse = False
        upstream_unavailable = False
        claimed_at = self._now()

        with self._session_factory() as db:
            self._prune(db)
            db.commit()
        with self._session_factory() as db:
            row = db.get(StoredToken, token_hash)
            grant = db.get(OAuthGrant, row.grant_id) if row else None
            valid = (
                row is not None
                and row.kind == "refresh"
                and grant is not None
                and grant.client_id == client.client_id
                and grant.revoked_at is None
                and get_settings().allows_email(grant.email)
                and grant.created_at > self._now() - timedelta(seconds=GRANT_TTL)
                and row.expires_at > self._now()
            )
            if not valid:
                failure = TokenError("invalid_grant")
            else:
                assert row is not None and grant is not None
                grant_id = grant.id
                claimed = cast(
                    CursorResult[Any],
                    db.execute(
                        update(StoredToken)
                        .where(
                            StoredToken.token_hash == token_hash,
                            StoredToken.kind == "refresh",
                            StoredToken.used_at.is_(None),
                        )
                        .values(used_at=claimed_at)
                    ),
                )
                if claimed.rowcount != 1:
                    db.refresh(row, attribute_names=["used_at"])
                    self._apply_reuse_policy(db, row, grant)
                    recent_reuse = grant.revoked_at is None
                    failure = TokenError("invalid_grant")
                else:
                    try:
                        upstream_refresh = self._fernet.decrypt(
                            grant.upstream_refresh_enc.encode()
                        ).decode()
                    except InvalidToken:
                        logger.info("MCP OAuth refresh failure: upstream_token_undecryptable")
                        grant.revoked_at = self._now()
                        failure = TokenError("invalid_grant")
                db.commit()

        if failure is not None:
            raise failure

        tokens = None
        email = None
        if failure is None:
            try:
                assert upstream_refresh is not None
                tokens = await self._upstream.refresh(upstream_refresh)
                if tokens.id_token:
                    email = await self._upstream.verify_id_token(tokens.id_token, nonce=None)
            except UpstreamRejected:
                failure = TokenError("invalid_grant")
            except UpstreamUnavailable as exc:
                upstream_unavailable = True
                failure = exc
            except (jwt.PyJWTError, ValueError):
                failure = TokenError("invalid_grant")

        result: OAuthToken | None = None
        with self._session_factory() as db:
            grant = db.get(OAuthGrant, grant_id) if grant_id else None
            if upstream_unavailable:
                if grant is not None and tokens is not None and tokens.refresh_token:
                    grant.upstream_refresh_enc = self._fernet.encrypt(
                        tokens.refresh_token.encode()
                    ).decode()
                db.execute(
                    update(StoredToken)
                    .where(StoredToken.token_hash == token_hash, StoredToken.used_at == claimed_at)
                    .values(used_at=None)
                )
            elif failure is not None and not recent_reuse:
                if grant is not None and grant.revoked_at is None:
                    grant.revoked_at = self._now()
            elif grant is None or grant.revoked_at is not None:
                failure = TokenError("invalid_grant")
            elif email is not None and email.lower() != grant.email.lower():
                grant.revoked_at = self._now()
                failure = TokenError("invalid_grant")
            else:
                assert tokens is not None
                if tokens.refresh_token:
                    grant.upstream_refresh_enc = self._fernet.encrypt(
                        tokens.refresh_token.encode()
                    ).decode()
                client_row = db.get(OAuthClient, client.client_id)
                if client_row:
                    client_row.last_used_at = self._now()
                result = self._issue(db, grant)
            db.commit()
        if failure is not None:
            raise failure
        assert result is not None
        return result

    async def load_access_token(self, token: str) -> AccessToken | None:
        static = await self._static.verify_token(token)
        if static is not None:
            return static.model_copy(update={"scopes": [MCP_SCOPE]})
        with self._session_factory() as db:
            row = db.get(StoredToken, _hash(token))
            if row is None or row.kind != "access" or row.expires_at <= self._now():
                return None
            grant = db.get(OAuthGrant, row.grant_id)
            if (
                grant is None
                or grant.revoked_at is not None
                or not get_settings().allows_email(grant.email)
                or grant.created_at <= self._now() - timedelta(seconds=GRANT_TTL)
            ):
                return None
            return AccessToken(
                token=token,
                client_id=grant.client_id,
                scopes=[MCP_SCOPE],
                expires_at=int(row.expires_at.replace(tzinfo=UTC).timestamp()),
                subject=grant.email,
                resource=f"{self.public_base_url}/mcp",
            )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        with self._session_factory() as db:
            row = db.get(StoredToken, _hash(token.token))
            if row:
                grant = db.get(OAuthGrant, row.grant_id)
                if grant and grant.revoked_at is None:
                    grant.revoked_at = self._now()
                    db.commit()

    async def exchange_identity_assertion(
        self, client: OAuthClientInformationFull, params: object
    ) -> OAuthToken:
        raise TokenError("unsupported_grant_type")
