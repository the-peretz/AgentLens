"""Scheduled personal reports for macOS and Linux. Run once per invocation."""

import argparse
from collections import Counter
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit
import warnings

if __package__:
    from . import agentlens
else:
    import agentlens

HOME = Path.home() / ".config" / "agentlens"
CONFIG = HOME / "collector.json"
PATTERNS = {"claude": "*.jsonl", "codex": "rollout-*.jsonl", "cursor": "*.csv"}


def save(path, text):
    fd, tmp = tempfile.mkstemp(dir=HOME)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def destination(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or "\\" in url or parsed.port == 0):
        raise ValueError("Expected an HTTPS origin")
    return parsed


def validate(path):
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError("Symlink in source")
    if not (path.is_dir() or path.is_file()):
        raise ValueError("Missing source")


def configure(args):
    config = {"days": args.days}
    if not any(getattr(args, name) for name in PATTERNS) or not 1 <= args.days <= 90:
        raise ValueError("Select at least one source and 1 to 90 days")
    for name in PATTERNS:
        paths = [Path(os.path.abspath(p.expanduser())) for p in getattr(args, name)]
        for path in paths:
            validate(path)
        config[name] = list(map(str, paths))
    if args.team:
        destination(args.team)
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("AgentLens device token: ").strip()
        if not re.fullmatch(r"al_device_[A-Za-z0-9_-]{43}", token):
            raise ValueError("Invalid device token")
        config.update(team=args.team, token=token)
    save(CONFIG, json.dumps(config))
    print("Saved. Scheduled runs will sync to your team." if args.team else "Saved. Local reports only.")


def files(paths, name, skipped):
    for source in paths:
        path = Path(source)
        # A source that is gone must not stop the others. Links are still refused.
        if not path.exists() and not any(p.is_symlink() for p in (path, *path.parents)):
            skipped[source] += 1
            continue
        validate(path)
        if path.is_file():
            yield path
            continue
        candidates = (p for p in path.rglob(PATTERNS[name]) if not p.is_symlink() and p.is_file())
        if name == "cursor":
            latest = max(candidates, key=lambda p: p.stat().st_mtime_ns, default=None)
            if latest:
                yield latest
        else:
            yield from candidates


def upload(url, token, body):
    target = destination(url)
    # Direct TLS only. Never follow a redirect with the device credential.
    conn = http.client.HTTPSConnection(target.hostname, target.port, timeout=20)
    try:
        conn.request("POST", "/api/collector/snapshot", body=body.encode(),
                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError("Upload rejected")
    finally:
        conn.close()


def report_skipped(skipped):
    """Scheduled output may be mailed: print a count and keep file names private."""
    listing = HOME / "skipped.txt"
    if not skipped:
        listing.unlink(missing_ok=True)
        return
    text = "".join(f"{number}\t{name}\n" for name, number in sorted(skipped.items()))
    save(listing, text.encode(errors="backslashreplace").decode())
    print(f"Skipped {skipped.total()} records or files. "
          "See ~/.config/agentlens/skipped.txt.", file=sys.stderr)


def run():
    if CONFIG.is_symlink() or CONFIG.stat().st_mode & 0o077:
        raise PermissionError("Private configuration required")
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    skipped = Counter()
    inputs = {name: files(config[name], name, skipped) for name in PATTERNS}
    try:
        rows = agentlens.collect(argparse.Namespace(days=config["days"], models=False, **inputs),
                                 skipped=skipped)
    finally:
        report_skipped(skipped)
    body = json.dumps({"version": 1, "daily": rows}, separators=(",", ":"))
    save(HOME / "report.json", body)
    save(HOME / "report.html", agentlens.render(rows))
    if config.get("team"):
        try:
            upload(config["team"], config["token"], body)
        except (OSError, ValueError, http.client.HTTPException):
            print("Local reports saved. Upload failed. Check the URL and pairing.", file=sys.stderr)
            return 1
    return 0


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("configure", help="Replace all settings and optional pairing")
    for name in PATTERNS:
        setup.add_argument("--" + name, nargs="+", type=Path, action="extend", default=[])
    setup.add_argument("--days", type=int, default=30)
    setup.add_argument("--team", help="HTTPS origin for optional device sync")
    commands.add_parser("run", help="Refresh reports once")
    args = cli.parse_args()
    if os.name != "posix":
        cli.error("Background collection requires macOS or Linux.")
    import fcntl

    os.umask(0o077)
    try:
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        if HOME.is_symlink() or HOME.stat().st_uid != os.getuid() or HOME.stat().st_mode & 0o077:
            raise PermissionError("Private directory required")
        with (HOME / "collector.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return configure(args) if args.command == "configure" else run()
    except Exception as exc:
        # Scheduled jobs may send stderr by mail. Keep paths, secrets and records out.
        print(f"Collector failed ({type(exc).__name__}). Check setup, permissions and usage data.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
