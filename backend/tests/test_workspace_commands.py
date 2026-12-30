"""Workspace launcher commands, public address spelling and example links."""

import os
import runpy
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from starlette.responses import Response
from starlette.testclient import TestClient

from app.boundary import IdentityBoundary
from app.config import Settings

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    main = runpy.run_path(str(ROOT / "scripts/workspace.py"))["main"]
    monkeypatch.setitem(main.__globals__, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
    return main


def create(launcher, monkeypatch, origin="https://app.example.org"):
    answers = iter(
        [
            origin,
            "4181",
            "admin@example.org",
            "",
            "oidc",
            "example.org",
            "https://id.example.org",
            "client-id",
            "n",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr("getpass.getpass", lambda _: "client-secret")
    launcher(["init", "acme", "engineering"])


def stand_in(tmp_path, monkeypatch, body):
    """Put a fake docker first on PATH. It records its arguments one per line."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "docker"
    script.write_text(
        f"#!{sys.executable}\n"
        "import sys\nfrom pathlib import Path\n"
        f"Path({str(tmp_path / 'argv')!r}).write_text('\\n'.join(sys.argv[1:]))\n" + body
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return lambda: (tmp_path / "argv").read_text().split("\n")


def prefix(tmp_path):
    return [
        "compose",
        "-p",
        "agentlens_acme_engineering",
        "--env-file",
        str(tmp_path / ".workspaces/acme/engineering/team.env"),
        "-f",
        str(tmp_path / "compose.team.yml"),
    ]


def test_exec_addresses_the_workspace_and_keeps_arguments(launcher, monkeypatch, tmp_path, capfd):
    create(launcher, monkeypatch)
    body = "print('job output'); print('job log', file=sys.stderr)"
    recorded = stand_in(tmp_path, monkeypatch, body)
    words = ["python", "-m", "app.rollup", "--backfill", "3", "$(touch nope); a b"]
    launcher(["exec", "acme", "engineering", *words])
    assert recorded() == [*prefix(tmp_path), "exec", "-T", "api", *words]
    launcher(["exec", "acme", "engineering", "--", *words])
    assert recorded() == [*prefix(tmp_path), "exec", "-T", "api", *words]
    out, err = capfd.readouterr()
    assert "job output" in out and "job log" in err


def test_exec_returns_the_command_status_without_a_time_limit(launcher, monkeypatch, tmp_path):
    create(launcher, monkeypatch)
    stand_in(tmp_path, monkeypatch, "sys.exit(7)")
    run = launcher.__globals__["subprocess"].run

    def inspect(args, **kwargs):
        assert kwargs.get("timeout") is None and not kwargs.get("shell")
        return run(args, **kwargs)

    monkeypatch.setattr(launcher.__globals__["subprocess"], "run", inspect)
    with pytest.raises(SystemExit) as exit_info:
        launcher(["exec", "acme", "engineering", "false"])
    assert exit_info.value.code == 7
    with pytest.raises(SystemExit) as exit_info:
        launcher(["exec", "acme", "engineering"])
    assert exit_info.value.code == 2


def test_logs_passes_compose_arguments(launcher, monkeypatch, tmp_path):
    create(launcher, monkeypatch)
    recorded = stand_in(tmp_path, monkeypatch, "")
    launcher(["logs", "acme", "engineering"])
    assert recorded() == [*prefix(tmp_path), "logs"]
    launcher(["logs", "acme", "engineering", "--tail", "50", "api", "login"])
    assert recorded() == [*prefix(tmp_path), "logs", "--tail", "50", "api", "login"]


@pytest.mark.parametrize("action", ["up", "down", "ps"])
def test_docker_errors_are_shown(launcher, monkeypatch, tmp_path, capfd, action):
    create(launcher, monkeypatch)
    body = "print('no space left on device', file=sys.stderr); sys.exit(1)"
    stand_in(tmp_path, monkeypatch, body)
    with pytest.raises(SystemExit):
        launcher([action, "acme", "engineering"])
    assert "no space left on device" in capfd.readouterr().err


def test_config_errors_stay_hidden(launcher, monkeypatch, tmp_path, capfd):
    create(launcher, monkeypatch)
    stand_in(tmp_path, monkeypatch, "print('client-secret', file=sys.stderr); sys.exit(1)")
    with pytest.raises(SystemExit):
        launcher(["config", "acme", "engineering"])
    out, err = capfd.readouterr()
    assert "client-secret" not in out + err


def test_up_has_no_time_limit(launcher, monkeypatch, tmp_path):
    create(launcher, monkeypatch)
    limits = []
    monkeypatch.setattr(
        launcher.__globals__["subprocess"],
        "run",
        lambda args, **kwargs: limits.append(kwargs["timeout"]),
    )
    launcher(["up", "acme", "engineering"])
    launcher(["ps", "acme", "engineering"])
    assert limits == [None, 600]


SPELLINGS = [
    ("https://App.Example.ORG", "https://app.example.org"),
    ("https://app.example.org:443", "https://app.example.org"),
    ("HTTPS://APP.example.org:443", "https://app.example.org"),
    ("https://App.example.org:8443", "https://app.example.org:8443"),
]


@pytest.mark.parametrize(("entered", "stored"), SPELLINGS)
def test_wizard_stores_the_browser_spelling(
    launcher, monkeypatch, tmp_path, capsys, entered, stored
):
    create(launcher, monkeypatch, entered)
    saved = (tmp_path / ".workspaces/acme/engineering/team.env").read_text()
    assert f"PUBLIC_BASE_URL={stored}\n" in saved
    assert f"{stored}/oauth2/callback" in capsys.readouterr().out


@pytest.mark.parametrize(("entered", "stored"), SPELLINGS)
def test_server_accepts_browser_origin(entered, stored):
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pw@localhost/agentlens",
        public_base_url=entered,
        oidc_issuer_url="https://ID.example.org",
        oidc_email_domain="example.org",
    )
    assert settings.public_base_url == stored
    assert settings.oidc_issuer_url == "https://ID.example.org"  # issuers must match exactly

    async def ok(scope, receive, send):
        await Response("ok")(scope, receive, send)

    client = TestClient(IdentityBoundary(ok, settings), client=("127.0.0.1", 1))
    headers = {"X-Forwarded-Email": "user@example.org", "Origin": stored}
    assert client.post("/api/collector/pair", headers=headers).status_code == 200


def test_server_still_refuses_a_path():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://user:pw@localhost/agentlens",
            public_base_url="https://app.example.org/",
            oidc_issuer_url="https://id.example.org",
            oidc_email_domain="example.org",
        )


def server_settings(public_base_url):
    return Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pw@localhost/agentlens",
        public_base_url=public_base_url,
        oidc_issuer_url="https://id.example.org",
        oidc_email_domain="example.org",
    )


@pytest.mark.parametrize(
    ("entered", "stored"),
    [
        ("https://[2001:0DB8:0000:0000:0000:0000:0000:0001]:443", "https://[2001:db8::1]"),
        ("https://[0:0:0:0:0:0:0:1]:8443", "https://[::1]:8443"),
    ],
)
def test_ipv6_address_is_stored_compressed(entered, stored):
    assert server_settings(entered).public_base_url == stored


@pytest.mark.parametrize("host", ["b\u00fccher.example.org", "\u212aey.example.org"])
def test_non_ascii_host_is_refused(host):
    with pytest.raises(ValidationError, match="xn--"):
        server_settings(f"https://{host}")


def test_multiprovider_license_link_resolves():
    readme = ROOT / "examples/multiprovider/README.md"
    links = [part.split('"')[0] for part in readme.read_text().split('href="')[1:]]
    for link in links:
        if "LICENSE" in link:
            assert (readme.parent / link).is_file()
