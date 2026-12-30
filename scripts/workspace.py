"""Manage independent AgentLens Compose projects on this Docker host."""

import argparse
import base64
import getpass
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = {
    "up": ["up", "-d", "--build"],
    "down": ["down"],
    "ps": ["ps"],
    "config": ["config", "--quiet"],
}
PASSTHROUGH = {
    "exec": "Run a command in the API container",
    "logs": "Show container logs (accepts docker compose logs arguments)",
}
DOMAIN = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(value):
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", value),
        "Use 1–32 lowercase letters, digits or hyphens, starting with a letter or digit.",
    )
    return value


def https(value, origin=False):
    try:
        url = urlsplit(value)
        valid = (
            (value.lower() if origin else value).startswith("https://")
            and re.fullmatch(DOMAIN, url.hostname or "")
            and url.username is None
            and (url.port is None or url.port > 0)
            and not url.netloc.endswith(":")
            and not re.search(r"[\s?#]", value)
            and not (origin and url.path)
        )
    except ValueError:
        valid = False
    require(valid, "Invalid HTTPS origin or issuer URL.")
    return url.hostname


def normalize_origin(value):
    """Spell an origin as browsers send it: lowercase host, no default port."""
    host = https(value, origin=True)
    port = urlsplit(value).port
    return f"https://{host}" + ("" if port in (None, 443) else f":{port}")


def prompt(org, team):
    origin = input("External HTTPS origin (no trailing slash): ").strip()
    port = input("Loopback port [4180]: ").strip() or "4180"
    admin = input("Admin email: ").strip().lower()
    members = input("Other member emails (comma-separated, optional): ").strip().lower()
    provider = input("Provider [oidc], google or github: ").strip() or "oidc"
    domain = input("Email domain: ").strip().lower()
    issuer = input("HTTPS issuer: ").strip() if provider == "oidc" else ""
    github = input("GitHub organization: ").strip() if provider == "github" else ""
    client = input("OAuth client ID: ").strip()
    secret = getpass.getpass("OAuth client secret: ")
    otlp = input("Enable native OTLP ingestion? [y/N] ").strip().lower()
    return {
        "WORKSPACE_ORG": org,
        "WORKSPACE_TEAM": team,
        "AGENTLENS_PORT": port,
        "PUBLIC_BASE_URL": origin,
        "ADMIN_EMAILS": admin,
        "WORKSPACE_MEMBERS": admin + ("," + members if members else ""),
        "AUTH_PROVIDER": provider,
        "OIDC_EMAIL_DOMAIN": domain,
        "OIDC_ISSUER_URL": issuer,
        "GITHUB_ORG": github,
        "SECURITY_INTERNAL_DOMAINS": domain,
        "OIDC_CLIENT_ID": client,
        "OIDC_CLIENT_SECRET": secret,
        "COOKIE_SECRET": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        "OTLP_BEARER_TOKEN": secrets.token_hex(32) if otlp in {"yes", "y"} else "",
    }


def validate(org, team, values, used):
    require(
        (values["WORKSPACE_ORG"], values["WORKSPACE_TEAM"]) == (org, team),
        "Workspace identity differs from its directory.",
    )
    host = https(values["PUBLIC_BASE_URL"], origin=True)
    port = values["AGENTLENS_PORT"]
    require(
        re.fullmatch(r"[1-9][0-9]{0,4}", port) and int(port) <= 65535, "Invalid port."
    )
    provider = values["AUTH_PROVIDER"]
    require(provider in {"oidc", "google", "github"}, "Invalid provider.")
    if provider == "oidc":
        https(values["OIDC_ISSUER_URL"])
    if provider == "github":
        require(
            re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", values["GITHUB_ORG"]),
            "Invalid GitHub organization.",
        )
    domain = values["OIDC_EMAIL_DOMAIN"]
    require(re.fullmatch(DOMAIN, domain), "Invalid email domain.")
    members = {m.strip().lower() for m in values["WORKSPACE_MEMBERS"].split(",")}
    admins = {m.strip().lower() for m in values["ADMIN_EMAILS"].split(",")}
    require(
        admins <= members
        and all(re.fullmatch(r"[^@\s]+@" + re.escape(domain), m) for m in members),
        "Check admin and member emails.",
    )
    require(
        values["COOKIE_SECRET"]
        and values["OIDC_CLIENT_ID"]
        and values["OIDC_CLIENT_SECRET"],
        "Missing login credentials.",
    )
    for kind, value in [
        ("hostname", host),
        ("port", port),
        ("client", values["OIDC_CLIENT_ID"]),
    ]:
        require((kind, value) not in used, f"Duplicate workspace {kind}.")
        used.add((kind, value))
    for key, value in values.items():
        if value and (
            key.endswith("_BEARER_TOKEN")
            or key
            in {"COOKIE_SECRET", "OIDC_CLIENT_SECRET", "MCP_OAUTH_ENCRYPTION_KEY"}
        ):
            require(
                ("secret", value) not in used, "Use independent workspace credentials."
            )
            used.add(("secret", value))


