import asyncio
import json
import runpy
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError
from starlette.responses import Response
from starlette.testclient import TestClient

from app.auth import StaticTokenVerifier
from app.boundary import IdentityBoundary
from app.config import Settings
from app.mcp.oauth import provider, upstream


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    main = runpy.run_path(str(root / "scripts/workspace.py"))["main"]
    monkeypatch.setitem(main.__globals__, "ROOT", tmp_path)
    for name in ("compose.team.yml", "compose.db.yml", ".env.example"):
        (tmp_path / name).write_bytes((root / name).read_bytes())
    return main


def create(launcher, monkeypatch, org="a-b", team="c", host="one", port=4181):
    answers = iter(
        [
            f"https://{host}.example.org",
            str(port),
            "admin@example.org",
            "member@example.org",
            "oidc",
            "example.org",
            "https://id.example.org",
            f"client-{port}",
            "y",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr("getpass.getpass", lambda _: f"private-$HOME-{port}")
    launcher(["init", org, team])


def test_isolated_projects(launcher, monkeypatch, capsys, tmp_path):
    for key in (
        "WORKSPACE_TEAM",
        "COMPOSE_PROJECT_NAME",
        "OIDC_CLIENT_SECRET",
        "SLACK_BOT_TOKEN",
        "AGENTLENS_PORT",
        "OTLP_BEARER_TOKEN",
    ):
        monkeypatch.setenv(key, "ambient")
    run = subprocess.run
    configs = []

    def inspect(args, **kwargs):
        assert args[-2:] == ["config", "--quiet"]
        assert "-p" in args and "--env-file" in args and "-f" in args
        result = run(
            [*args[:-1], "--format", "json"],
            env=kwargs["env"],
            capture_output=True,
            check=True,
            timeout=15,
        )
        assert b"ambient" not in result.stdout
        configs.append(json.loads(result.stdout))
        return run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", inspect)
    for i, (org, team) in enumerate([("a-b", "c"), ("a", "b-c"), ("a", "c")]):
        port = 4181 + i
        create(launcher, monkeypatch, org, team, f"app{i}", port)
        path = tmp_path / ".workspaces" / org / team / "team.env"
        assert path.stat().st_mode & 0o777 == 0o600
        launcher(["config", org, team])
        api = configs[-1]["services"]["api"]
        assert api["environment"]["WORKSPACE_ORG"] == org
        assert api["environment"]["WORKSPACE_TEAM"] == team
        assert api["environment"]["WORKSPACE_MEMBERS"] == "admin@example.org,member@example.org"
        assert (
            api["environment"]["OIDC_CLIENT_SECRET"].replace("$$", "$") == f"private-$HOME-{port}"
        )
        assert api["ports"][0]["host_ip"] == "127.0.0.1"
        assert int(api["ports"][0]["published"]) == port
    launcher(["list"])
    out, err = capsys.readouterr()
    assert "a-b/c" in out and "a/c" in out and "private-" not in out + err
    for volume in ("data", "credentials"):
        assert len({c["volumes"][volume]["name"] for c in configs}) == 3
    assert len({c["networks"]["default"]["name"] for c in configs}) == 3
    for service, key in (("login", "OAUTH2_PROXY_COOKIE_SECRET"), ("api", "OTLP_BEARER_TOKEN")):
        values = {c["services"][service]["environment"][key] for c in configs}
        assert len(values) == 3 and all(value and value not in out + err for value in values)


@pytest.mark.parametrize("bad", ["../escape", "-a", "a_b", "A", "a.b", ""])
def test_bad_identity(launcher, bad):
    with pytest.raises(SystemExit):
        launcher(["init", "a", bad])


def test_collisions_and_tampering(launcher, monkeypatch, tmp_path):
    create(launcher, monkeypatch)
    path = tmp_path / ".workspaces/a-b/c/team.env"
    saved = path.read_text()
    for team, host, port in [("c", "two", 4182), ("d", "ONE", 4182), ("d", "two", 4181)]:
        with pytest.raises(SystemExit):
            create(launcher, monkeypatch, "a-b", team, host, port)
    assert path.read_text() == saved
    create(launcher, monkeypatch, "a-b", "d", "two", 4182)
    other = (tmp_path / ".workspaces/a-b/d/team.env").read_text()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("called Compose"))
    for key in ("OTLP_BEARER_TOKEN=", "COOKIE_SECRET="):
        copy = next(line for line in other.splitlines() if line.startswith(key))
        original = next(line for line in saved.splitlines() if line.startswith(key))
        path.write_text(saved.replace(original, copy))
        with pytest.raises(SystemExit):
            launcher(["up", "a-b", "c"])
    for old, new in [
        ("WORKSPACE_TEAM=c", "WORKSPACE_TEAM=d"),
        ("4181", "4182"),
        ("one.example.org", "two.example.org"),
    ]:
        path.write_text(saved.replace(old, new))
        with pytest.raises(SystemExit):
            launcher(["up", "a-b", "c"])


def test_membership(monkeypatch):
    settings = dict(
        database_url="test",
        public_base_url="https://one.example.org",
        oidc_email_domain="example.org",
        oidc_issuer_url="https://id.example.org",
        workspace_org="a",
        workspace_team="b",
        workspace_members="",
    )
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **settings)
    settings["workspace_members"] = "Admin@example.org, member@example.org"
    config = Settings(_env_file=None, **settings)
    app = IdentityBoundary(Response(), config)
    client = TestClient(app, client=("127.0.0.1", 1234))
    try:
        for user, status in [("admin", 200), ("member", 200), ("other", 401)]:
            headers = {"x-forwarded-email": f"{user}@example.org"}
            assert client.get("/api/me", headers=headers).status_code == status

    finally:
        client.close()

    monkeypatch.setattr(upstream, "get_settings", lambda: config)
    oidc = upstream.OIDCUpstream(issuer=config.oidc_issuer_url, client_id="id", client_secret="key")
    keys = SimpleNamespace(keys=[SimpleNamespace(key_id="test", key="test")])
    monkeypatch.setattr(oidc, "_get_jwks", AsyncMock(return_value=keys))
    monkeypatch.setattr(upstream.jwt, "get_unverified_header", lambda token: {"kid": "test"})
    claims = {"email": "other@example.org", "email_verified": True}
    monkeypatch.setattr(upstream.jwt, "decode", lambda *a, **kw: claims)
    with pytest.raises(ValueError):
        asyncio.run(oidc.verify_id_token("test", nonce=None))
    claims["email"] = "member@example.org"
    assert asyncio.run(oidc.verify_id_token("test", nonce=None)) == "member@example.org"

    monkeypatch.setattr(provider, "get_settings", lambda: config)
    now = datetime.now(UTC).replace(tzinfo=None)
    grant = SimpleNamespace(
        email="other@example.org", client_id="app", created_at=now, revoked_at=None
    )
    row = SimpleNamespace(kind="access", grant_id=1, expires_at=now + timedelta(hours=1))
    session = MagicMock()
    session.return_value.__enter__.return_value.get.side_effect = [row, grant, row, grant]
    oauth = provider.DashboardOAuthProvider(
        public_base_url=config.public_base_url,
        upstream=MagicMock(),
        fernet=MagicMock(),
        static=StaticTokenVerifier("machine"),
        session_factory=session,
    )
    assert asyncio.run(oauth.load_access_token("existing")) is None
    grant.email = "member@example.org"
    assert asyncio.run(oauth.load_access_token("existing"))
    assert asyncio.run(oauth.load_access_token("machine"))


