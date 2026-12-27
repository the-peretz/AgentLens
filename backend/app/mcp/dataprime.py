"""The guard for `run_dataprime_query`. This module IS the deliverable."""

import datetime as dt

from app.config import Settings

MAX_ROWS = 5_000  # matches q_session_spans' existing `limit 5000`
MAX_WINDOW_DAYS = 90  # hard ceiling
DEFAULT_WINDOW_DAYS = 7  # bounded default when the caller gives no dates

MAX_QUERY_CHARS = 4_000

ALLOWED_SOURCES = frozenset({"spans", "logs"})

ALLOWED_VERBS = frozenset(
    {
        "filter",
        "where",
        "choose",
        "select",
        "groupby",
        "aggregate",
        "orderby",
        "sortby",
        "limit",
        "count",
        "countby",
        "distinct",
        "extract",
        "create",
        "replace",
        "block",
        "top",
        "bottom",
        "dedupeby",
        "roundtime",
    }
)

_SOURCE_VERB = "source"

FORBIDDEN_FIELD = "claude.tool.summary"

_ALLOWED_CHARS = frozenset(chr(c) for c in range(0x20, 0x7F)) | {"\n", "\t"}

_COMMENT_MARKERS = ("//", "/*", "*/", "--")

_QUOTE_CHARS = ("'", '"')

_AMBIGUOUS_QUOTE_SEQUENCES = ("''", '""')


class QueryRejected(ValueError):
    """Raised by `validate_dataprime_query`/`resolve_window` with a reason.

    Deliberately a `ValueError` subclass (matching `ToolInputError` in
    app/mcp/server.py) but NOT a subclass of `ToolInputError` itself: this
    module has no import on app.mcp.server (server.py imports FROM this
    module, so the reverse import would be a cycle), and there is no need
    for one -- `_guard_unexpected_errors` in server.py catches
    `(ToolInputError, QueryRejected)` explicitly, so a rejected query's
    reason still reaches the caller unchanged (the model needs to know WHY
    to correct itself), while anything else raised out of the tool body
    (e.g. CoralogixError) is still genericized.
    """


def _check_length(query: str) -> str:
    stripped = query.strip()
    if not stripped:
        raise QueryRejected("query must not be empty")
    if len(stripped) > MAX_QUERY_CHARS:
        raise QueryRejected(
            f"query is {len(stripped)} characters, exceeding the {MAX_QUERY_CHARS}-character limit"
        )
    return stripped


def _check_charset(query: str) -> None:
    for ch in query:
        if ch not in _ALLOWED_CHARS:
            raise QueryRejected(
                f"query contains a disallowed character: {ch!r} (U+{ord(ch):04X})"
            )


def _check_no_comments(query: str) -> None:
    for marker in _COMMENT_MARKERS:
        if marker in query:
            raise QueryRejected(f"query contains disallowed comment syntax: {marker!r}")


def _check_no_forbidden_field(query: str) -> None:
    if FORBIDDEN_FIELD in query.lower():
        raise QueryRejected(f"query must not reference the {FORBIDDEN_FIELD!r} field")


def scrub_forbidden_fields(value: object) -> object:
    """Drop every dict key equal to / ending with FORBIDDEN_FIELD (any case),
    and every list item that is a dict whose "key" does, recursively."""
    if isinstance(value, dict):
        return {
            k: scrub_forbidden_fields(v)
            for k, v in value.items()
            if not _is_forbidden_name(k)
        }
    if isinstance(value, list):
        return [
            scrub_forbidden_fields(item)
            for item in value
            if not (isinstance(item, dict) and _is_forbidden_name(item.get("key")))
        ]
    if isinstance(value, str) and FORBIDDEN_FIELD in value.lower():
        return "[REDACTED]"
    return value


def _is_forbidden_name(name: object) -> bool:
    return isinstance(name, str) and name.lower().endswith(FORBIDDEN_FIELD)


def _check_no_ambiguous_quoting(query: str) -> None:
    for seq in _AMBIGUOUS_QUOTE_SEQUENCES:
        if seq in query:
            raise QueryRejected(
                f"query contains ambiguous quote sequence {seq!r} "
                "(doubled quotes are not a recognized escape)"
            )


