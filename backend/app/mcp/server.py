import contextlib
import datetime as dt
import functools
import logging
import re
import uuid
from collections.abc import Awaitable, Callable, Iterator
from typing import cast

import anyio
from cryptography.fernet import Fernet
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import AnyHttpUrl
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from app.api.deps import get_client, upper_bound
from app.auth import STATIC_CLIENT_ID, StaticTokenVerifier
from app.config import Settings, get_settings
from app.coralogix.client import DataPrimeClient
from app.db import get_engine
from app.mcp.dataprime import (
    QueryRejected,
    effective_max_rows,
    effective_max_window_days,
    resolve_window,
    scrub_forbidden_fields,
    validate_dataprime_query,
)
from app.mcp.oauth.provider import CALLBACK_PATH, MCP_SCOPE, DashboardOAuthProvider
from app.mcp.oauth.upstream import OIDCUpstream
from app.middleware import REDACT_KEY_PATTERN, redact_cost_keys
from app.services import analytics as analytics_svc
from app.services import extra_usage as extra_usage_svc
from app.services import findings as findings_svc
from app.services import multi_seat as multi_seat_svc
from app.services import pull_requests as pull_requests_svc
from app.services import seats as seats_svc
from app.services import sessions as sessions_svc
from app.services import subagents as subagents_svc
from app.services import tickets as tickets_svc
from app.services import usage as usage_svc
from app.services import users as users_svc
from app.viewer import admin_email_set

_client_factory: Callable[[], DataPrimeClient] = get_client


def _default_upstream_factory(settings: Settings) -> OIDCUpstream:
    return OIDCUpstream(
        issuer=settings.oidc_issuer_url,
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret,
    )


_upstream_factory: Callable[[Settings], OIDCUpstream] = _default_upstream_factory

log = logging.getLogger(__name__)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Tool bodies block (database, HTTP, retry sleeps), so they run on worker threads.
# Their own limit, below the database pool (15 connections), leaves threads and
# connections for the web app. Further calls wait for a free slot.
_TOOL_THREADS = anyio.CapacityLimiter(8)


def _caller_is_admin() -> bool:
    token = get_access_token()
    if token is None:
        return False
    if token.client_id == STATIC_CLIENT_ID:
        return True
    subject = token.subject
    if subject is None:
        return False
    return bool(subject) and subject.strip().lower() in admin_email_set()


class ToolInputError(ValueError):
    """A deliberately-raised, safe-to-disclose tool input/validation error.

    Every tool body raises THIS (never a bare `ValueError`) for its expected
    failure modes -- a malformed date, an inverted range, an out-of-bounds
    limit, an unknown user. `_guard_unexpected_errors` passes their message on
    to the client and replaces that of anything else (an `OperationalError`
    from a dead DB, a `KeyError`, ...) into a generic message.

    Subclassing `ValueError` rather than inventing an unrelated exception
    type keeps every existing `pytest.raises(ToolError, match=...)` test
    passing unchanged (they match on message text, not exception type) while
    making the allowlist ours -- a bare `ValueError` can be raised by
    anything up the call stack (pydantic's `ValidationError` is one, and so
    are assorted SQLAlchemy/stdlib coercions), and none of those are
    guaranteed to be safe to disclose.
    """


def _parse_range(from_date: str, to_date: str) -> tuple[dt.date, dt.date]:
    """Restate the two invariants `DateRange` enforces for HTTP.

    Tools run outside the request cycle, so they never go through
    `app.api.deps.DateRange` -- these are the same two checks, done by hand:
    reject an unparsable date (naming the offending value) and an inverted
    range, then clamp `to_date` so a future-dated row can never be swept in.

    Dates are matched against a strict `YYYY-MM-DD` regex before being handed
    to `dt.date.fromisoformat`: on 3.11+, `fromisoformat` also accepts ISO
    basic format ("20260730") and ISO week dates ("2026-W30-1"), neither of
    which the REST `DateRange`/pydantic date parsing accepts (that path
    422s them). Every tool docstring promises "YYYY-MM-DD"; without the
    regex gate that promise is false and the two surfaces silently diverge
    on what counts as a valid date.
    """
    if not (_DATE_RE.match(from_date) and _DATE_RE.match(to_date)):
        raise ToolInputError(
            f"dates must be YYYY-MM-DD; got from_date={from_date!r} to_date={to_date!r}"
        )
    try:
        since = dt.date.fromisoformat(from_date)
        until = dt.date.fromisoformat(to_date)
    except ValueError as exc:
        raise ToolInputError(
            f"dates must be YYYY-MM-DD; got from_date={from_date!r} to_date={to_date!r}"
        ) from exc
    if since > until:
        raise ToolInputError(f"'from_date' ({from_date}) must not be after 'to_date' ({to_date})")
    return since, upper_bound(until)


