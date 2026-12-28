"""Create a private Compose settings file, leaving integrations disabled."""

import argparse
import base64
import os
from pathlib import Path
import secrets

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("--scim", action="store_true", help="Generate a provisioning credential")
cli.add_argument("--mcp", action="store_true", help="Generate a privileged MCP credential")
cli.add_argument("--ingest", action="store_true", help="Generate an extension upload credential")
cli.add_argument("--otlp", action="store_true", help="Generate a native telemetry credential")
args = cli.parse_args()
root = Path(__file__).resolve().parents[1]
settings = (root / ".env.example").read_text().splitlines()
values = {"COOKIE_SECRET": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}
for option in ("scim", "mcp", "ingest", "otlp"):
    if getattr(args, option):
        values[option.upper() + "_BEARER_TOKEN"] = secrets.token_hex(32)
        if option in {"scim", "mcp"}:
            values[option.upper() + "_ENABLED"] = "true"
if args.mcp:
    values["MCP_OAUTH_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
try:
    fd = os.open(root / "team.env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    cli.error("team.env already exists. Edit it in place to preserve existing secrets.")
with os.fdopen(fd, "w", encoding="utf-8") as output:
    for line in settings:
        key = line.partition("=")[0]
        print(f"{key}={values[key]}" if key in values else line, file=output)
print("Created team.env. Replace example domains and supply sign-in provider settings before startup.")
