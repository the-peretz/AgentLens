import datetime as dt
import logging
from collections.abc import Iterator

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cache import TTLCache
from app.coralogix import queries as q
from app.coralogix.client import DataPrimeClient
from app.models import SessionSummary
from app.rollup.aggregate import build_session_summaries
from app.services.command_family import command_family
from app.services.ticket_keys import extract_keys, project_allowlist

log = logging.getLogger(__name__)

_NANOSECOND_FLOOR = 1e17
_MICROSECOND_FLOOR = 1e14


def _iso_from_span_ts(value: object) -> str | None:
    """Coralogix returns `$m.timestamp` as epoch nanoseconds; the rest of
    this API speaks naive-UTC ISO strings. Never raises — an unparseable or
    nonsensical value degrades to `None` with a warning logged, because one
    bad span timestamp must not fail the whole session-detail response.
    """
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            return dt.datetime.fromisoformat(value.rstrip("Z")).isoformat()
        except ValueError:
            log.warning("unparseable span timestamp %r; emitting null", value)
            return None
    if isinstance(value, bool):
        log.warning("non-numeric, non-string span timestamp %r; emitting null", value)
        return None
    if isinstance(value, int | float):
        magnitude = abs(value)
        if magnitude >= _NANOSECOND_FLOOR:
            seconds, ns_remainder = divmod(int(value), 1_000_000_000)
            micros = ns_remainder // 1000
        elif magnitude >= _MICROSECOND_FLOOR:
            seconds, micros = divmod(int(value), 1_000_000)
        else:
            millis = int(value)
            seconds, ms_remainder = divmod(millis, 1000)
            micros = ms_remainder * 1000
        epoch = dt.datetime(1970, 1, 1)
        try:
            return (epoch + dt.timedelta(seconds=seconds, microseconds=micros)).isoformat()
        except (OverflowError, ValueError):
            log.warning("out-of-range span timestamp %r; emitting null", value)
            return None
    log.warning("non-numeric, non-string span timestamp %r; emitting null", value)
    return None


def _to_json(s: SessionSummary) -> dict:
    return {
        "session_id": s.session_id,
        "user_email": s.user_email,
        "user_name": s.user_name,
        "repo": s.repo,
        "branch": s.branch,
        "model": s.model,
        "terminal_type": s.terminal_type,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        "cost_usd": s.cost_usd,
        "input_tokens": s.input_tokens,
        "output_tokens": s.output_tokens,
        "prompts": s.prompts,
        "tool_calls": s.tool_calls,
        "api_errors": s.api_errors,
    }


def _row_to_json(row: dict) -> dict:
    """Render a freshly-aggregated (not yet persisted) session row.

    Same key set and types as `_to_json` so the live "recent" list and the
    historical list are interchangeable for the frontend; fields a live query
    cannot supply come out as null/0 exactly as they would from a DB row that
    the rollup has not filled in yet.
    """
    started, ended = row.get("started_at"), row.get("ended_at")
    return {
        "session_id": row["session_id"],
        "user_email": row.get("user_email") or "",
        "user_name": row.get("user_name") or "",
        "repo": row.get("repo") or "",
        "branch": row.get("branch") or "",
        "model": row.get("model") or "",
        "terminal_type": row.get("terminal_type") or "",
        "started_at": started.isoformat() if started else None,
        "ended_at": ended.isoformat() if ended else None,
        "cost_usd": float(row.get("cost_usd") or 0.0),
        "input_tokens": int(row.get("input_tokens") or 0),
        "output_tokens": int(row.get("output_tokens") or 0),
        "prompts": int(row.get("prompts") or 0),
        "tool_calls": int(row.get("tool_calls") or 0),
        "api_errors": int(row.get("api_errors") or 0),
    }


def _conditions(
    since: dt.date,
    until: dt.date,
    user: str | None,
    repo: str | None,
    emails: set[str] | None,
) -> list:
    conditions = [
        SessionSummary.started_at >= dt.datetime(since.year, since.month, since.day),
        SessionSummary.started_at
        < dt.datetime(until.year, until.month, until.day) + dt.timedelta(days=1),
    ]
    if user:
        conditions.append(SessionSummary.user_email == user.lower())
    if repo:
        conditions.append(SessionSummary.repo == repo)
    if emails is not None:
        conditions.append(SessionSummary.user_email.in_(emails))
    return conditions


_JSON_COLUMNS = (
    "session_id", "user_email", "user_name", "repo", "branch", "model", "terminal_type",
    "started_at", "ended_at", "cost_usd", "input_tokens", "output_tokens", "prompts",
    "tool_calls", "api_errors",
)  # fmt: skip


def iter_sessions(
    db: Session,
    since: dt.date,
    until: dt.date,
    user: str | None = None,
    repo: str | None = None,
    emails: set[str] | None = None,
) -> Iterator[dict]:
    """Every session `list_sessions` would list, one at a time.

    Reads through a server-side cursor, so memory does not grow with the range.
    The caller keeps `db` open until the iterator is exhausted or closed.
    """
    stmt = (
        select(*(getattr(SessionSummary, name) for name in _JSON_COLUMNS))
        .where(*_conditions(since, until, user, repo, emails))
        .order_by(SessionSummary.started_at.desc())
        .execution_options(yield_per=1000)
    )
    with db.execute(stmt) as result:
        for row in result:
            yield _to_json(row)