def _split_top_level(query: str) -> list[str]:
    """Split `query` on `|` and `\n` at the top level only.

    An explicit character state machine, not a regex: a regex cannot track
    quote state, and the state needed here (are we inside a string literal,
    and which quote opened it) is exactly what a regex is bad at.

    Recognizes NO escape convention for a quote embedded in a literal: a
    quote character always toggles string state, full stop -- no backslash
    lookahead, no doubled-quote lookahead. This is deliberate and is the
    safe direction, not a missing feature:

    This guard cannot verify from this codebase whether DataPrime's actual
    string-literal grammar supports backslash escaping, doubled-quote
    escaping, both, or neither. Whatever the guard assumes about "inside a
    string" must be a SUBSET of what DataPrime itself would parse as inside
    a string, never a superset:
      - If the guard recognizes an escape convention DataPrime does NOT,
        the guard's "inside a string" region is LARGER than DataPrime's --
        the guard can be tricked into treating a `| <verb>` as part of a
        literal it lets through as one `filter` stage, while DataPrime
        parses the same bytes as a closed string followed by a live pipe
        stage. That is a bypass.
      - If the guard recognizes FEWER conventions than DataPrime (i.e. this
        implementation), the guard's string region is a SUBSET -- it can at
        worst over-split and reject a query DataPrime would have accepted
        (a false rejection), never under-split and admit a hidden stage.

    So: no escapes. A `'` always closes/opens a literal that started with
    `'`, unconditionally, and likewise for `"`. `''`/`""` (empty string,
    doubled-quote escape, or two adjacent literals -- genuinely ambiguous
    without knowing DataPrime's grammar) is therefore rejected outright by
    `_check_no_ambiguous_quoting`, called before this function, rather than
    guessed at here.

    Deliberately does NOT track bracket/paren depth either, for the same
    fail-closed reason: tracking depth would let an attacker open a bracket
    to hide a `|`-separated stage inside it -- i.e. depth tracking creates
    the exact hole it looks like it closes. Without it, `filter (a | b)`
    splits into a bogus trailing segment ("b)") that fails the verb check
    and the whole query is rejected: a false rejection of arguably-
    legitimate syntax, but it fails CLOSED, which is the only acceptable
    direction for a guard of this shape.

    Raises QueryRejected if the scan ends while still inside an unterminated
    string literal -- nearly every quote-desync bypass ends unbalanced, so
    this is the language-agnostic teeth of the whole state machine.
    """
    segments: list[str] = []
    current: list[str] = []
    in_string = False
    quote_char = ""
    for ch in query:
        if in_string:
            current.append(ch)
            if ch == quote_char:
                in_string = False
            continue
        if ch in _QUOTE_CHARS:
            in_string = True
            quote_char = ch
            current.append(ch)
            continue
        if ch == "|" or ch == "\n":
            segments.append("".join(current))
            current = []
            continue
        current.append(ch)

    if in_string:
        raise QueryRejected("query contains an unterminated string literal")

    segments.append("".join(current))
    return segments


def _check_pipeline(query: str) -> None:
    segments = [seg.strip() for seg in _split_top_level(query)]
    segments = [seg for seg in segments if seg]  # drop empty segments (blank lines)

    if not segments:
        raise QueryRejected("query must not be empty")

    first = segments[0]
    words = first.split(None, 1)
    if not words or words[0].lower() != _SOURCE_VERB:
        raise QueryRejected(
            "query must be a read-only 'source spans' or 'source logs' pipeline"
        )
    rest = words[1] if len(words) > 1 else ""
    source_words = rest.split(None, 1)
    if not source_words:
        raise QueryRejected("query must name a source, e.g. 'source spans'")
    source_name = source_words[0]
    if source_name not in ALLOWED_SOURCES:
        raise QueryRejected(
            f"source {source_name!r} is not allowed; allowed sources are "
            f"{sorted(ALLOWED_SOURCES)}"
        )
    if len(source_words) > 1 and source_words[1].strip():
        raise QueryRejected(
            f"unexpected text after the source name: {source_words[1].strip()!r}; "
            "start a new stage with '|' so its verb can be checked"
        )

    for segment in segments[1:]:
        verb_words = segment.split(None, 1)
        if not verb_words:
            continue
        verb = verb_words[0].lower()
        if verb not in ALLOWED_VERBS:
            raise QueryRejected(
                f"stage verb {verb_words[0]!r} is not allowed; allowed verbs are "
                f"{sorted(ALLOWED_VERBS)}"
            )


