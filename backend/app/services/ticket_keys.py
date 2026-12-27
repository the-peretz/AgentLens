"""Jira ticket key recognition for PR titles and branch names."""

import re
from typing import Literal

from app.config import get_settings

DENYLIST: frozenset[str] = frozenset(
    {
        "CVE", "UTF", "SHA", "ISO", "RFC", "GPT", "HTTP", "TLS", "MD", "X", "V",
        "NODE", "PYTHON", "FIX", "ISSUE", "RELEASE", "LODASH",
    }
)  # fmt: skip

START_ONLY_PREFIXES: frozenset[str] = frozenset({"PR", "OPUS"})

BOT_BRANCH_PREFIXES = ("dependabot/", "renovate/")

_KEY = r"[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}"
_KEY_RE = re.compile(_KEY)
_TITLE_RE = re.compile(rf"^\s*[\[(]?\s*(?P<keys>{_KEY}(?:[,\s]+{_KEY})*)(?=$|[:\s\])\-])")
_TITLE_SEPARATORS_RE = re.compile(r"^[:\s\])\-]+")
_ANYWHERE_RE = re.compile(rf"(?<![A-Za-z0-9])({_KEY})(?![A-Za-z0-9])")
_BRANCH_RE = re.compile(rf"^(?P<key>{_KEY})(?![A-Za-z0-9])")


def _filter(keys: list[str], allow: frozenset[str] | None) -> set[str]:
    out = {k.upper() for k in keys}
    if allow is not None:
        return {k for k in out if k.split("-", 1)[0] in allow}
    return {k for k in out if k.split("-", 1)[0] not in DENYLIST}


def _positional_keys(text: str, kind: Literal["title", "branch"]) -> list[str]:
    """Keys in the start-only position (title prefix / branch last segment), unfiltered."""
    if kind == "title":
        m = _TITLE_RE.match(text)
        return _KEY_RE.findall(m.group("keys")) if m else []
    m = _BRANCH_RE.match(text.rsplit("/", 1)[-1])
    return [m.group("key")] if m else []


def extract_keys(
    text: str, *, kind: Literal["title", "branch"], allow: frozenset[str] | None
) -> set[str]:
    if kind == "branch" and text.lower().startswith(BOT_BRANCH_PREFIXES):
        return set()
    if allow is None:
        return _filter(_positional_keys(text, kind), None)
    keys = _filter(_ANYWHERE_RE.findall(text), allow)
    if keys & {k for k in keys if k.split("-", 1)[0] in START_ONLY_PREFIXES}:
        positional = {k.upper() for k in _positional_keys(text, kind)}
        keys = {k for k in keys if k.split("-", 1)[0] not in START_ONLY_PREFIXES or k in positional}
    return keys


def pr_keys(title: str, head_branch: str, *, allow: frozenset[str] | None) -> set[str]:
    return extract_keys(title, kind="title", allow=allow) | extract_keys(
        head_branch, kind="branch", allow=allow
    )


def project_allowlist() -> frozenset[str] | None:
    raw = get_settings().jira_project_keys
    parts = {p.strip().upper() for p in raw.split(",") if p.strip()}
    return frozenset(parts) or None


def normalise_key(key: str) -> str:
    if not _KEY_RE.fullmatch(key):
        raise ValueError(f"not a ticket key: {key!r}")
    return key.upper()


def jira_url(key: str) -> str | None:
    base = get_settings().jira_base_url
    return f"{base.rstrip('/')}/browse/{key}" if base else None


def strip_title_keys(title: str, *, allow: frozenset[str] | None) -> str:
    """Drop the leading keys (and separators) only when extract_keys would accept them."""
    m = _TITLE_RE.match(title)
    if not m:
        return title
    leading = _KEY_RE.findall(m.group("keys"))
    if len(_filter(leading, allow)) != len({k.upper() for k in leading}):
        return title
    rest = _TITLE_SEPARATORS_RE.sub("", title[m.end() :]).strip()
    return rest or title
