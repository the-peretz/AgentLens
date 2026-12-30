"""`/api/export/*` -- streamed CSV/JSON downloads over the shared service layer."""

import logging
from collections.abc import Generator, Iterable, Iterator, Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from app.api.deps import (
    DateRange,
    DateRangeDep,
    GroupEmailsDep,
    OptionalDateRangeDep,
    get_db,
)
from app.auth import Principal, require_export_identity
from app.config import get_settings
from app.exporting import (
    MEDIA_TYPES,
    Column,
    csv_stream,
    filename,
    for_spreadsheet,
    json_stream,
)
from app.middleware import REDACT_KEY_PATTERN
from app.services import analytics as analytics_svc
from app.services import pull_requests as pull_requests_svc
from app.services import seats as seats_svc
from app.services import sessions as sessions_svc
from app.services import subagents as subagents_svc
from app.services import usage as usage_svc
from app.services import users as users_svc
from app.services.telemetry import available_signals
from app.viewer import admin_email_set

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/export", tags=["export"])

_PrincipalDep = Annotated[Principal, Depends(require_export_identity)]

USER_COLUMNS: Sequence[Column] = [
    Column("user_email"),
    Column("user_name"),
    Column("last_seen"),
    Column("sessions"),
    Column("prompts"),
    Column("subagents"),
    Column("cost_usd"),
    Column("tool_calls"),
    Column("api_errors"),
    Column("tokens"),
]

SESSION_COLUMNS: Sequence[Column] = [
    Column("session_id"),
    Column("user_email"),
    Column("user_name"),
    Column("repo"),
    Column("branch"),
    Column("model"),
    Column("terminal_type"),
    Column("started_at"),
    Column("ended_at"),
    Column("cost_usd"),
    Column("input_tokens"),
    Column("output_tokens"),
    Column("prompts"),
    Column("tool_calls"),
    Column("api_errors"),
]

USAGE_COLUMNS: Sequence[Column] = [
    Column("date"),
    Column("key"),
    Column("cost_usd"),
    Column("input_tokens"),
    Column("output_tokens"),
    Column("cache_read_tokens"),
    Column("cache_creation_tokens"),
]

SKILL_COLUMNS: Sequence[Column] = [
    Column("skill_name"),
    Column("plugin"),
    Column("invocations"),
    Column("successes"),
    Column("sources"),
    Column("users"),
    Column("avg_duration_ms"),
    Column("success_rate"),
    Column("tokens"),
    Column("cost_usd"),
]

REPO_COLUMNS: Sequence[Column] = [
    Column("repo"),
    Column("sessions"),
    Column("users"),
    Column("reads"),
    Column("edits"),
]

IMPACT_USER_COLUMNS: Sequence[Column] = [
    Column("user_email"),
    Column("loc_added"),
    Column("commits"),
    Column("prs"),
    Column("active_user_seconds"),
    Column("accept_rate"),
]

MCP_COLUMNS: Sequence[Column] = [
    Column("server_name"),
    Column("transport"),
    Column("connections"),
    Column("failures"),
    Column("disconnects"),
    Column("failure_rate"),
    Column("avg_connect_ms"),
]

SEAT_COLUMNS: Sequence[Column] = [
    Column("email"),
    Column("name"),
    Column("seat_tier"),
    Column("status"),
    Column("org_name"),
    Column("sessions"),
    Column("cost_usd"),
    Column("cli_cost_usd"),
    Column("desktop_cost_usd"),
    Column("desktop_requests"),
    Column("source"),
    Column("last_active"),
    Column("teams"),
    Column("team_count"),
]

PR_COLUMNS: Sequence[Column] = [
    Column("pr_url"),
    Column("repo"),
    Column("number"),
    Column("title"),
    Column("head_branch"),
    Column("base_branch"),
    Column("created_at"),
    Column("user_email"),
    Column("github_login"),
    Column("sessions"),
    Column("cost_usd"),
    Column("input_tokens"),
    Column("output_tokens"),
    Column("prompts"),
    Column("tool_calls"),
    Column("active_user_seconds"),
    Column("active_cli_seconds"),
    Column("first_session_at"),
    Column("last_session_at"),
]

SUBAGENT_TYPE_COLUMNS: Sequence[Column] = [
    Column("type"),
    Column("kind"),
    Column("launches"),
    Column("users"),
    Column("sessions"),
    Column("avg_duration_s"),
    Column("total_duration_s"),
]

