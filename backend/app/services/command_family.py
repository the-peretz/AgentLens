"""Map a Bash command's first token to a closed watch-list family.

Secret safety: the result is always a WATCHLIST literal or OTHER, never any
part of the input, because the first token can be a secret (``TOKEN=abc``).
"""

import re

WATCHLIST: tuple[str, ...] = (
    "kubectl", "helm", "aws", "gcloud", "az", "terraform", "tofu", "docker",
    "ssh", "scp", "rsync", "curl", "wget", "nc", "psql", "mysql", "mongosh",
    "redis-cli", "rm", "sudo", "chmod", "chown", "base64", "openssl",
    "security", "op", "vault", "gh", "git",
)  # fmt: skip
OTHER = "other"

_INDEX = {name: i for i, name in enumerate(WATCHLIST)}

_PROD = re.compile(r"(?:^|[^a-z0-9])prod(?:uction)?(?:[^a-z0-9]|$)", re.IGNORECASE)


def command_family(summary: str | None) -> str:
    token = (summary or "").strip()
    if not token or "=" in token:
        return OTHER
    name = token.rsplit("/", 1)[-1].rstrip(";&|")
    return WATCHLIST[_INDEX[name]] if name in _INDEX else OTHER


def prod_hint(summary: str | None) -> bool:
    return bool(_PROD.search(summary or ""))
