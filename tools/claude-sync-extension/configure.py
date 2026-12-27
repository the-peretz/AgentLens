"""Build an unpacked extension limited to the selected AgentLens origin."""

import argparse
import json
import re
from pathlib import Path
from shutil import copyfile, copytree
from urllib.parse import urlsplit

parser = argparse.ArgumentParser()
parser.add_argument("origin", help="HTTPS origin without a path")
args = parser.parse_args()
url = urlsplit(args.origin)
if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?", args.origin) or not url.hostname:
    parser.error("Pass only an HTTPS origin, for example https://dashboard.example.org")
root = Path(__file__).resolve().parent
out = root / "dist"
copytree(root / "src", out / "src", dirs_exist_ok=True)
for file in ["options.html", "notification.png"]:
    copyfile(root / file, out / file)
manifest = json.loads((root / "manifest.json").read_text())
manifest["host_permissions"] = ["https://claude.ai/*", f"https://{url.hostname}/*"]
(out / "manifest.json").write_text(json.dumps(manifest, indent=2))
(out / "src/config.js").write_text(f"export const DASHBOARD_ORIGIN = {json.dumps(args.origin)};\n")
print(f"Load the unpacked extension from {out}")