SUBAGENT_USER_COLUMNS: Sequence[Column] = [
    Column("user_email"),
    Column("user_name"),
    Column("launches"),
    Column("distinct_types"),
    Column("top_type"),
    Column("sessions"),
]

SUBAGENT_REPO_COLUMNS: Sequence[Column] = [
    Column("repo"),
    Column("launches"),
    Column("users"),
    Column("sessions"),
    Column("top_type"),
]

SUBAGENT_MODEL_COLUMNS: Sequence[Column] = [
    Column("subagent_type"),
    Column("model"),
    Column("requests"),
    Column("cost_usd"),
    Column("share"),
    Column("attribution"),
]

_SUBAGENT_VIEWS: dict[str, tuple[str, Sequence[Column]]] = {
    "types": ("by_type", SUBAGENT_TYPE_COLUMNS),
    "users": ("by_user", SUBAGENT_USER_COLUMNS),
    "repos": ("by_repo", SUBAGENT_REPO_COLUMNS),
    "models": ("model_mix", SUBAGENT_MODEL_COLUMNS),
}


def _principal_is_admin(principal: Principal) -> bool:
    if principal.via == "bearer":
        return True
    return principal.subject.strip().lower() in admin_email_set()


def _visible(columns: Sequence[Column], principal: Principal) -> Sequence[Column]:
    if _principal_is_admin(principal):
        return columns
    return [c for c in columns if not REDACT_KEY_PATTERN.search(c.key)]


def _text_safe(
    columns: Sequence[Column], principal: Principal, measured_only: bool
) -> Sequence[Column]:
    """Visible columns, unchanged as a set; dashboard requests keep text as text."""
    visible = _visible(columns, principal)
    return for_spreadsheet(visible) if measured_only else visible


def _dashboard_columns(
    columns: Sequence[Column], principal: Principal, db: Session, measured_only: bool, prefix: str
) -> Sequence[Column]:
    """Keep the public export schema stable unless a dashboard requests measured fields."""
    visible = _visible(columns, principal)
    if not measured_only:
        return visible
    visible = for_spreadsheet(visible)
    if get_settings().agentlens_demo:
        return visible
    signals = set(available_signals(db, admin=_principal_is_admin(principal)))
    measured = {
        "cost_usd": prefix + "billing" in signals,
        "tokens": prefix + "input" in signals or prefix + "output" in signals,
        "input_tokens": prefix + "input" in signals,
        "output_tokens": prefix + "output" in signals,
        "cache_read_tokens": prefix + "cache-read" in signals,
        "cache_creation_tokens": prefix + "cache-creation" in signals,
    }
    if columns is USER_COLUMNS:
        measured.update(
            sessions="session-counts" in signals,
            prompts="prompts" in signals,
            tool_calls="tool-calls" in signals,
            api_errors="errors" in signals,
            subagents="subagents" in signals,
        )
    return [column for column in visible if measured.get(column.key, True)]


class _ClosingResponse(StreamingResponse):
    """Closes its generator even when the client leaves before the end."""

    def __init__(self, content: Generator[str], **kwargs) -> None:
        super().__init__(content, **kwargs)
        self._content = content

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._content.close()


def _batched(chunks: Iterable[str], size: int = 500) -> Generator[str]:
    """Join chunks: each one sent costs a thread switch. The first goes out at once."""
    iterator = iter(chunks)
    yield next(iterator, "")
    batch: list[str] = []
    for chunk in iterator:
        batch.append(chunk)
        if len(batch) >= size:
            yield "".join(batch)
            batch.clear()
    if batch:
        yield "".join(batch)


