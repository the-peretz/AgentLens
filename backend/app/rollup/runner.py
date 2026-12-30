import datetime as dt
import logging
import time
from collections.abc import Callable
from functools import partial
from typing import Any, Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.coralogix import cowork_queries as cq
from app.coralogix import queries as q
from app.coralogix import subagent_queries as sq
from app.coralogix.client import DEFAULT_ROW_LIMIT, LimitError
from app.models import (
    Base,
    ClaudePullRequest,
    DailyContextStats,
    DailyCoworkHookStats,
    DailyCoworkMcpStats,
    DailyCoworkMcpToolStats,
    DailyCoworkModelStats,
    DailyCoworkPluginStats,
    DailyCoworkToolStats,
    DailyCoworkUserHookStats,
    DailyCoworkUserMcpStats,
    DailyCoworkUserStats,
    DailyCoworkUserToolStats,
    DailyImpactStats,
    DailyMcpStats,
    DailyMcpUserStats,
    DailyModelStats,
    DailyOrgUsage,
    DailyRepoImpactStats,
    DailyRepoStats,
    DailySessionCounts,
    DailySkillStats,
    DailySkillTokenStats,
    DailySubagentModelStats,
    DailySubagentSessionStats,
    DailySubagentStats,
    DailyToolStats,
    DailyUserCommandStats,
    DailyUserModelConsistency,
    DailyUserStats,
    DailyUserToolStats,
    OrgSwitch,
    RollupRun,
    SessionActivity,
    SessionModelUsage,
    SessionSummary,
)
from app.rollup import aggregate as agg
from app.rollup import cowork_aggregate as cagg
from app.rollup import subagent_aggregate as sagg

log = logging.getLogger(__name__)

_sleep = time.sleep


class QueryClient(Protocol):
    def query(self, query: str, start: dt.datetime, end: dt.datetime) -> list[dict]: ...


def _require_uncapped(rows: list[dict], name: str) -> list[dict]:
    """Refuse a result that hit the query row cap: the day would be silently partial.

    The message carries a count only, never row content: it lands in
    rollup_runs.error.
    """
    if len(rows) >= DEFAULT_ROW_LIMIT:
        raise RuntimeError(
            f"{name} returned {len(rows)} rows, at the {DEFAULT_ROW_LIMIT}-row cap; "
            "refusing a truncated day"
        )
    return rows


def utc_today() -> dt.date:
    """Rollup days are UTC days; the current one is still filling up."""
    return dt.datetime.now(dt.UTC).date()


SWEEP_LOOKBACK_DAYS = 3
_IN_CHUNK = 500  # SQLite's bound-variable cap is lower than Postgres's


