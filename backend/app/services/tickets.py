"""Ticket detail: one Jira ticket's PRs and sessions, each session counted once."""

import datetime as dt
import statistics
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import ClaudePullRequest, SessionSummary
from app.services.pull_requests import (
    SESSION_FIELDS,
    SESSION_WINDOW,
    SessionRow,
    aggregate_models,
    behind_many,
    iso,
    load_activity,
    load_models,
    session_cost,
    started_key,
)
from app.services.ticket_keys import (
    extract_keys,
    jira_url,
    normalise_key,
    pr_keys,
    project_allowlist,
    strip_title_keys,
)

SESSION_ROW_CAP = 500
_LIST_SORTS = ("cost_usd", "last_activity_at")


def _pr_keys(pr: ClaudePullRequest, allow: frozenset[str] | None) -> set[str]:
    return pr_keys(pr.title, pr.head_branch, allow=allow)


def _ticket_title(
    prs: Sequence[ClaudePullRequest],
    sessions: Sequence[SessionRow],
    allow: frozenset[str] | None,
) -> str:
    """First PR's title with its keys stripped, else the first session's branch.

    `prs` ordered by (created_at, pr_url); `sessions` by `started_key`.
    """
    if prs:
        return strip_title_keys(prs[0].title, allow=allow)
    return sessions[0].branch if sessions else ""


def _people_repos(
    sessions: Sequence[SessionRow], prs: Sequence[ClaudePullRequest]
) -> tuple[list[str], list[str]]:
    """Sorted lower-cased people and repos (first-seen spelling), over sessions and PRs."""
    repos: dict[str, str] = {}
    for name in [s.repo for s in sessions] + [pr.repo for pr in prs]:
        if name:
            repos.setdefault(name.lower(), name)
    people = {
        e.lower() for e in [s.user_email for s in sessions] + [p.user_email for p in prs] if e
    }
    return sorted(people), sorted(repos.values())