@pytest.mark.parametrize("exchange", ["code", "refresh"])
def test_removed_member_cannot_exchange_credentials(monkeypatch, exchange):
    config = Settings(
        _env_file=None,
        database_url="test",
        public_base_url="https://one.example.org",
        oidc_email_domain="example.org",
        oidc_issuer_url="https://id.example.org",
        workspace_org="a",
        workspace_team="b",
        workspace_members="member@example.org",
    )
    monkeypatch.setattr(provider, "get_settings", lambda: config)
    session = MagicMock()
    db = session.return_value.__enter__.return_value
    db.execute.return_value.rowcount = 1
    oidc = AsyncMock()
    oidc.refresh.return_value = SimpleNamespace(id_token=None, refresh_token=None)
    oauth = provider.DashboardOAuthProvider(
        public_base_url=config.public_base_url,
        upstream=oidc,
        fernet=MagicMock(),
        static=StaticTokenVerifier("machine"),
        session_factory=session,
    )
    monkeypatch.setattr(oauth, "_prune", lambda db: None)
    client = SimpleNamespace(client_id="app")
    now = datetime.now(UTC).replace(tzinfo=None)
    saved = SimpleNamespace(
        id="grant",
        client_id="app",
        email="removed@example.org",
        revoked_at=None,
        upstream_refresh_enc="encrypted",
        created_at=now,
        expires_at=now + timedelta(hours=1),
    )
    if exchange == "code":
        db.get.side_effect = [saved, None]
        request = oauth.exchange_authorization_code(client, SimpleNamespace(code="pending"))
    else:
        row = SimpleNamespace(kind="refresh", grant_id=saved.id, expires_at=saved.expires_at)
        db.get.side_effect = [row, saved, saved, None]
        request = oauth.exchange_refresh_token(client, SimpleNamespace(token="existing"), ["mcp"])
    with pytest.raises(provider.TokenError) as exc:
        asyncio.run(request)
    assert exc.value.error == "invalid_grant"
    db.add_all.assert_not_called()
    oidc.refresh.assert_not_awaited()