def _bounds(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    start = dt.datetime(day.year, day.month, day.day)
    return start, start + dt.timedelta(days=1)


def _session_metric_bounds(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """Window for a day's *per-session* end/aggregate queries: [day, day+2).

    Sessions cross midnight. A session that starts 23:00 on day N and stops
    01:00 on day N+1 emits its `session.stop` span — and roughly half its
    `api.request`/`tool.result` spans — on day N+1, outside the [N, N+1) window
    used for the day-partitioned rollups. Querying the per-session aggregates
    over [N, N+2) instead means day N's own rollup captures the whole session
    whenever it runs after the following day's data has landed (the normal
    nightly case), rather than permanently recording ended_at=NULL and only
    the pre-midnight share of the cost.

    The wider window cannot double-count: these queries are `groupby session_id
    aggregate`, so each span is attributed to exactly one session total, and
    `_upsert_sessions` writes one row per session. Sessions belonging to day
    N+1 also appear in this window; they are filtered out by
    `build_session_summaries`, which only emits rows for session_ids present in
    the (still day-scoped) `session.start` meta rows.
    """
    start = dt.datetime(day.year, day.month, day.day)
    return start, start + dt.timedelta(days=2)


class StoredRowsKept(RuntimeError):
    """A job refused to replace stored rows with an answer that lacks them."""


def _replace_day(
    db: Session, model: type[Base], day: dt.date, rows: list[dict], allow_empty: bool = False
) -> int:
    """Swap the stored rows of `day` for `rows`.

    An empty result never replaces stored rows unless `allow_empty`: the
    telemetry service may simply no longer hold that day.
    """
    if not rows and not allow_empty:
        stored = db.scalar(
            select(func.count()).select_from(model).where(model.date == day)  # type: ignore[attr-defined]
        )
        if stored:
            raise StoredRowsKept(
                f"no rows for {day}, but {stored} are stored in {model.__tablename__}; "
                "keeping them (--allow-empty replaces them with nothing)"
            )
    db.execute(delete(model).where(model.date == day))  # type: ignore[attr-defined]
    for row in rows:
        db.add(model(**row))
    return len(rows)


def _require_org_sources(
    db: Session, day: dt.date, cli_rows: list[dict], desktop_rows: list[dict]
) -> None:
    """Refuse when a source answers nothing although the stored day has its usage.

    CLI spans and Desktop logs are merged, so one of them coming back empty
    would not leave the merged result empty. `daily_org_usage` records how much
    of a day each source contributed.
    """
    total, cli = db.execute(
        select(
            func.coalesce(func.sum(DailyOrgUsage.requests), 0),
            func.coalesce(func.sum(DailyOrgUsage.cli_requests), 0),
        ).where(DailyOrgUsage.date == day)
    ).one()
    for source, rows, stored in (
        ("CLI", cli_rows, cli),
        ("Desktop", desktop_rows, total - cli),
    ):
        if stored and not rows:
            raise StoredRowsKept(
                f"no {source} rows for {day}, but {stored} {source} requests are stored; "
                "keeping them (--allow-empty replaces the day without them)"
            )


def _upsert_sessions(db: Session, rows: list[dict]) -> int:
    """Insert or update session rows, never regressing a known value.

    Plain `db.merge` overwrites every column, so a re-observation over a
    narrower window (or a day whose spans are only half of the session) would
    clobber a previously-resolved `ended_at` back to NULL. Monotonic-by-field
    merge instead: `started_at` only moves earlier, `ended_at` only later, and
    the activity counters (prompts, tool calls, errors) only grow.

    `cost_usd` and the token totals of an *existing* row are never touched
    here: `session_breakdown` owns them and assigns the sum of the session's
    daily usage rows. A newly inserted row carries this window's values only
    until `session_breakdown` assigns the real ones.
    """
    for row in rows:
        existing = db.get(SessionSummary, row["session_id"])
        if existing is None:
            db.add(SessionSummary(**row))
            continue
        _apply_session_metrics(existing, row)
        for field in ("user_email", "user_name", "repo", "branch", "model", "terminal_type"):
            if field in row and row[field]:
                setattr(existing, field, row[field])
        started_at = row.get("started_at")
        if started_at is not None and (
            existing.started_at is None or started_at < existing.started_at
        ):
            existing.started_at = started_at
    return len(rows)


def _assign_summary_costs(db: Session, session_ids: set[str]) -> int:
    """Set cost and tokens on each existing summary to its usage-row totals.

    The sum runs over *all* dates of `session_model_usage`, so a session that
    spans days (or was resumed) always equals its per-day split regardless of
    which day was rolled up last. Assignment, never max: a stale too-high
    value is corrected down. Sessions with no `session_summaries` row (no
    `session.start`) are skipped. Returns the number of rows assigned.
    """
    db.flush()
    ids = sorted(session_ids)
    assigned = 0
    for i in range(0, len(ids), _IN_CHUNK):
        chunk = ids[i : i + _IN_CHUNK]
        totals = {
            sid: (cost, inp, out)
            for sid, cost, inp, out in db.execute(
                select(
                    SessionModelUsage.session_id,
                    func.sum(SessionModelUsage.cost_usd),
                    func.sum(SessionModelUsage.input_tokens),
                    func.sum(SessionModelUsage.output_tokens),
                )
                .where(SessionModelUsage.session_id.in_(chunk))
                .group_by(SessionModelUsage.session_id)
            )
        }
        for summary in db.execute(
            select(SessionSummary).where(SessionSummary.session_id.in_(chunk))
        ).scalars():
            cost, inp, out = totals.get(summary.session_id, (0.0, 0, 0))
            summary.cost_usd = float(cost or 0.0)
            summary.input_tokens = int(inp or 0)
            summary.output_tokens = int(out or 0)
            assigned += 1
    return assigned


def _ids_with_usage(db: Session, session_ids: set[str]) -> set[str]:
    ids = sorted(session_ids)
    found: set[str] = set()
    for i in range(0, len(ids), _IN_CHUNK):
        found.update(
            db.execute(
                select(SessionModelUsage.session_id).where(
                    SessionModelUsage.session_id.in_(ids[i : i + _IN_CHUNK])
                )
            ).scalars()
        )
    return found


def _upsert_pull_requests(db: Session, rows: list[dict]) -> int:
    """Insert PRs by url; a re-sighting never regresses what is known.

    The same PR url is seen again on re-runs and on later days, so rows are not
    day-keyed. The earliest sighting owns `created_at` and the session behind
    it, but only when it comes from the same user: span tags are client-supplied,
    so another user's earlier-stamped span must not take a PR over. Blank
    title/branches are filled from any later sighting.
    """
    for row in rows:
        existing = db.get(ClaudePullRequest, row["pr_url"])
        if existing is None:
            db.add(ClaudePullRequest(**row))
            continue
        same_owner = row["user_email"].lower() == existing.user_email.lower()
        if same_owner and row["created_at"] < existing.created_at:
            for field in ("created_at", "session_id", "user_email", "github_login", "source"):
                setattr(existing, field, row[field])
        for field in ("title", "head_branch", "base_branch"):
            if not getattr(existing, field) and row[field]:
                setattr(existing, field, row[field])
    return len(rows)


def _apply_session_metrics(existing: SessionSummary, metrics: dict) -> bool:
    """Apply end/activity fields to a session row; True if anything changed.

    Deliberately leaves `cost_usd` / `input_tokens` / `output_tokens` alone
    (see `_assign_summary_costs`), and moves `ended_at` only forward.
    """
    changed = False
    ended_at = metrics.get("ended_at")
    if ended_at is not None and (existing.ended_at is None or ended_at > existing.ended_at):
        existing.ended_at = ended_at
        changed = True
    for field in ("prompts", "tool_calls", "api_errors"):
        if field not in metrics:
            continue
        new = metrics[field]
        if new is not None and new > (getattr(existing, field) or 0):
            setattr(existing, field, new)
            changed = True
    return changed


def _assign_summary_counts(db: Session, session_ids: set[str]) -> None:
    """Raise each summary's counters to the totals of its per-day rows.

    Never lowers one: a session with days from before these rows were kept has
    only some of them, so the stored value can be the larger one.
    """
    db.flush()
    ids = sorted(session_ids)
    c = DailySessionCounts
    for i in range(0, len(ids), _IN_CHUNK):
        totals = db.execute(
            select(
                c.session_id,
                func.sum(c.prompts).label("prompts"),
                func.sum(c.tool_calls).label("tool_calls"),
                func.sum(c.api_errors).label("api_errors"),
            )
            .where(c.session_id.in_(ids[i : i + _IN_CHUNK]))
            .group_by(c.session_id)
        ).mappings()
        for row in totals:
            summary = db.get(SessionSummary, row["session_id"])
            if summary is not None:
                _apply_session_metrics(summary, dict(row))


def _sweep_unfinished_sessions(db: Session, day: dt.date, client: QueryClient) -> int:
    """Re-resolve sessions from earlier days that still have no `ended_at`.

    The widened [day, day+2) window in `_session_metric_bounds` fixes the
    common case, but not every one: if day N's rollup ran *before* day N+1's
    spans existed (a same-day/backfill-catch-up run), the cross-midnight
    session was written with ended_at=NULL (and a partial window cost), and day N's
    rollup will not run again. This sweep, part of day N+1's own rollup, picks
    up exactly those rows — sessions started within the lookback window and
    still open — and re-queries the per-session end/aggregate views over a
    window that covers them, so the session ends up with the correct
    `ended_at` after the day N+1 rollup regardless of when day N ran. Cost is
    not repaired here: `session_breakdown` assigns it from the daily usage rows.

    Idempotent by construction: it only ever moves values forward (see
    `_apply_session_metrics`) and stops touching a session once `ended_at` is
    set, so re-running any day is a no-op on already-repaired rows.
    """
    since = dt.datetime(day.year, day.month, day.day) - dt.timedelta(days=SWEEP_LOOKBACK_DAYS)
    open_ids = set(
        db.execute(
            select(SessionSummary.session_id).where(
                SessionSummary.ended_at.is_(None),
                SessionSummary.started_at.is_not(None),
                SessionSummary.started_at >= since,
            )
        ).scalars()
    )
    if not open_ids:
        return 0
    start, end = since, dt.datetime(day.year, day.month, day.day) + dt.timedelta(days=2)

    # No row-cap check: this only moves values forward, and must not fail the day.
    def run(query: str) -> list[dict]:
        return client.query(query, start, end)

    try:
        metrics = agg.build_session_metrics(
            open_ids,
            end_rows=run(q.q_session_end()),
            api_rows=run(q.q_session_api()),
            tool_rows=run(q.q_session_tools()),
            prompt_rows=run(q.q_session_prompts()),
            error_rows=run(q.q_session_errors()),
        )
    except LimitError as exc:
        log.warning("skipping the open-session sweep for %s: %s", day, exc)
        return 0
    repaired = 0
    for sid, row in metrics.items():
        existing = db.get(SessionSummary, sid)
        if existing is not None and _apply_session_metrics(existing, row):
            repaired += 1
    return repaired


def _record_run(
    db: Session, day: dt.date, job: str, status: str, rows: int, error: str = ""
) -> None:
    existing = db.execute(
        select(RollupRun).where(RollupRun.run_date == day, RollupRun.job == job)
    ).scalar_one_or_none()
    if existing is None:
        existing = RollupRun(run_date=day, job=job)
        db.add(existing)
    existing.status = status
    existing.rows = rows
    existing.error = error.replace("\x00", "")[:2000]
    existing.completed_at = dt.datetime.utcnow()


def _build_jobs(
    db: Session, day: dt.date, client: QueryClient, allow_empty: bool = False
) -> dict[str, Any]:
    """Single source of truth for the rollup job table.

    JOBS is derived from this function's keys (see below), in insertion
    order, instead of being hand-maintained as a parallel list — so a job
    added or removed here can never silently drift out of sync with JOBS
    (and therefore with backfill's "are all jobs done for this day" check).
    """
    start, end = _bounds(day)
    sess_start, sess_end = _session_metric_bounds(day)
    replace = partial(_replace_day, allow_empty=allow_empty)

    def run(query: str) -> list[dict]:
        return _require_uncapped(client.query(query, start, end), "query")

    def run_session(query: str) -> list[dict]:
        """Per-session end/aggregate query, over the cross-midnight window."""
        return _require_uncapped(client.query(query, sess_start, sess_end), "query")

    def session_breakdown_job() -> int:
        usage = agg.build_session_model_usage(day, run(q.q_session_model_usage()))
        activity = agg.build_session_activity(day, run(q.q_session_active_time()))
        counts = agg.build_session_counts(
            day,
            prompt_rows=run(q.q_session_prompts()),
            tool_rows=run(q.q_session_tools()),
            error_rows=run(q.q_session_errors()),
        )
        previous_ids = set(
            db.execute(
                select(SessionModelUsage.session_id).where(SessionModelUsage.date == day)
            ).scalars()
        )
        n = replace(db, SessionModelUsage, day, usage)
        n += replace(db, SessionActivity, day, activity)
        n += replace(db, DailySessionCounts, day, counts)
        _assign_summary_costs(db, previous_ids | {r["session_id"] for r in usage})
        _assign_summary_counts(db, {r["session_id"] for r in counts})
        return n

    def sessions_job() -> int:
        summaries = agg.build_session_summaries(
            meta_rows=run(q.q_session_meta()),
            end_rows=run_session(q.q_session_end()),
            api_rows=run_session(q.q_session_api()),
            tool_rows=run_session(q.q_session_tools()),
            prompt_rows=run_session(q.q_session_prompts()),
            error_rows=run_session(q.q_session_errors()),
            model_rows=run_session(q.q_session_models()),
        )
        n = _upsert_sessions(db, summaries)
        db.flush()
        _sweep_unfinished_sessions(db, day, client)
        # session_breakdown may already have run for this day, and the rows
        # above carry only this window: put the per-day totals back.
        ids = {r["session_id"] for r in summaries}
        _assign_summary_counts(db, ids)
        _assign_summary_costs(db, _ids_with_usage(db, ids))
        return n

    def org_usage_job() -> int:
        cli_rows = run(q.q_org_usage())
        desktop_rows = run(cq.q_cowork_org_usage())
        if not allow_empty:
            _require_org_sources(db, day, cli_rows, desktop_rows)
        return replace(
            db,
            DailyOrgUsage,
            day,
            agg.build_org_usage_daily(
                day, cli_rows, desktop_rows, run(q.q_org_limit_errors())
            ),
        )

    def org_switches_job() -> int:
        def check(cli_rows: list[dict], desktop_rows: list[dict]) -> None:
            stored = db.scalar(
                select(func.count()).select_from(OrgSwitch).where(OrgSwitch.date == day)
            )
            if stored and not allow_empty:
                _require_org_sources(db, day, cli_rows, desktop_rows)

        return replace(db, OrgSwitch, day, _build_org_switches(day, start, end, client, check))

    def subagents_job() -> int:
        pad = dt.timedelta(minutes=sagg.NO_STOP_WINDOW_MINUTES)
        start_rows = _require_uncapped(
            client.query(sq.q_subagent_starts(), start - pad, end), "query"
        )
        stop_rows = _require_uncapped(
            client.query(sq.q_subagent_stops(), start - pad, end + dt.timedelta(days=1)),
            "query",
        )
        launches = sagg.build_launches(start_rows, stop_rows)
        stats, sessions = sagg.build_subagent_daily(day, launches)
        stop_types, stop_sessions = sagg.build_stop_index(day, stop_rows)
        request_sessions = sorted({x.session_id for x in launches} | stop_sessions)
        # Unchecked: a full batch is split and fetched again, not refused.
        requests = sagg.fetch_request_rows(
            lambda query: client.query(query, start, end), request_sessions
        )
        day_models = run(q.q_models_daily())
        n = replace(db, DailySubagentStats, day, stats)
        n += replace(db, DailySubagentSessionStats, day, sessions)
        n += replace(
            db, DailySubagentModelStats, day,
            sagg.build_subagent_model_daily(
                day, launches, requests, day_models, stop_types
            ),
        )
        return n

    return {
        "users": lambda: replace(
            db, DailyUserStats, day,
            agg.merge_user_daily(
                day,
                api_rows=run(q.q_api_by_user()),
                session_rows=run(q.q_sessions_by_user()),
                prompt_rows=run(q.q_prompts_by_user()),
                tool_rows=run(q.q_tools_by_user()),
                subagent_rows=run(q.q_subagents_by_user()),
                error_rows=run(q.q_errors_by_user()),
                model_rows=run(q.q_models_by_user()),
            ),
        ),
        "models": lambda: replace(
            db, DailyModelStats, day, agg.build_model_daily(day, run(q.q_models_daily()))
        ),
        "skills": lambda: replace(
            db, DailySkillStats, day,
            agg.build_skill_daily(day, run(q.q_skill_invokes()), run(q.q_skill_results())),
        ),
        "skill_tokens": lambda: replace(
            db, DailySkillTokenStats, day,
            agg.build_skill_token_daily(
                day, run(q.q_skill_turns()), run(q.q_api_by_turn())
            ),
        ),
        "repos": lambda: replace(
            db, DailyRepoStats, day,
            agg.build_repo_daily(day, run(q.q_repo_sessions()), run(q.q_repo_file_ops())),
        ),
        "context": lambda: replace(
            db, DailyContextStats, day, agg.build_context_daily(day, run(q.q_context_loads()))
        ),
        "impact": lambda: replace(
            db, DailyImpactStats, day, agg.build_impact_daily(day, run(q.q_impact_metrics()))
        ),
        "repo_impact": lambda: replace(
            db, DailyRepoImpactStats, day,
            agg.build_repo_impact_daily(day, run(q.q_repo_impact_metrics())),
        ),
        "mcp": lambda: replace(
            db, DailyMcpStats, day, agg.build_mcp_daily(day, run(q.q_mcp_connections()))
        ),
        "mcp_users": lambda: replace(
            db, DailyMcpUserStats, day,
            agg.build_mcp_user_daily(day, run(q.q_mcp_user_connections())),
        ),
        "tools": lambda: replace(
            db, DailyToolStats, day, agg.build_tool_daily(day, run(q.q_tool_results()))
        ),
        "user_tools": lambda: replace(
            db, DailyUserToolStats, day,
            agg.build_user_tool_daily(
                day, run(q.q_user_tool_results())
            ),
        ),
        "user_commands": lambda: replace(
            db, DailyUserCommandStats, day,
            agg.build_user_command_daily(
                day, run(q.q_user_bash_commands())
            ),
        ),
        "sessions": sessions_job,
        "cowork_users": lambda: replace(
            db, DailyCoworkUserStats, day,
            cagg.build_cowork_user_daily(
                day,
                api_rows=run(cq.q_cowork_api_by_user()),
                tool_rows=run(cq.q_cowork_tool_results_by_user()),
                error_rows=[],
            ),
        ),
        "cowork_models": lambda: replace(
            db, DailyCoworkModelStats, day,
            cagg.build_cowork_model_daily(day, run(cq.q_cowork_models())),
        ),
        "cowork_tools": lambda: replace(
            db, DailyCoworkToolStats, day,
            cagg.build_cowork_tool_daily(
                day,
                result_rows=run(cq.q_cowork_tool_results()),
                decision_rows=run(cq.q_cowork_tool_decisions()),
            ),
        ),
        "cowork_hooks": lambda: replace(
            db, DailyCoworkHookStats, day,
            cagg.build_cowork_hook_daily(day, run(cq.q_cowork_hooks())),
        ),
        "cowork_plugins": lambda: replace(
            db, DailyCoworkPluginStats, day,
            cagg.build_cowork_plugin_daily(day, run(cq.q_cowork_plugins())),
        ),
        "cowork_mcp": lambda: replace(
            db, DailyCoworkMcpStats, day,
            cagg.build_cowork_mcp_daily(day, run(cq.q_cowork_mcp_connections())),
        ),
        "cowork_mcp_tools": lambda: replace(
            db, DailyCoworkMcpToolStats, day,
            cagg.build_cowork_mcp_tool_daily(day, run(cq.q_cowork_mcp_tool_cost())),
        ),
        "cowork_user_tools": lambda: replace(
            db, DailyCoworkUserToolStats, day,
            cagg.build_cowork_user_tool_daily(
                day,
                run(cq.q_cowork_user_tool_results()),
                run(cq.q_cowork_user_tool_decisions()),
            ),
        ),
        "cowork_user_hooks": lambda: replace(
            db, DailyCoworkUserHookStats, day,
            cagg.build_cowork_user_hook_daily(
                day, run(cq.q_cowork_user_hooks())
            ),
        ),
        "cowork_user_mcp": lambda: replace(
            db, DailyCoworkUserMcpStats, day,
            cagg.build_cowork_user_mcp_daily(
                day,
                run(cq.q_cowork_mcp_user_connections()),
            ),
        ),
        "model_consistency": lambda: replace(
            db, DailyUserModelConsistency, day,
            agg.build_model_consistency_daily(day, run(q.q_session_model_turns())),
        ),
        "org_usage": org_usage_job,
        "org_switches": org_switches_job,
        "pull_requests": lambda: _upsert_pull_requests(
            db, agg.build_pull_requests(run(q.q_pr_created()))
        ),
        "session_breakdown": session_breakdown_job,
        "subagents": subagents_job,
    }


def _build_org_switches(
    day: dt.date,
    start: dt.datetime,
    end: dt.datetime,
    client: QueryClient,
    check_sources: Callable[[list[dict], list[dict]], None],
) -> list[dict]:
    window_start = start - dt.timedelta(days=1)

    def run(query: str, since: dt.datetime = window_start) -> list[dict]:
        return _require_uncapped(client.query(query, since, end), "query")

    cli_rows = run(q.q_org_usage())
    desktop_rows = run(cq.q_cowork_org_usage())
    check_sources(cli_rows, desktop_rows)
    org_rows = cli_rows + desktop_rows
    orgs_by_email: dict[str, set[str]] = {}
    raw_emails_by_email: dict[str, set[str]] = {}
    for row in org_rows:
        email = str(row.get("user_email") or "")
        org_id = str(row.get("org_id") or "")
        if email and org_id:
            orgs_by_email.setdefault(email.lower(), set()).add(org_id)
            raw_emails_by_email.setdefault(email.lower(), set()).add(email)

    emails = []
    for email in sorted(email for email, orgs in orgs_by_email.items() if len(orgs) > 1):
        try:
            email = q.safe_email(email)
        except ValueError:
            log.warning("dropping invalid multi-org email %r", email)
        else:
            emails.append(email)

    sessions: list[dict] = []
    limit_start = start - dt.timedelta(minutes=agg.LIMIT_WINDOW_MINUTES)
    session_emails = sorted({raw for email in emails for raw in raw_emails_by_email[email]})
    for offset in range(0, len(session_emails), q.EMAIL_BATCH):
        batch = session_emails[offset:offset + q.EMAIL_BATCH]
        sessions.extend(run(q.q_org_sessions(batch)))
        sessions.extend(run(cq.q_cowork_org_sessions(batch)))
    errors = run(q.q_org_limit_errors(), limit_start)
    return agg.detect_org_switches(day, sessions, errors)


JOBS: list[str] = list(_build_jobs(None, dt.date(1970, 1, 1), None))  # type: ignore[arg-type]

_COMPLETION_EXCLUDED: set[str] = {
    "cowork_users",
    "cowork_models",
    "cowork_tools",
    "cowork_hooks",
    "cowork_plugins",
    "cowork_mcp",
    "cowork_mcp_tools",
    "tools",
    "user_tools",
    "user_commands",
    "cowork_user_tools",
    "cowork_user_hooks",
    "cowork_user_mcp",
    "model_consistency",
    "mcp_users",
    "org_usage",
    "org_switches",
    "pull_requests",
    "session_breakdown",
    "subagents",
}
assert _COMPLETION_EXCLUDED <= set(JOBS), (  # noqa: S101 — structural drift guard
    f"_COMPLETION_EXCLUDED names unknown jobs: {_COMPLETION_EXCLUDED - set(JOBS)}"
)
_COMPLETION_JOBS = [j for j in JOBS if j not in _COMPLETION_EXCLUDED]


def rollup_date(
    db: Session,
    client: QueryClient,
    day: dt.date,
    only: list[str] | None = None,
    allow_empty: bool = False,
    refused: dict[dt.date, list[str]] | None = None,
) -> dict[str, int]:
    """Roll up one day.

    `only` narrows execution to the named jobs, so repairing a partial failure
    costs a proportional number of Coralogix queries instead of the full ~35
    the table issues. None (the default) runs every job.

    A job that keeps stored rows is left out of the result. Where its run was
    already `completed`, that record stays as it is and the job is added to
    `refused`, since no `failed` record will name it.
    """
    counts: dict[str, int] = {}
    jobs = _build_jobs(db, day, client, allow_empty)
    assert set(jobs) == set(JOBS), (  # noqa: S101 — structural drift guard, cheap & intentional
        f"job table ({set(jobs)}) changed shape vs JOBS ({set(JOBS)}) between calls"
    )
    if only is not None:
        jobs = {name: fn for name, fn in jobs.items() if name in set(only)}
    for job, fn in jobs.items():
        try:
            n = fn()
            _record_run(db, day, job, "completed", n)
            counts[job] = n
            db.commit()
        except StoredRowsKept as exc:
            db.rollback()
            log.error("rollup job %s for %s: %s", job, day, exc)
            previous = db.scalar(
                select(RollupRun.status).where(RollupRun.run_date == day, RollupRun.job == job)
            )
            if previous != "completed":
                _record_run(db, day, job, "failed", 0, str(exc))
            elif refused is not None:
                refused.setdefault(day, []).append(job)
            db.commit()
        except Exception as exc:  # noqa: BLE001 — one job must not kill the night
            db.rollback()
            log.exception("rollup job %s failed for %s", job, day)
            _record_run(db, day, job, "failed", 0, str(exc))
            db.commit()
    return counts


def completed_days(db: Session) -> set[dt.date]:
    """Days for which every job in _COMPLETION_JOBS has a `completed` rollup_runs record.

    Uses _COMPLETION_JOBS (JOBS minus _COMPLETION_EXCLUDED) rather than JOBS
    itself -- see the comment on _COMPLETION_JOBS for why.
    """
    rows = db.execute(select(RollupRun.run_date, RollupRun.job, RollupRun.status)).all()
    by_day: dict[dt.date, set[str]] = {}
    for run_date, job, status in rows:
        if status == "completed":
            by_day.setdefault(run_date, set()).add(job)
    return {d for d, jobs in by_day.items() if jobs >= set(_COMPLETION_JOBS)}


BREAKDOWN_JOB = "session_breakdown"


def _breakdown_days_to_retry(db: Session, days: int) -> set[dt.date]:
    """Days in the last `days` whose session_breakdown run is `failed` or missing."""
    today = utc_today()
    window = [today - dt.timedelta(days=o) for o in range(days, 0, -1)]
    completed = set(
        db.execute(
            select(RollupRun.run_date).where(
                RollupRun.job == BREAKDOWN_JOB,
                RollupRun.status == "completed",
                RollupRun.run_date.in_(window),
            )
        ).scalars()
    )
    return set(window) - completed


def backfill(
    db: Session,
    client: QueryClient,
    days: int,
    inter_day_delay_seconds: float | None = None,
    force: bool = False,
    only: list[str] | None = None,
    allow_empty: bool = False,
    refused: dict[dt.date, list[str]] | None = None,
) -> list[dt.date]:
    """Roll up the last `days` days, skipping ones already fully completed.

    Paces itself between consecutive days it actually rolls up: each day
    issues ~33 DataPrime queries (18 jobs, but several jobs issue more than
    one query each -- see _build_jobs), and running a multi-day backfill
    back-to-back reliably trips Coralogix's rate limit even with per-query
    retry, just slowing the whole backfill down to backoff speed instead.
    `None` (the default) reads the delay from Settings so ops can tune it
    without a code change; pass 0 (as tests do) to disable pacing entirely.

    The delay only ever runs *between* two days this call actually rolled up
    -- never before the first, never after the last, and never for a day that
    was skipped because it was already completed -- so a fully-completed
    backfill (the common re-run case) issues zero sleeps.

    `force=True` ignores the completed-day skip entirely (every day in range
    is re-rolled), which is how an operator re-populates cowork_* history for
    a day _COMPLETION_JOBS already considers complete -- see the comment on
    _COMPLETION_JOBS. Off by default so the nightly CronJob's normal skip
    behavior is unchanged.

    Returns the list of days this call actually rolled up (in chronological
    order), so callers can scope a post-hoc failure check to exactly the days
    this run touched, rather than the whole `days`-sized range -- a day that
    was skipped may have stale `failed` rollup_runs rows from a previous run
    that this call never revisited.

    `only` is passed straight through to each `rollup_date` call, narrowing
    every day in range to the named jobs. None (the default) runs every job.
    `refused` collects the jobs `rollup_date` reports that way.
    """
    delay = get_settings().rollup_backfill_delay_seconds if inter_day_delay_seconds is None \
        else inter_day_delay_seconds
    done = set() if force else completed_days(db)
    retry_breakdown = (
        _breakdown_days_to_retry(db, days) if not force and only is None else set()
    )
    today = utc_today()
    rolled_up: list[dt.date] = []
    queried = False
    for offset in range(days, 0, -1):
        day = today - dt.timedelta(days=offset)
        if day in done and day not in retry_breakdown:
            continue
        if queried and delay:
            _sleep(delay)
        queried = True
        if day in done:
            log.info("retrying session_breakdown for %s", day)
            rollup_date(db, client, day, only=[BREAKDOWN_JOB], allow_empty=allow_empty)
            continue
        log.info("rolling up %s", day)
        rollup_date(db, client, day, only=only, allow_empty=allow_empty, refused=refused)
        rolled_up.append(day)
    return rolled_up


def rerun_jobs(
    db: Session,
    client: QueryClient,
    jobs_by_day: dict[dt.date, list[str]],
    allow_empty: bool = False,
) -> dict[dt.date, list[str]]:
    """Run just the named jobs of each day, oldest first, paced like `backfill`.

    Returns the jobs that failed again, by day.
    """
    delay = get_settings().rollup_backfill_delay_seconds
    failed: dict[dt.date, list[str]] = {}
    for i, (day, jobs) in enumerate(sorted(jobs_by_day.items())):
        if i and delay:
            _sleep(delay)
        log.info("re-running %s for %s", ", ".join(jobs), day)
        counts = rollup_date(db, client, day, only=jobs, allow_empty=allow_empty)
        print(day, counts)
        if missed := sorted(set(jobs) - set(counts)):
            failed[day] = missed
    return failed


def failed_jobs_on_days(db: Session, days: list[dt.date]) -> dict[dt.date, list[str]]:
    """Jobs recorded as `failed` (any job, cowork included) for the given days.

    Deliberately NOT filtered through _COMPLETION_JOBS: that set exists to
    decide which days backfill *skips* re-rolling, not to decide which
    failures are worth reporting. A day whose CLI jobs all completed but
    whose cowork jobs failed is a legitimate operational failure -- it must
    surface in the CLI's exit code even though completed_days() (correctly)
    still treats the day as done for skip purposes.
    """
    if not days:
        return {}
    rows = db.execute(
        select(RollupRun.run_date, RollupRun.job).where(
            RollupRun.run_date.in_(days), RollupRun.status == "failed"
        )
    ).all()
    out: dict[dt.date, list[str]] = {}
    for run_date, job in rows:
        out.setdefault(run_date, []).append(job)
    return out