def ticket_detail(db: Session, key: str) -> dict | None:
    """One ticket's PRs and sessions; every total counts each session once.

    Raises ValueError on a malformed key. `None` when the key's project is outside
    a configured allowlist, or when no PR or session carries it.
    """
    key = normalise_key(key)
    allow = project_allowlist()
    if allow is not None and key.split("-", 1)[0] not in allow:
        return None
    needle = f"%{key.lower()}%"

    pr_candidates = db.execute(
        select(ClaudePullRequest).where(
            or_(
                func.lower(ClaudePullRequest.title).like(needle),
                func.lower(ClaudePullRequest.head_branch).like(needle),
            )
        )
    ).scalars()
    prs = [pr for pr in pr_candidates if key in _pr_keys(pr, allow)]
    prs.sort(key=lambda p: (p.created_at, p.pr_url))

    branch_candidates = [
        SessionRow(*row)
        for row in db.execute(
            select(*SESSION_FIELDS).where(func.lower(SessionSummary.branch).like(needle))
        )
    ]

    behind = behind_many(db, prs)
    distinct: dict[str, SessionRow] = {}
    for sessions in behind.values():
        for s in sessions:
            distinct.setdefault(s.session_id, s)
    for s in branch_candidates:
        if key in extract_keys(s.branch, kind="branch", allow=allow):
            distinct.setdefault(s.session_id, s)
    if not prs and not distinct:
        return None

    ordered = sorted(distinct.values(), key=started_key)
    ids = [s.session_id for s in ordered]
    models = load_models(db, ids)
    activity = load_activity(db, ids)

    model_rows, total_cost, input_tokens, output_tokens = aggregate_models(ordered, models)

    pr_urls_by_session: dict[str, list[str]] = defaultdict(list)
    pr_rows = []
    pr_page_cost = 0.0
    for pr in prs:
        pr_sessions = behind[pr.pr_url]
        cost = float(sum(session_cost(models, s.session_id) for s in pr_sessions))
        pr_page_cost += cost
        for s in pr_sessions:
            pr_urls_by_session[s.session_id].append(pr.pr_url)
        pr_rows.append(
            {
                "pr_url": pr.pr_url,
                "repo": pr.repo,
                "number": pr.number,
                "title": pr.title,
                "head_branch": pr.head_branch,
                "created_at": pr.created_at.isoformat(),
                "user_email": pr.user_email,
                "session_count": len(pr_sessions),
                "cost_usd": cost,
            }
        )

    def act(sid: str) -> tuple[int, int]:
        a = activity.get(sid)
        return (a.active_user_seconds, a.active_cli_seconds) if a else (0, 0)

    session_rows = [
        {
            "session_id": s.session_id,
            "user_email": s.user_email,
            "repo": s.repo,
            "branch": s.branch,
            "started_at": iso(s.started_at),
            "ended_at": iso(s.ended_at),
            "model": s.model,
            "cost_usd": session_cost(models, s.session_id),
            "prompts": s.prompts,
            "tool_calls": s.tool_calls,
            "api_errors": s.api_errors,
            "active_user_seconds": act(s.session_id)[0],
            "active_cli_seconds": act(s.session_id)[1],
            "pr_urls": pr_urls_by_session.get(s.session_id, []),
        }
        for s in ordered[:SESSION_ROW_CAP]
    ]

    people, repos = _people_repos(ordered, prs)
    started = [s.started_at for s in ordered if s.started_at is not None]
    last_points = [s.ended_at or s.started_at for s in ordered] + [pr.created_at for pr in prs]
    last = max((t for t in last_points if t is not None), default=None)

    return {
        "key": key,
        "title": _ticket_title(prs, ordered, allow),
        "jira_url": jira_url(key),
        "repos": repos,
        "people": people,
        "first_session_at": iso(min(started)) if started else None,
        "last_activity_at": iso(last),
        "pr_count": len(prs),
        "session_count": len(ordered),
        "sessions_total": len(ordered),
        "cost_usd": total_cost,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "prompts": int(sum(s.prompts for s in ordered)),
        "tool_calls": int(sum(s.tool_calls for s in ordered)),
        "api_errors": int(sum(s.api_errors for s in ordered)),
        "active_user_seconds": sum(act(sid)[0] for sid in ids),
        "active_cli_seconds": sum(act(sid)[1] for sid in ids),
        "pr_page_cost_sum_usd": pr_page_cost,
        "shared_session_count": sum(1 for v in pr_urls_by_session.values() if len(v) >= 2),
        "models": model_rows,
        "pull_requests": pr_rows,
        "sessions": session_rows,
    }


