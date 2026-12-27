"""Canonicalize the raw `claude.model` values seen in telemetry.

Normalization lives HERE, in the service layer, and deliberately NOT in the
rollup: raw IDs are already baked into every historical `models_used` JSON
blob, so normalizing at write time would clean only future days and leave all
history unnormalized. Doing it on read makes the whole backfill retroactive.

The `[1m]` marker (1M-context variant) is stripped so `claude-opus-5[1m]` and
`claude-opus-5` render as one segment in the mix bar. That is right for "which
model are you on" but blurs a real *pricing* difference -- callers needing the
cost distinction must use the raw ID, not this function's output.
"""

import re

FAMILIES: tuple[str, ...] = ("opus", "sonnet", "haiku", "fable", "unknown")

OUTDATED_VERSIONS: frozenset[str] = frozenset(
    {"opus-4.6", "opus-4.7", "sonnet-4", "sonnet-4.5"}
)

_DATESTAMP = re.compile(r"-\d{8}")
_REVISION = re.compile(r"-v\d+(?::\d+)?$")
_FAMILY_VERSION = re.compile(r"(opus|sonnet|haiku|fable)-(\d+(?:-\d+)?)$")


def normalize_model(raw: str) -> tuple[str, str]:
    """Return `(family, version)` for a raw telemetry model ID."""
    text = (raw or "").strip().lower()
    if not text:
        return ("unknown", "unknown")
    text = text.replace("[1m]", "")
    text = text.removeprefix("bedrock/").removeprefix("us.anthropic.")
    text = _DATESTAMP.sub("", text)
    text = _REVISION.sub("", text)

    match = _FAMILY_VERSION.search(text)
    if not match:
        return ("unknown", "unknown")
    family, digits = match.group(1), match.group(2)
    return (family, f"{family}-{digits.replace('-', '.')}")