def _stream(
    rows: Iterable[dict], columns: Sequence[Column], base: str, rng: DateRange, fmt: str
) -> StreamingResponse:
    gen = csv_stream(rows, columns) if fmt == "csv" else json_stream(rows, columns)
    name = filename(base, rng.from_, rng.to, fmt)
    return _ClosingResponse(
        _batched(gen),
        media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/users")
def export_users(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    sort: str = "cost_usd",
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export users by %s via %s", principal.subject, principal.via)
    if not _principal_is_admin(principal) and REDACT_KEY_PATTERN.search(sort):
        sort = "sessions"
    try:
        payload = users_svc.list_users(
            db, since=rng.from_, until=rng.to, sort=sort, limit=None, emails=emails
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    columns = _dashboard_columns(USER_COLUMNS, principal, db, measured_only, "")
    return _stream(payload["users"], columns, "users", rng, format)


@router.get("/sessions")
def export_sessions(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    user: str | None = None,
    repo: str | None = None,
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export sessions by %s via %s", principal.subject, principal.via)
    columns = _dashboard_columns(SESSION_COLUMNS, principal, db, measured_only, "session-")
    bind = db.get_bind()
    db.close()  # the download reads through its own session, open as long as it streams

    def rows() -> Iterator[dict]:
        with Session(bind) as stream_db:
            yield from sessions_svc.iter_sessions(
                stream_db, rng.from_, rng.to, user=user, repo=repo, emails=emails
            )

    return _stream(rows(), columns, "sessions", rng, format)


@router.get("/usage")
def export_usage(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    group_by: Literal["model", "user"] = "model",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export usage by %s via %s", principal.subject, principal.via)
    payload = usage_svc.usage_series(db, since=rng.from_, until=rng.to, group_by=group_by)
    prefix = "model-" if group_by == "model" else ""
    columns = _dashboard_columns(USAGE_COLUMNS, principal, db, measured_only, prefix)
    return _stream(payload["series"], columns, "usage", rng, format)


@router.get("/skills")
def export_skills(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export skills by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.skills(db, since=rng.from_, until=rng.to)
    columns = _dashboard_columns(SKILL_COLUMNS, principal, db, measured_only, "skill-")
    return _stream(payload["skills"], columns, "skills", rng, format)


@router.get("/repos")
def export_repos(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export repos by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.repos(db, since=rng.from_, until=rng.to)
    columns = _text_safe(REPO_COLUMNS, principal, measured_only)
    return _stream(payload["repos"], columns, "repos", rng, format)


@router.get("/impact")
def export_impact(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export impact by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.impact(db, since=rng.from_, until=rng.to)
    columns = _text_safe(IMPACT_USER_COLUMNS, principal, measured_only)
    return _stream(payload["users"], columns, "impact", rng, format)


@router.get("/mcp")
def export_mcp(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export mcp by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.mcp_health(db, since=rng.from_, until=rng.to)
    columns = _text_safe(MCP_COLUMNS, principal, measured_only)
    return _stream(payload["servers"], columns, "mcp", rng, format)


@router.get("/seats")
def export_seats(
    principal: _PrincipalDep,
    measured_only: bool = False,
    format: Literal["csv", "json"] = "csv",
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    custom_range: DateRange | None = OptionalDateRangeDep,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    if not _principal_is_admin(principal):
        raise HTTPException(403, "admin only")
    log.info("export seats by %s via %s", principal.subject, principal.via)
    if month is not None:
        if custom_range is not None:
            raise HTTPException(422, "'month' cannot be combined with 'from'/'to'")
        try:
            since, until, roster_as_of = seats_svc.month_range(month)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        rng = DateRange(since, until)
        payload = seats_svc.seat_adoption(db, since=since, until=until, roster_as_of=roster_as_of)
    elif custom_range is not None:
        rng = custom_range
        payload = seats_svc.seat_adoption(db, since=rng.from_, until=rng.to)
    else:
        raise HTTPException(422, "'from' and 'to' (or 'month') are required")
    columns = _text_safe(SEAT_COLUMNS, principal, measured_only)
    return _stream(payload["members"], columns, "seats", rng, format)


@router.get("/pull-requests")
def export_pull_requests(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    user: str | None = None,
    repo: str | None = None,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export pull-requests by %s via %s", principal.subject, principal.via)
    payload = pull_requests_svc.list_prs(
        db, since=rng.from_, until=rng.to, user=user, repo=repo, limit=None
    )
    columns = _dashboard_columns(PR_COLUMNS, principal, db, measured_only, "session-model-")
    return _stream(payload["pull_requests"], columns, "pull-requests", rng, format)


@router.get("/subagents")
def export_subagents(
    principal: _PrincipalDep,
    measured_only: bool = False,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    view: Literal["types", "users", "repos", "models"] = "types",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export subagents by %s via %s", principal.subject, principal.via)
    payload = subagents_svc.subagent_overview(db, since=rng.from_, until=rng.to)
    key, columns = _SUBAGENT_VIEWS[view]
    if view == "models":
        columns = _dashboard_columns(columns, principal, db, measured_only, "subagent-")
    else:
        columns = _text_safe(columns, principal, measured_only)
    return _stream(payload[key], columns, f"subagents-{view}", rng, format)
