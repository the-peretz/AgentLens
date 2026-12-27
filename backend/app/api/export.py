"""`/api/export/*` -- streamed CSV/JSON downloads over the shared service layer."""

import logging
from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from app.api.deps import DateRange, DateRangeDep, OptionalDateRangeDep, get_db
from app.auth import Principal, require_export_identity
from app.exporting import MEDIA_TYPES, Column, csv_stream, filename, json_stream
from app.middleware import REDACT_KEY_PATTERN
from app.services import analytics as analytics_svc
from app.services import pull_requests as pull_requests_svc
from app.services import seats as seats_svc
from app.services import sessions as sessions_svc
from app.services import subagents as subagents_svc
from app.services import usage as usage_svc
from app.services import users as users_svc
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


def _stream(
    rows: list[dict], columns: Sequence[Column], base: str, rng: DateRange, fmt: str
) -> StreamingResponse:
    gen = csv_stream(rows, columns) if fmt == "csv" else json_stream(rows, columns)
    name = filename(base, rng.from_, rng.to, fmt)
    return StreamingResponse(
        gen,
        media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/users")
def export_users(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    sort: str = "cost_usd",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export users by %s via %s", principal.subject, principal.via)
    if not _principal_is_admin(principal) and REDACT_KEY_PATTERN.search(sort):
        sort = "sessions"
    try:
        payload = users_svc.list_users(db, since=rng.from_, until=rng.to, sort=sort, limit=None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _stream(payload["users"], _visible(USER_COLUMNS, principal), "users", rng, format)


@router.get("/sessions")
def export_sessions(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    user: str | None = None,
    repo: str | None = None,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export sessions by %s via %s", principal.subject, principal.via)
    payload = sessions_svc.list_sessions(
        db, since=rng.from_, until=rng.to, user=user, repo=repo, limit=None
    )
    columns = _visible(SESSION_COLUMNS, principal)
    return _stream(payload["sessions"], columns, "sessions", rng, format)


@router.get("/usage")
def export_usage(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    group_by: Literal["model", "user"] = "model",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export usage by %s via %s", principal.subject, principal.via)
    payload = usage_svc.usage_series(db, since=rng.from_, until=rng.to, group_by=group_by)
    return _stream(payload["series"], _visible(USAGE_COLUMNS, principal), "usage", rng, format)


@router.get("/skills")
def export_skills(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export skills by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.skills(db, since=rng.from_, until=rng.to)
    return _stream(payload["skills"], _visible(SKILL_COLUMNS, principal), "skills", rng, format)


@router.get("/repos")
def export_repos(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export repos by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.repos(db, since=rng.from_, until=rng.to)
    return _stream(payload["repos"], _visible(REPO_COLUMNS, principal), "repos", rng, format)


@router.get("/impact")
def export_impact(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export impact by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.impact(db, since=rng.from_, until=rng.to)
    columns = _visible(IMPACT_USER_COLUMNS, principal)
    return _stream(payload["users"], columns, "impact", rng, format)


@router.get("/mcp")
def export_mcp(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export mcp by %s via %s", principal.subject, principal.via)
    payload = analytics_svc.mcp_health(db, since=rng.from_, until=rng.to)
    return _stream(payload["servers"], _visible(MCP_COLUMNS, principal), "mcp", rng, format)


@router.get("/seats")
def export_seats(
    principal: _PrincipalDep,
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
    return _stream(payload["members"], SEAT_COLUMNS, "seats", rng, format)


@router.get("/pull-requests")
def export_pull_requests(
    principal: _PrincipalDep,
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
    columns = _visible(PR_COLUMNS, principal)
    return _stream(payload["pull_requests"], columns, "pull-requests", rng, format)


@router.get("/subagents")
def export_subagents(
    principal: _PrincipalDep,
    rng: DateRange = DateRangeDep,
    format: Literal["csv", "json"] = "csv",
    view: Literal["types", "users", "repos", "models"] = "types",
    db: Session = Depends(get_db),
) -> StreamingResponse:
    log.info("export subagents by %s via %s", principal.subject, principal.via)
    payload = subagents_svc.subagent_overview(db, since=rng.from_, until=rng.to)
    key, columns = _SUBAGENT_VIEWS[view]
    return _stream(
        payload[key], _visible(columns, principal), f"subagents-{view}", rng, format
    )