def list_tickets(
    db: Session,
    since: dt.date,
    until: dt.date,
    *,
    user: str | None = None,
    repo: str | None = None,
    emails: set[str] | None = None,
    sort: str = "cost_usd",
    limit: int | None = 500,
) -> dict:
    """Tickets with a session started or a PR created in `[since, until]`.

    A session counts for a ticket when its branch carries the key or it is behind
    a PR that does; that PR may be created up to SESSION_WINDOW outside the range.
    Only sessions started and PRs created inside the range are counted. Each
    session counts once in the summary even when it belongs to several tickets.
    `emails` None means no filter; an empty set matches nothing. Raises ValueError
    on a bad `sort`.
    """
    if sort not in _LIST_SORTS:
        raise ValueError(f"sort must be one of {', '.join(_LIST_SORTS)}, got {sort!r}")
    allow = project_allowlist()
    lo = dt.datetime(since.year, since.month, since.day)
    hi = dt.datetime(until.year, until.month, until.day) + dt.timedelta(days=1)
    wanted = {e.lower() for e in emails} if emails is not None else None

    def passes(email: str, repo_name: str) -> bool:
        return (
            (not user or email.lower() == user.lower())
            and (not repo or repo_name.lower() == repo.lower())
            and (wanted is None or email.lower() in wanted)
        )

    member_prs: list[tuple[ClaudePullRequest, set[str]]] = []
    for pr in db.execute(
        select(ClaudePullRequest).where(
            ClaudePullRequest.created_at >= lo - SESSION_WINDOW,
            ClaudePullRequest.created_at < hi + SESSION_WINDOW,
        )
    ).scalars():
        keys = _pr_keys(pr, allow)
        if keys:
            member_prs.append((pr, keys))
    behind = behind_many(db, [pr for pr, _ in member_prs])
    keys_by_session: dict[str, set[str]] = defaultdict(set)
    for pr, keys in member_prs:
        for s in behind[pr.pr_url]:
            keys_by_session[s.session_id] |= keys

    # Every session in the range is counted, but only those with a ticket are kept.
    in_range = 0
    keyed: list[tuple[SessionRow, set[str]]] = []
    stmt = select(*SESSION_FIELDS).where(
        SessionSummary.started_at >= lo, SessionSummary.started_at < hi
    )
    for row in db.execute(stmt.execution_options(yield_per=1000)):
        if not passes(row.user_email, row.repo):
            continue
        in_range += 1
        keys = extract_keys(row.branch, kind="branch", allow=allow)
        keys |= keys_by_session.get(row.session_id, set())
        if keys:
            keyed.append((SessionRow(*row), keys))

    sessions_by_key: dict[str, list[SessionRow]] = defaultdict(list)
    keyed_sessions: dict[str, SessionRow] = {}
    for s, keys in sorted(keyed, key=lambda pair: started_key(pair[0])):
        keyed_sessions[s.session_id] = s
        for k in keys:
            sessions_by_key[k].append(s)

    prs_by_key: dict[str, list[ClaudePullRequest]] = defaultdict(list)
    counted_pr_urls: set[str] = set()
    for pr, keys in sorted(member_prs, key=lambda m: (m[0].created_at, m[0].pr_url)):
        if lo <= pr.created_at < hi and passes(pr.user_email, pr.repo):
            counted_pr_urls.add(pr.pr_url)
            for k in keys:
                prs_by_key[k].append(pr)

    ids = sorted(keyed_sessions)
    models = load_models(db, ids)
    activity = load_activity(db, ids)

    def act(sid: str) -> tuple[int, int]:
        a = activity.get(sid)
        return (a.active_user_seconds, a.active_cli_seconds) if a else (0, 0)

    rows: list[dict] = []
    last_by_key: dict[str, dt.datetime] = {}
    for key in sorted(set(sessions_by_key) | set(prs_by_key)):
        sessions, prs = sessions_by_key.get(key, []), prs_by_key.get(key, [])
        _, cost, input_tokens, output_tokens = aggregate_models(sessions, models)
        people, repos = _people_repos(sessions, prs)
        points = [s.ended_at or s.started_at for s in sessions] + [pr.created_at for pr in prs]
        last = max((t for t in points if t is not None), default=None)
        last_by_key[key] = last or dt.datetime.min
        rows.append(
            {
                "key": key,
                "title": _ticket_title(prs, sessions, allow),
                "pr_count": len(prs),
                "session_count": len(sessions),
                "people": people,
                "repos": repos,
                "cost_usd": cost,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "prompts": int(sum(s.prompts for s in sessions)),
                "active_user_seconds": sum(act(s.session_id)[0] for s in sessions),
                "active_cli_seconds": sum(act(s.session_id)[1] for s in sessions),
                "last_activity_at": iso(last),
            }
        )

    rows.sort(key=lambda r: r["key"])
    rows.sort(key=lambda r: last_by_key[r["key"]], reverse=True)
    if sort == "cost_usd":
        rows.sort(key=lambda r: r["cost_usd"], reverse=True)
    shown = rows if limit is None else rows[:limit]

    return {
        "tickets": shown,
        "summary": {
            "tickets": len(rows),
            "sessions": len(keyed_sessions),
            "pr_count": len(counted_pr_urls),
            "cost_usd": float(sum(session_cost(models, sid) for sid in keyed_sessions)),
            "median_cost_usd": (
                float(statistics.median(r["cost_usd"] for r in rows)) if rows else 0.0
            ),
            "sessions_in_range": in_range,
            "sessions_without_ticket": in_range - len(keyed_sessions),
        },
    }