def _guard_unexpected_errors[**P, T: dict](
    fn: Callable[P, T],
) -> Callable[P, Awaitable[T]]:
    """Run a tool off the event loop without leaking SQL/schema/host details."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            # The thread inherits this context, including the caller's access token.
            result = await anyio.to_thread.run_sync(
                functools.partial(fn, *args, **kwargs), limiter=_TOOL_THREADS
            )
        except (ToolInputError, QueryRejected) as exc:
            # The SDK only passes on the text of its own ToolError.
            raise ToolError(str(exc)) from exc
        except Exception:
            correlation_id = uuid.uuid4().hex[:12]
            log.exception(
                "mcp tool %s failed unexpectedly [correlation_id=%s]",
                fn.__name__,
                correlation_id,
            )
            raise ToolError(
                "internal error handling this tool call; if this persists, report "
                f"correlation id {correlation_id} to an operator"
            ) from None
        return result if _caller_is_admin() else cast(T, redact_cost_keys(result))

    setattr(wrapper, "_redacts", True)
    return wrapper


@contextlib.contextmanager
def _session() -> Iterator[Session]:
    """Tools run outside the request cycle, so Depends(get_db) is unavailable.

    Mirrors app/db.py::get_db exactly (same sessionmaker args and cleanup),
    reading `get_engine` through this module's imported name. Tests should
    patch `app.mcp.server.get_engine`.
    """
    session = sessionmaker(bind=get_engine(), expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


def build_mcp_server(settings: Settings) -> tuple[MCPServer, OIDCUpstream | None]:
    """One MCPServer per FastAPI app instance (never a module global)."""
    oauth_enabled = settings.mcp_oauth_enabled
    upstream = None
    if oauth_enabled:
        upstream = _upstream_factory(settings)
        provider = DashboardOAuthProvider(
            public_base_url=settings.public_base_url,
            upstream=upstream,
            static=StaticTokenVerifier(settings.mcp_bearer_token, scopes=[MCP_SCOPE]),
            fernet=Fernet(settings.mcp_oauth_encryption_key.encode()),
            session_factory=_session,
        )
        auth = AuthSettings(
            issuer_url=AnyHttpUrl(settings.public_base_url),
            resource_server_url=AnyHttpUrl(f"{settings.public_base_url}/mcp"),
            required_scopes=[MCP_SCOPE],
            client_registration_options=ClientRegistrationOptions(
                enabled=True, valid_scopes=[MCP_SCOPE], default_scopes=[MCP_SCOPE]
            ),
            revocation_options=RevocationOptions(enabled=True),
        )
    else:
        token_verifier = StaticTokenVerifier(settings.mcp_bearer_token)
        auth = AuthSettings(
            issuer_url=AnyHttpUrl(settings.public_base_url),
            required_scopes=[],
            resource_server_url=AnyHttpUrl(f"{settings.public_base_url}/mcp"),
        )

    server = MCPServer(
        name="AgentLens",
        instructions=(
            "Query Claude Code fleet telemetry: usage and cost, per-user "
            "activity, sessions, skills, repos, seat adoption and "
            "shared-budget extra usage, and computed findings."
        ),
        **(
            {"auth_server_provider": provider}
            if oauth_enabled
            else {"token_verifier": token_verifier}
        ),
        auth=auth,
    )

    if oauth_enabled:

        @server.custom_route(CALLBACK_PATH, methods=["GET"])
        async def oauth_callback(request: Request) -> Response:
            result = await provider.complete_login(
                state=request.query_params.get("state"),
                code=request.query_params.get("code"),
                error=request.query_params.get("error"),
            )
            if result is None:
                return HTMLResponse(
                    "Login link expired or invalid. Start again from Claude Code.", 400
                )
            return RedirectResponse(result, 302)

    @server.tool()
    @_guard_unexpected_errors
    def query_usage(from_date: str, to_date: str, group_by: str = "model") -> dict:
        """Daily cost and token usage, grouped by model or by user.

        Dates are YYYY-MM-DD (inclusive). `group_by` is "model" or "user".
        Returns {"series": [{date, key, cost_usd, input_tokens, output_tokens,
        cache_read_tokens, cache_creation_tokens}]}. cost_usd is in US
        dollars; token counts are raw counts.
        """
        since, until = _parse_range(from_date, to_date)
        if group_by not in {"model", "user"}:
            raise ToolInputError(f"group_by must be 'model' or 'user'; got {group_by!r}")
        with _session() as db:
            return usage_svc.usage_series(db, since=since, until=until, group_by=group_by)

    @server.tool()
    @_guard_unexpected_errors
    def get_user_activity(email: str, from_date: str, to_date: str) -> dict:
        """Per-user activity totals, daily breakdown, top repos, skills and impact.

        Dates are YYYY-MM-DD (inclusive). Returns {"totals": {...cost_usd in
        US dollars...}, "daily": [...], "repos": [...], "skills": [...],
        "impact": {..."active_user_seconds" is seconds...}}. Raises if the
        user has no activity in range (a tool has no HTTP 404).
        """
        since, until = _parse_range(from_date, to_date)
        with _session() as db:
            result = users_svc.user_detail(db, email, since=since, until=until)
        if result is None:
            raise ToolInputError(f"no activity for {email} in range")
        return result

    @server.tool()
    @_guard_unexpected_errors
    def list_sessions(
        from_date: str,
        to_date: str,
        user: str | None = None,
        repo: str | None = None,
        limit: int = 100,
    ) -> dict:
        """List historical Claude Code sessions in a date range.

        Dates are YYYY-MM-DD (inclusive). Optionally filter by `user` (email)
        or `repo`. `limit` is 1-1000 (default 100). Returns {"sessions":
        [{..., "cost_usd" in US dollars, ...}], "total_tokens": ...,
        "total_sessions": ...}.
        `total_tokens` is `input_tokens + output_tokens` summed over the FULL
        filtered range (same `user`/`repo`/date filters as `sessions`), not
        just the returned (possibly `limit`-capped) page. `total_sessions` is
        likewise a COUNT over that same full filtered range, not
        `len(sessions)`.
        """
        since, until = _parse_range(from_date, to_date)
        if not (1 <= limit <= 1000):
            raise ToolInputError(f"limit must be between 1 and 1000; got {limit!r}")
        with _session() as db:
            return sessions_svc.list_sessions(
                db, since=since, until=until, user=user, repo=repo, limit=limit
            )

    @server.tool()
    @_guard_unexpected_errors
    def top_skills(from_date: str, to_date: str) -> dict:
        """Skill (slash-command/tool) invocation counts in a date range.

        Dates are YYYY-MM-DD (inclusive). Returns {"skills": [{skill_name,
        invocations, ..., tokens, cost_usd}]}. tokens/cost_usd are
        TURN-ATTRIBUTED APPROXIMATIONS: the full tokens/cost of every
        prompt-turn the skill ran in, so a turn running several skills
        credits each of them in full.
        """
        since, until = _parse_range(from_date, to_date)
        with _session() as db:
            return analytics_svc.skills(db, since=since, until=until)

    @server.tool()
    @_guard_unexpected_errors
    def top_repos(from_date: str, to_date: str) -> dict:
        """Per-repo session, read and edit counts in a date range.

        Dates are YYYY-MM-DD (inclusive). Returns {"repos": [{repo, sessions,
        users, reads, edits}]}. Repo activity carries no direct cost_usd
        field; cost is not fabricated here.
        """
        since, until = _parse_range(from_date, to_date)
        with _session() as db:
            return analytics_svc.repos(db, since=since, until=until)

    @server.tool()
    @_guard_unexpected_errors
    def seat_adoption(days: int = 30, month: str | None = None) -> dict:
        """Seat adoption summary: total/active/inactive seats and adoption rate,
        covering both the CLI and Claude Desktop.

        `days` is the lookback window ending today (1-730, default 30), used
        when `month` is not given. `month` ("YYYY-MM") is a mutually exclusive
        alternative: the current month uses today's live roster, a past month
        reconstructs the roster (who held a seat, at what tier, on which
        teams) from upload history as of that month's end -- an org with no
        upload before then is absent. Raises for a malformed or future month.

        Returns {"summary": {..., "adoption_rate": a 0-1 fraction,
        "active_cli_only", "active_desktop_only", "active_both"}, "members":
        [{..., "cost_usd" in US dollars (SUM of CLI + Desktop spend),
        "sessions" (CLI-only, NOT Desktop), "source": one of
        "cli"/"desktop"/"both"/"none", ...}], "roster_as_of": the naive-UTC
        ISO cutoff used to reconstruct a past month's roster, or null for the
        live roster, "roster_sources": [{"org_name", "uploaded_at"}] for the
        upload batch selected per org, or null for the live roster}.
        """
        if not _caller_is_admin():
            raise ToolInputError("seat_adoption is admin-only")
        if month is not None:
            try:
                since, until, roster_as_of = seats_svc.month_range(month)
            except ValueError as exc:
                raise ToolInputError(str(exc)) from exc
            with _session() as db:
                return seats_svc.seat_adoption(
                    db, since=since, until=until, roster_as_of=roster_as_of
                )
        if not (1 <= days <= 730):
            raise ToolInputError(f"days must be between 1 and 730; got {days!r}")
        until = upper_bound()
        since = until - dt.timedelta(days=days)
        with _session() as db:
            return seats_svc.seat_adoption(db, since=since, until=until)

    @server.tool()
    @_guard_unexpected_errors
    def multi_seat_report(
        idle_days: int | None = None, low_share_pct: float | None = None
    ) -> dict:
        """Report multi-seat usage and removable second seats.

        Optional idle-days and low-share thresholds override configured defaults.
        """
        if not _caller_is_admin():
            raise ToolInputError("multi_seat_report is admin-only")
        try:
            with _session() as db:
                return multi_seat_svc.multi_seat_report(
                    db, dt.datetime.now(dt.UTC).date(),
                    idle_days if idle_days is not None else settings.multi_seat_idle_days,
                    low_share_pct
                    if low_share_pct is not None
                    else settings.multi_seat_low_share_pct,
                )
        except ValueError as exc:
            raise ToolInputError(str(exc)) from exc

    @server.tool()
    @_guard_unexpected_errors
    def extra_usage_report(
        days: int | None = None, org: str | None = None, month: str | None = None
    ) -> dict:
        """Per-user shared-budget overage ("extra usage") for one snapshot
        window or one calendar month.

        `days` selects which snapshot export to read -- it must be exactly
        30, 60 or 90 (default 30 when neither `days` nor `month` is given).
        These are not a lookback like the other tools' `days`; each is a
        distinct Anthropic Console export and no other window exists.
        Optional `org` filters to one team plan by name (case-insensitive).

        Every column, `spend_usd` included, covers the window's dates. For
        one calendar month pass `month` ("YYYY-MM") INSTEAD of `days` --
        passing both is rejected, it is never a silent override. The month
        result is read per team from the latest export covering exactly that
        month; a team without one is absent. It adds "month", "is_partial"
        (the month is still running) and per team "spend_usd", "spenders",
        "data_until" (last day the export reaches), "complete" (fetched after
        the month ended -- an export taken on the last day misses the rest of
        that day; permanently false for a month sourced from a 30-day window
        synced on its last day, e.g. September 2026, so it is not "still
        loading"), and "budget_used_usd" (claude.ai's own month total for the
        team, a cross-check). Window-sourced months are proven; a month
        upload fetched after the month ended assumes `end_date` limits spend,
        which is not yet verified.

        Returns {"summary": {"total_spend_usd" in US dollars, "spenders",
        "members", "premium_spend_usd", "standard_spend_usd", "top_spender"},
        "teams": [{org_name, uploaded_at, row_count} -- upload freshness per
        team plan, plus "cost_window" -- the date range
        api_cost_usd is summed over], "members": [{..., "spend_usd",
        "api_cost_usd", "total_cost_usd" in US dollars, ...}]}.

        Each member row carries two cost fields alongside `spend_usd`:
        `api_cost_usd` is that person's Coralogix-rollup cost over the SAME
        dates the CSV covers (the team's `cost_window`: `uploaded_at -
        window_days + 1` through `uploaded_at`, inclusive -- anchored to the
        upload, NOT a lookback from today), and `total_cost_usd` is
        `spend_usd + (api_cost_usd or 0)`. `api_cost_usd` is null -- not 0.0
        -- when the user has no telemetry in that range at all; absent is not
        the same as "spent nothing".

        DO NOT SUM `api_cost_usd` OR `total_cost_usd` ACROSS MEMBER ROWS. A
        person on several team plans appears once PER TEAM, and every one of
        their rows repeats their FULL api cost (cost is keyed by email, not
        by team), so any such total double-counts them. Only `spend_usd` is
        safe to aggregate; use `summary.total_spend_usd` for the fleet-wide
        overage figure.
        """
        if not _caller_is_admin():
            raise ToolInputError("extra_usage_report is admin-only")
        if days is not None and month is not None:
            raise ToolInputError("pass either days or month, not both")
        if month is not None:
            try:
                start = extra_usage_svc.parse_month(month)
            except ValueError as exc:
                raise ToolInputError(str(exc)) from exc
            with _session() as db:
                return extra_usage_svc.monthly_report(db, month=start, org_name=org)
        days = 30 if days is None else days
        if days not in extra_usage_svc.WINDOWS:
            raise ToolInputError(f"days must be one of {extra_usage_svc.WINDOWS}; got {days!r}")
        with _session() as db:
            return extra_usage_svc.extra_usage_report(db, window_days=days, org_name=org)

    @server.tool()
    @_guard_unexpected_errors
    def extra_usage_months() -> dict:
        """Every calendar month with extra-usage data, oldest first.

        Returns {"months": [{"month": "YYYY-MM", "is_partial",
        "total_spend_usd" in US dollars, "teams": [{org_name, spend_usd,
        spenders, data_until, complete, budget_used_usd, budget_as_of}]}]}. A month is
        listed for a team only when an export covers exactly that month.
        `complete` is permanently false for a month sourced from a 30-day
        window synced on its last day (data_until is the sync day). Month
        uploads fetched after the month ended assume `end_date` limits spend,
        which is not yet verified; window-sourced months are proven.
        Per-person detail for one month: `extra_usage_report(month=...)`.
        """
        if not _caller_is_admin():
            raise ToolInputError("extra_usage_months is admin-only")
        with _session() as db:
            return extra_usage_svc.months_overview(db)

    @server.tool()
    @_guard_unexpected_errors
    def get_findings(from_date: str, to_date: str) -> dict:
        """Computed findings: problems detected in the fleet telemetry.

        Dates are YYYY-MM-DD (inclusive). Runs the same stateless rules
        engine as the dashboard's Findings page: unused/declining/failing/
        slow skills, MCP servers failing to connect or whose tools fail
        (CLI and Desktop), user cost spikes, poor cache ratios, expensive
        sessions, users going idle, API error spikes, high edit-reject
        rates and Desktop hooks raising blocking errors. Every rule
        compares the window against the EQUAL-LENGTH previous window.
        Returns {"findings": [{id, rule, category, severity, title,
        detail, evidence, entity}], "summary": {"high", "medium", "low"}}
        ranked most-severe first; an empty findings list means all clear.
        Cost figures that appear in findings (evidence "cost_usd" fields and
        $-formatted titles/details, e.g. user_cost_spike, poor_cache_ratio,
        expensive_session) are in US dollars.
        """
        since, until = _parse_range(from_date, to_date)
        with _session() as db:
            payload = findings_svc.compute_findings(db, since=since, until=until)
        return payload if _caller_is_admin() else findings_svc.withhold_cost_findings(payload)

    @server.tool()
    @_guard_unexpected_errors
    def list_pull_requests(
        from_date: str,
        to_date: str,
        user: str | None = None,
        repo: str | None = None,
    ) -> dict:
        """Pull requests Claude Code opened, and what they cost.

        Dates are YYYY-MM-DD (inclusive, by the PR's creation time).
        Optionally filter by `user` (email) or `repo` (owner/name). Returns
        {"pull_requests": [{pr_url, repo, number, title, head_branch,
        base_branch, created_at, user_email, github_login, sessions,
        "cost_usd" in US dollars, input_tokens, output_tokens, prompts,
        tool_calls, active_user_seconds, active_cli_seconds, first_session_at,
        last_session_at (earliest and latest session start, null with no
        sessions), models: [{model, requests, cost_usd}]}], "summary": {prs,
        sessions, cost_usd, median_cost_usd}, "top_by_cost": [the 5 most
        expensive PRs], "tracking_since"}. A PR's cost is the full cost of the sessions
        behind it (the creating session plus same-user, same-repo sessions on
        the PR's branch within 30 days either side), so two PRs sharing a
        session each show it; summary.cost_usd counts every session once.
        Rows are newest first. `top_by_cost` is only returned to admins. No
        merged/open/closed state is tracked. `tracking_since` is when the
        first PR was recorded: earlier PRs are not in the data.
        """
        since, until = _parse_range(from_date, to_date)
        try:
            with _session() as db:
                payload = pull_requests_svc.list_prs(
                    db, since=since, until=until, user=user, repo=repo
                )
        except ValueError as exc:
            raise ToolInputError(str(exc)) from exc
        if not _caller_is_admin():
            payload.pop("top_by_cost", None)
        return payload

    @server.tool()
    @_guard_unexpected_errors
    def list_tickets(
        from_date: str,
        to_date: str,
        user: str | None = None,
        repo: str | None = None,
        sort: str = "cost_usd",
        limit: int = 100,
    ) -> dict:
        """Jira tickets worked on with Claude Code, and what they cost.

        A ticket is a Jira key (e.g. DEMO-123) found in a PR title or branch, or
        in the branch of a session. Dates are YYYY-MM-DD (inclusive): a ticket
        is listed when a session started or a PR was created in that range.
        Optionally filter by `user` (email) or `repo` (owner/name). `sort` is
        "cost_usd" (dearest first; admins only, other callers get
        "last_activity_at") or "last_activity_at" (most recent first). `limit`
        is 1-1000 (default 100). Returns {"tickets": [{key, title, pr_count,
        session_count, people (emails), repos, "cost_usd" in US dollars,
        input_tokens, output_tokens, prompts, active_user_seconds,
        active_cli_seconds, last_activity_at}], "summary": {tickets, sessions,
        pr_count, "cost_usd" in US dollars, median_cost_usd, sessions_in_range,
        sessions_without_ticket}}. Each session counts once per ticket row even
        when several of the ticket's PRs share it, and once in summary.cost_usd
        even when it belongs to several tickets. Only sessions started and PRs
        created inside the range are counted. Dollar fields are admin-only.
        """
        since, until = _parse_range(from_date, to_date)
        if not (1 <= limit <= 1000):
            raise ToolInputError(f"limit must be between 1 and 1000; got {limit!r}")
        if not _caller_is_admin() and REDACT_KEY_PATTERN.search(sort):
            sort = "last_activity_at"
        try:
            with _session() as db:
                return tickets_svc.list_tickets(
                    db, since=since, until=until, user=user, repo=repo, sort=sort, limit=limit
                )
        except ValueError as exc:
            raise ToolInputError(str(exc)) from exc

    @server.tool()
    @_guard_unexpected_errors
    def get_ticket(key: str) -> dict:
        """One Jira ticket in full: its PRs, sessions, people and cost.

        `key` is a Jira key such as DEMO-123 (case-insensitive). Returns {key,
        title, jira_url (null when no Jira base URL is configured), repos,
        people (emails), first_session_at, last_activity_at, pr_count,
        session_count, sessions_total, "cost_usd" in US dollars, input_tokens,
        output_tokens, prompts, tool_calls, api_errors, active_user_seconds,
        active_cli_seconds, "pr_page_cost_sum_usd" in US dollars (the sum of
        the PR rows' cost, which counts a shared session once per PR),
        shared_session_count (sessions behind two or more of the ticket's PRs),
        models: [{model, requests, cost_usd}], pull_requests: [{pr_url, repo,
        number, title, head_branch, created_at, user_email, session_count,
        cost_usd}], sessions: [{session_id, user_email, repo, branch,
        started_at, ended_at, model, cost_usd, prompts, tool_calls, api_errors,
        active_user_seconds, active_cli_seconds, pr_urls}] (capped at 500)}.
        Each session counts once in cost_usd and every other total, even when
        two of the ticket's PRs share it. Dollar fields are admin-only.
        """
        try:
            with _session() as db:
                result = tickets_svc.ticket_detail(db, key)
        except ValueError as exc:
            raise ToolInputError(str(exc)) from exc
        if result is None:
            raise ToolInputError(f"unknown ticket {key.strip().upper()}")
        return result

    @server.tool()
    @_guard_unexpected_errors
    def get_subagents(
        from_date: str,
        to_date: str,
        subagent_type: str | None = None,
        email: str | None = None,
    ) -> dict:
        """Subagent usage: who launches which subagent types, for how long, on which models.

        Dates are YYYY-MM-DD (inclusive). With neither filter, returns the
        overview {"kpis": {launches, completed, active_users,
        pct_of_active_users (0-100), sessions_with_subagents, avg_duration_s,
        estimated_share_of_requests (0-1), subagent_share_of_requests (0-1),
        model_mix_scope}, "trend": [{date, launches, completed}], "by_type":
        [{type, kind builtin|custom|plugin|unknown, launches, users, sessions,
        avg_duration_s, total_duration_s, top_models}], "by_user", "by_repo",
        "model_mix": [{subagent_type, model, requests, "cost_usd" in US
        dollars, share, attribution}]}. Pass `subagent_type` OR `email` (not
        both) for that type's or user's drill-down. Model attribution is
        "exact" when the API request carried the subagent id, "estimated"
        when inferred from subagent start/stop time windows (pseudo types
        "(main loop)", "(ambiguous)", "(unknown)" are inferred, never proven).
        Raises if the type or user has no activity in range.
        """
        since, until = _parse_range(from_date, to_date)
        if subagent_type is not None and email is not None:
            raise ToolInputError("pass either subagent_type or email, not both")
        try:
            with _session() as db:
                if subagent_type is not None:
                    return subagents_svc.subagent_type_detail(
                        db, subagent_type, since=since, until=until
                    )
                if email is not None:
                    return subagents_svc.subagent_user_detail(
                        db, email, since=since, until=until
                    )
                return subagents_svc.subagent_overview(db, since=since, until=until)
        except LookupError as exc:
            raise ToolInputError(str(exc)) from exc

    @server.tool()
    @_guard_unexpected_errors
    def run_dataprime_query(
        query: str, from_date: str | None = None, to_date: str | None = None
    ) -> dict:
        """Run a read-only, ad-hoc DataPrime query against Coralogix.

        Guarded: the query must be a `source spans|logs` pipeline whose every
        stage verb is on a fixed allowlist; comments, non-ASCII characters
        and oversized queries are rejected. Results are hard-capped at 5000
        rows and the time window at 90 days (default 7 days when no dates
        are given), or smaller if an operator has tightened
        dataprime_max_rows/dataprime_max_window_days in Settings. Dates are
        YYYY-MM-DD. `tier` is always forced to TIER_ARCHIVE and is never
        taken from the caller. Returns {"rows": [...], "row_count": int,
        "truncated": bool} -- "truncated" means the row cap was hit and more
        rows may exist beyond it.

        PREFER the purpose-built tools (query_usage, get_user_activity,
        list_sessions, top_skills, top_repos, seat_adoption,
        extra_usage_report, get_findings) whenever they can answer the
        question -- this tool exists only for questions they cannot answer.

        The Coralogix client is resolved through the module-level
        `app.mcp.server._client_factory` seam (defaults to
        `app.api.deps.get_client`), so tests can substitute a spy/stub client
        by reassigning that name without touching real credentials.
        """
        if not _caller_is_admin():
            raise ToolInputError(
                "run_dataprime_query is admin-only: a free-form query can rename "
                "cost columns past redaction"
            )
        validated = validate_dataprime_query(query)
        settings = get_settings()
        max_rows = effective_max_rows(settings)
        max_window_days = effective_max_window_days(settings)
        start, end = resolve_window(
            from_date, to_date, dt.datetime.now(dt.UTC), max_window_days=max_window_days
        )
        token = get_access_token()
        subject = token.subject if token else "unknown"
        log.info(
            "run_dataprime_query by subject=%s window=%s..%s",
            subject,
            start.isoformat(),
            end.isoformat(),
        )
        rows = cast(
            list,
            scrub_forbidden_fields(
                _client_factory().query(validated, start, end, tier="TIER_ARCHIVE", limit=max_rows)
            ),
        )
        log.info("run_dataprime_query by subject=%s returned %d rows", subject, len(rows))
        return {"rows": rows, "row_count": len(rows), "truncated": len(rows) >= max_rows}

    return server, upstream