def list_sessions(
    db: Session,
    since: dt.date,
    until: dt.date,
    user: str | None = None,
    repo: str | None = None,
    limit: int | None = 100,
    emails: set[str] | None = None,
) -> dict:
    """List sessions in a date range, optionally filtered by user/repo/group.

    `emails` optionally constrains the result to one identity provider group's
    members, composing with `user` as an intersection (both apply at once)
    rather than a conflict. `None` means "no filter"; an EMPTY SET means "a
    real group with no members" and must yield zero sessions. Test
    `is not None`, never truthiness -- `if emails:` collapses the two and
    returns the company-wide view under a group label.
    """
    conditions = _conditions(since, until, user, repo, emails)
    stmt = select(SessionSummary).where(*conditions).order_by(SessionSummary.started_at.desc())
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = db.execute(stmt).scalars().all()

    total_tokens, total_sessions = db.execute(
        select(
            func.coalesce(
                func.sum(SessionSummary.input_tokens + SessionSummary.output_tokens), 0
            ),
            func.count(),
        ).where(*conditions)
    ).one()

    return {
        "sessions": [_to_json(s) for s in rows],
        "total_tokens": int(total_tokens),
        "total_sessions": int(total_sessions),
    }


def _split_activity(rows: list[dict]) -> dict[str, list[dict]]:
    """Recast one (session, operation, model) result into the rollup's inputs."""
    ends: list[dict] = []
    models: list[dict] = []
    totals: dict[str, dict[str, dict]] = {
        "api.request": {}, "tool.result": {}, "user.prompt": {}, "api.error": {},
    }  # fmt: skip
    counters = {"tool.result": "tool_calls", "user.prompt": "prompts", "api.error": "api_errors"}
    for row in rows:
        sid, op = row.get("session_id"), row.get("op")
        if not sid:
            continue
        if op == "session.stop":
            ends.append({"session_id": sid, "ended_at": row.get("last_ts")})
        if op not in totals:
            continue
        total = totals[op].setdefault(sid, {"session_id": sid})
        if op == "api.request":
            events = row.get("events")
            models.append({"session_id": sid, "model": row.get("model"), "requests": events})
            for key in ("cost_usd", "input_tokens", "output_tokens"):
                total[key] = total.get(key, 0.0) + float(row.get(key) or 0)
        else:
            key = counters[op]
            total[key] = total.get(key, 0) + int(float(row.get("events") or 0))
    return {
        "end_rows": ends,
        "api_rows": list(totals["api.request"].values()),
        "tool_rows": list(totals["tool.result"].values()),
        "prompt_rows": list(totals["user.prompt"].values()),
        "error_rows": list(totals["api.error"].values()),
        "model_rows": models,
    }


def _merge_restarts(rows: list[dict]) -> list[dict]:
    """One row per session: resuming or compacting emits another session.start.

    As in the nightly rollup, the earliest start wins and a later non-empty
    detail replaces an earlier one.
    """
    merged: dict[str, dict] = {}
    for row in sorted(rows, key=lambda r: (r["started_at"] is None, r["started_at"] or 0)):
        kept = merged.get(row["session_id"])
        if kept is None:
            merged[row["session_id"]] = row
            continue
        for field in ("user_email", "user_name", "repo", "branch", "model", "terminal_type"):
            kept[field] = row[field] or kept[field]
    return list(merged.values())


def recent_sessions(
    client: DataPrimeClient, live_cache: TTLCache, ttl: int, now: dt.datetime, limit: int = 100
) -> dict:
    """Today's sessions, live from Coralogix (the rollup only runs nightly).

    Same JSON shape as the historical list endpoint so the Sessions view can
    concatenate the two; raises CoralogixError when Coralogix is down — the
    caller degrades to an empty list plus `live_unavailable`, per the spec's
    live-view degradation rule.
    """
    start = dt.datetime(now.year, now.month, now.day)

    def fetch() -> dict:
        def run(query: str) -> list[dict]:
            return client.query(query, start, now, tier="TIER_ARCHIVE")

        meta_rows = run(q.q_session_meta())
        activity = _split_activity(run(q.q_session_activity()))
        rows = _merge_restarts(build_session_summaries(meta_rows=meta_rows, **activity))
        out = [_row_to_json(r) for r in rows]
        out.sort(key=lambda r: (r["started_at"] or ""), reverse=True)
        return {
            "sessions": out,
            "as_of": now.isoformat() + "Z",
            "live_unavailable": False,
        }

    payload = live_cache.get_or_set(("sessions_recent", start.date().isoformat()), ttl, fetch)
    return {**payload, "sessions": payload["sessions"][:limit]}


def session_spans(
    client: DataPrimeClient, live_cache: TTLCache, ttl: int, session_id: str, now: dt.datetime
) -> list[dict]:
    """Raises ValueError on an invalid id, CoralogixError when Coralogix is down.

    The try/except for CoralogixError is deliberately left to the caller (the
    route), OUTSIDE the cached producer: catching it here would make a
    Coralogix outage cache `[]` for the full slow TTL (1h), so every later
    request would be served a fabricated "this session has no spans" answer
    long after Coralogix recovered. Only a successful fetch — including a
    legitimately empty one — is cached.
    """
    q.safe_session_id(session_id)

    def fetch_spans() -> list[dict]:
        rows = client.query(
            q.q_session_spans(session_id),
            now - dt.timedelta(days=90),
            now,
            tier="TIER_ARCHIVE",
        )
        for row in rows:
            row["ts"] = _iso_from_span_ts(row.get("ts"))
            summary = row.pop("tool_summary", None)
            is_bash = row.get("tool_name") == "Bash"
            row["command_family"] = (
                command_family(summary)
                if is_bash and isinstance(summary, str) and summary.strip()
                else None
            )
        return rows

    return live_cache.get_or_set(("session_spans", session_id), ttl, fetch_spans)


def session_summary(db: Session, session_id: str) -> dict | None:
    summary = db.get(SessionSummary, session_id)
    if summary is None:
        return None
    return _to_json(summary) | {
        "ticket_keys": sorted(
            extract_keys(summary.branch, kind="branch", allow=project_allowlist())
        )
    }