def literal(value):
    # Keep the file grammar deliberately smaller than Compose dotenv syntax.
    require(
        value == value.strip() and not re.search(r"[\\'\r\n\x00]", value),
        "Remove outer whitespace, apostrophes, backslashes or control characters.",
    )
    return f"'{value}'" if re.search(r'[\s$#"]', value) else value


def read_settings(path, allowed):
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, sep, raw = line.partition("=")
        require(
            sep and key in allowed and key not in values,
            "Unknown or duplicate setting.",
        )
        value = raw[1:-1] if len(raw) >= 2 and raw[0] == raw[-1] == "'" else raw
        require(
            raw == literal(value) or raw == f"'{value}'", "Quote special values with '."
        )
        values[key] = value
    return values


def manage(args):
    base = ROOT / ".workspaces"
    template = (ROOT / ".env.example").read_text().splitlines()
    defaults = dict(
        line.split("=", 1) for line in template if line and not line.startswith("#")
    )
    keys = ["WORKSPACE_ORG", "WORKSPACE_TEAM", "WORKSPACE_MEMBERS", "AGENTLENS_PORT"]
    keys.extend(defaults)
    used = set()
    for file in sorted(base.glob("*/*/team.env")):
        org, team = map(identifier, file.relative_to(base).parts[:2])
        require(file.resolve() == file, "Workspace paths may not contain symlinks.")
        values = read_settings(file, keys)
        validate(org, team, values, used)
        if args.action == "list":
            print(
                f"{org}/{team}  {values['PUBLIC_BASE_URL']}  127.0.0.1:{values['AGENTLENS_PORT']}"
            )
    if args.action == "list":
        return

    org, team = identifier(args.org), identifier(args.team)
    path = base / org / team / "team.env"
    if args.action == "init":
        require(not path.exists(), "Workspace already exists.")
        values = prompt(org, team)
        entered = values["PUBLIC_BASE_URL"]
        values["PUBLIC_BASE_URL"] = normalize_origin(entered)
        validate(org, team, values, used)
        settings = {**defaults, **values}
        content = "".join(f"{key}={literal(settings[key])}\n" for key in keys)
        for directory in (base, base / org, path.parent):
            require(
                not directory.is_symlink(), "Workspace paths may not contain symlinks."
            )
            directory.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as output:
            output.write(content)
        print(f"Created {path.relative_to(ROOT)}")
        if values["PUBLIC_BASE_URL"] != entered:
            print(
                f"Public address saved as {values['PUBLIC_BASE_URL']}. "
                f"Register {values['PUBLIC_BASE_URL']}/oauth2/callback with your provider."
            )
        return

    require(path.is_file(), "Unknown workspace.")
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "HOME",
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_CONFIG",
            "DOCKER_CERT_PATH",
            "DOCKER_TLS_VERIFY",
        )
        if k in os.environ
    }
    if args.action == "exec":
        words = args.extra[1:] if args.extra[:1] == ["--"] else args.extra
        require(words, "Give the command to run in the API container.")
        # No TTY, so that cron and pipes work.
        operation = ["exec", "-T", "api", *words]
    elif args.action == "logs":
        operation = ["logs", *args.extra]
    else:
        operation = ACTIONS[args.action]
    command = [
        "docker",
        "compose",
        "-p",
        f"agentlens_{org}_{team}",
        "--env-file",
        str(path),
        "-f",
        str(ROOT / "compose.team.yml"),
        *operation,
    ]
    if args.action in PASSTHROUGH:
        # Jobs and followed logs may run for hours. Report their own exit status.
        code = subprocess.run(command, env=env).returncode
        return code if code >= 0 else 128 - code
    # A first build can be slow. Configuration errors may quote credentials.
    subprocess.run(
        command,
        env=env,
        check=True,
        timeout=None if args.action == "up" else 600,
        stderr=subprocess.DEVNULL if args.action == "config" else None,
    )
    if args.action == "config":
        print("Compose configuration valid.")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    for action in ("init", *ACTIONS):
        command = actions.add_parser(action)
        command.add_argument("org")
        command.add_argument("team")
    for action, description in PASSTHROUGH.items():
        command = actions.add_parser(action, help=description)
        command.add_argument("org")
        command.add_argument("team")
        command.add_argument("extra", nargs=argparse.REMAINDER, metavar="arguments")
    args = cli.parse_args(argv)
    try:
        code = manage(args)
    except KeyboardInterrupt:
        sys.exit(130)
    except subprocess.TimeoutExpired:
        cli.error("Docker Compose did not finish within ten minutes.")
    except subprocess.CalledProcessError:
        if args.action == "config":
            cli.error("Compose rejected this workspace's settings.")
        cli.error("Docker Compose failed. Its output above gives the reason.")
    except ValueError as exc:
        cli.error(str(exc))
    except (KeyError, OSError, EOFError, subprocess.SubprocessError):
        cli.error(
            "Check workspace settings, file permissions and Docker Compose availability."
        )
    if code:
        sys.exit(code)


if __name__ == "__main__":
    main()