def validate_dataprime_query(query: str) -> str:
    """Validate `query` against the nine-rule guard and return it normalized.

    "Normalized" means stripped of leading/trailing whitespace -- the exact
    text sent to Coralogix is this return value, not the caller's raw input.

    Raises `QueryRejected` (with a caller-facing reason) on any violation.
    """
    stripped = _check_length(query)
    _check_charset(stripped)
    _check_no_forbidden_field(stripped)
    _check_no_comments(stripped)
    _check_no_ambiguous_quoting(stripped)
    _check_pipeline(stripped)
    return stripped


def _clamp(value: int, ceiling: int) -> int:
    """Clamp `value` into [1, ceiling] -- ops can tighten, never loosen, and
    a zero/negative setting can never produce a zero/negative effective
    value (a footgun that would make every query return nothing, or worse,
    be passed through with an invalid limit)."""
    return max(1, min(value, ceiling))


def effective_max_rows(settings: Settings) -> int:
    """The row cap actually enforced: `settings.dataprime_max_rows` clamped
    into [1, MAX_ROWS] so operations can tighten without a code change but
    can never loosen past the module ceiling."""
    return _clamp(settings.dataprime_max_rows, MAX_ROWS)


def effective_max_window_days(settings: Settings) -> int:
    """The window ceiling actually enforced, clamped the same way as
    `effective_max_rows`."""
    return _clamp(settings.dataprime_max_window_days, MAX_WINDOW_DAYS)


def resolve_window(
    from_date: str | None,
    to_date: str | None,
    now: dt.datetime,
    max_window_days: int = MAX_WINDOW_DAYS,
) -> tuple[dt.datetime, dt.datetime]:
    """Resolve and bound the query's time window.

    - Neither date given: `[now - DEFAULT_WINDOW_DAYS, now]`.
    - Both given: parsed as `YYYY-MM-DD` (strict, matching `_parse_range` in
      app/mcp/server.py), end-of-day inclusive on `to_date`, and rejected if
      the span exceeds `max_window_days`.
    - Exactly one given: rejected (mirrors `_parse_range`'s pairing rule --
      an isolated bound is ambiguous, not a partial default).

    `now` may be naive or tz-aware; the resolved start/end datetimes inherit
    `now.tzinfo` so a caller passing `dt.datetime.now(dt.UTC)` never ends up
    subtracting an aware datetime from a naive one (`end - start` raises
    `TypeError` if the two are mixed).

    The day-count comparison for the span is done on DATES, not on the
    end-of-day-inflated datetimes -- so a from/to pair exactly
    `max_window_days` apart is accepted, not pushed over the boundary by
    inflating `to_date` to 23:59:59.
    """
    if from_date is None and to_date is None:
        end = now
        start = now - dt.timedelta(days=DEFAULT_WINDOW_DAYS)
        return start, end

    if from_date is None or to_date is None:
        raise QueryRejected("from_date and to_date must both be supplied, or both omitted")

    try:
        since = dt.date.fromisoformat(from_date)
        until = dt.date.fromisoformat(to_date)
    except ValueError as exc:
        raise QueryRejected(
            f"dates must be YYYY-MM-DD; got from_date={from_date!r} to_date={to_date!r}"
        ) from exc

    if since > until:
        raise QueryRejected(f"'from_date' ({from_date}) must not be after 'to_date' ({to_date})")

    span_days = (until - since).days
    if span_days > max_window_days:
        raise QueryRejected(
            f"window of {span_days} days exceeds the {max_window_days}-day maximum"
        )

    tzinfo = now.tzinfo
    start = dt.datetime(since.year, since.month, since.day, tzinfo=tzinfo)
    end = dt.datetime(
        until.year, until.month, until.day, 23, 59, 59, tzinfo=tzinfo
    )
    return start, min(end, now)
