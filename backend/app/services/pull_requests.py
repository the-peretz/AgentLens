import datetime as dt
import statistics
from collections import defaultdict
from collections.abc import Iterable
from typing import NamedTuple

from sqlalchemy import DateTime, String, and_, any_, column, func, or_, select, values
from sqlalchemy.orm import Session

from app.models import ClaudePullRequest, SessionActivity, SessionModelUsage, SessionSummary
from app.services.ticket_keys import pr_keys, project_allowlist

TRUNK_BRANCHES = frozenset({"main", "master", "develop", "dev"})
SESSION_WINDOW = dt.timedelta(days=30)

_SORTS = ("created_at", "cost_usd")
_TOP_N = 5
_IN_CHUNK = 500


def _chunks(ids: list[str]) -> Iterable[list[str]]:
    for i in range(0, len(ids), _IN_CHUNK):
        yield ids[i : i + _IN_CHUNK]


class SessionRow(NamedTuple):
    """The session columns that PR and ticket reports read.

    Reports cover every session in a long range, so whole ORM objects are too big.
    """

    session_id: str
    user_email: str
    repo: str
    branch: str
    model: str
    started_at: dt.datetime | None
    ended_at: dt.datetime | None
    prompts: int
    tool_calls: int
    api_errors: int


SESSION_FIELDS = tuple(getattr(SessionSummary, name) for name in SessionRow._fields)


def started_key(s: SessionRow) -> tuple[bool, dt.datetime, str]:
    return (s.started_at is None, s.started_at or dt.datetime.min, s.session_id)


def _head_branch(pr: ClaudePullRequest) -> str:
    return pr.head_branch.strip()


def _uses_branch_rule(pr: ClaudePullRequest) -> bool:
    branch = _head_branch(pr)
    return bool(branch) and branch.lower() not in TRUNK_BRANCHES


def behind_many(db: Session, prs: list[ClaudePullRequest]) -> dict[str, list[SessionRow]]:
    """`sessions_behind` for many PRs with a constant number of queries per chunk.

    Loads the creating sessions by id, plus, for PRs on a real branch, the
    sessions that PostgreSQL matches to each PR on person, repo, branch and the
    30-day window. Sessions that match no PR never leave the database.
    """
    if not prs:
        return {}

    loaded: dict[str, SessionRow] = {}  # one object per session, shared between PRs

    def keep(values_: Iterable) -> SessionRow:
        row = SessionRow(*values_)
        return loaded.setdefault(row.session_id, row)

    creator_ids = sorted({pr.session_id for pr in prs})
    for chunk in _chunks(creator_ids):
        for row in db.execute(select(*SESSION_FIELDS).where(SessionSummary.session_id.in_(chunk))):
            keep(row)

    found: dict[str, dict[str, SessionRow]] = {
        pr.pr_url: {pr.session_id: loaded[pr.session_id]} if pr.session_id in loaded else {}
        for pr in prs
    }
    branch_prs = [pr for pr in prs if _uses_branch_rule(pr)]
    for i in range(0, len(branch_prs), _IN_CHUNK):
        wanted = [
            (
                pr.pr_url,
                pr.user_email.lower(),
                pr.repo.lower(),
                _head_branch(pr),
                pr.created_at - SESSION_WINDOW,
                pr.created_at + SESSION_WINDOW,
            )
            for pr in branch_prs[i : i + _IN_CHUNK]
        ]
        targets = values(
            column("pr_url", String),
            column("email", String),
            column("repo", String),
            column("branch", String),
            column("lo", DateTime),
            column("hi", DateTime),
            name="targets",
        ).data(wanted)
        stmt = (
            select(targets.c.pr_url, *SESSION_FIELDS)
            .select_from(targets)
            .join(
                SessionSummary,
                and_(
                    func.lower(SessionSummary.user_email) == targets.c.email,
                    func.lower(SessionSummary.repo) == targets.c.repo,
                    SessionSummary.branch == targets.c.branch,
                    SessionSummary.started_at >= targets.c.lo,
                    SessionSummary.started_at <= targets.c.hi,
                ),
            )
            # The overall bounds let an index on started_at narrow the scan.
            .where(
                SessionSummary.started_at >= min(w[4] for w in wanted),
                SessionSummary.started_at <= max(w[5] for w in wanted),
            )
        )
        for pr_url, *row in db.execute(stmt):
            session = keep(row)
            found[pr_url][session.session_id] = session

    return {url: sorted(rows.values(), key=started_key) for url, rows in found.items()}


def sessions_behind(db: Session, pr: ClaudePullRequest) -> list[SessionRow]:
    """The sessions whose work produced this PR, ordered by `started_at`.

    The creating session always counts. For a real feature branch, so do the
    same user's sessions on the same repo and branch that started within
    SESSION_WINDOW of the PR's creation. The creating session may be absent
    from `session_summaries` (its day's sessions job failed or hasn't run);
    that just means it contributes nothing.
    """
    return behind_many(db, [pr])[pr.pr_url]


def iso(value: dt.datetime | None) -> str | None:
    return value.isoformat() if value else None


class ModelUsage(NamedTuple):
    """One session's usage of one model, summed over every day it ran."""

    model: str
    requests: int
    cost_usd: float
    input_tokens: int
    output_tokens: int


class Activity(NamedTuple):
    active_user_seconds: int
    active_cli_seconds: int


def load_models(db: Session, session_ids: list[str]) -> dict[str, list[ModelUsage]]:
    """Per (session, model) usage, summed across the per-day rows."""
    out: dict[str, list[ModelUsage]] = defaultdict(list)
    for chunk in _chunks(session_ids):
        stmt = (
            select(
                SessionModelUsage.session_id,
                SessionModelUsage.model,
                func.sum(SessionModelUsage.requests),
                func.sum(SessionModelUsage.cost_usd),
                func.sum(SessionModelUsage.input_tokens),
                func.sum(SessionModelUsage.output_tokens),
            )
            .where(SessionModelUsage.session_id.in_(chunk))
            .group_by(SessionModelUsage.session_id, SessionModelUsage.model)
        )
        for sid, model, reqs, cost, tin, tout in db.execute(stmt):
            out[sid].append(
                ModelUsage(model, int(reqs or 0), float(cost or 0), int(tin or 0), int(tout or 0))
            )
    return out


def load_activity(db: Session, session_ids: list[str]) -> dict[str, Activity]:
    """Per-session active seconds, summed across the per-day rows."""
    out: dict[str, Activity] = {}
    for chunk in _chunks(session_ids):
        stmt = (
            select(
                SessionActivity.session_id,
                func.sum(SessionActivity.active_user_seconds),
                func.sum(SessionActivity.active_cli_seconds),
            )
            .where(SessionActivity.session_id.in_(chunk))
            .group_by(SessionActivity.session_id)
        )
        for sid, user_s, cli_s in db.execute(stmt):
            out[sid] = Activity(int(user_s or 0), int(cli_s or 0))
    return out


def session_cost(models: dict[str, list[ModelUsage]], session_id: str) -> float:
    return float(sum(m.cost_usd for m in models.get(session_id, [])))


def aggregate_models(
    sessions: Iterable[SessionRow], models: dict[str, list[ModelUsage]]
) -> tuple[list[dict], float, int, int]:
    """Model rows, total cost, input and output tokens over `sessions`.

    Summed from the model rows, never session_summaries, so the total equals the
    sum of the rows by construction. Rows are ordered by request count, never
    cost: with dollar values nulled for non-admins, a cost order would still
    reveal the most expensive model.
    """
    requests: dict[str, int] = defaultdict(int)
    costs: dict[str, float] = defaultdict(float)
    input_tokens = output_tokens = 0
    for s in sessions:
        for m in models.get(s.session_id, []):
            requests[m.model] += m.requests
            costs[m.model] += m.cost_usd
            input_tokens += m.input_tokens
            output_tokens += m.output_tokens
    ordered = sorted(costs, key=lambda n: (-requests[n], n))
    rows = [{"model": n, "requests": requests[n], "cost_usd": costs[n]} for n in ordered]
    return rows, float(sum(costs[n] for n in ordered)), input_tokens, output_tokens


def _display_repo(pr: ClaudePullRequest, sessions: list[SessionRow]) -> str:
    """The PR's repo in the spelling its own sessions use, when one matches.

    `claude.pr.repo` carries GitHub's canonical casing, while the repo pages key
    on the git-remote spelling stored on sessions, so a link built from the PR's
    own spelling can land on an empty page. Prefers the creating session's
    spelling, then the most common among the matched sessions, then the PR's own.
    """
    want = pr.repo.lower()
    matched = [s.repo for s in sessions if s.repo.lower() == want]
    for s in sessions:
        if s.session_id == pr.session_id and s.repo.lower() == want:
            return s.repo
    if not matched:
        return pr.repo
    counts: dict[str, int] = defaultdict(int)
    for name in matched:
        counts[name] += 1
    return min(counts, key=lambda n: (-counts[n], n))


def _pr_row(
    pr: ClaudePullRequest,
    sessions: list[SessionRow],
    models: dict[str, list[ModelUsage]],
    activity: dict[str, Activity],
    allow: frozenset[str] | None,
) -> dict:
    model_rows, cost, input_tokens, output_tokens = aggregate_models(sessions, models)

    acts = [activity[s.session_id] for s in sessions if s.session_id in activity]
    started = [s.started_at for s in sessions if s.started_at is not None]
    return {
        "pr_url": pr.pr_url,
        "repo": _display_repo(pr, sessions),
        "number": pr.number,
        "title": pr.title,
        "head_branch": pr.head_branch,
        "base_branch": pr.base_branch,
        "created_at": pr.created_at.isoformat(),
        "user_email": pr.user_email,
        "github_login": pr.github_login,
        "sessions": len(sessions),
        "cost_usd": cost,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "prompts": int(sum(s.prompts for s in sessions)),
        "tool_calls": int(sum(s.tool_calls for s in sessions)),
        "active_user_seconds": int(sum(a.active_user_seconds for a in acts)),
        "active_cli_seconds": int(sum(a.active_cli_seconds for a in acts)),
        "first_session_at": iso(min(started)) if started else None,
        "last_session_at": iso(max(started)) if started else None,
        "models": model_rows,
        "ticket_keys": sorted(pr_keys(pr.title, pr.head_branch, allow=allow)),
    }


def list_prs(
    db: Session,
    since: dt.date,
    until: dt.date,
    *,
    user: str | None = None,
    repo: str | None = None,
    sort: str = "created_at",
    limit: int | None = 500,
) -> dict:
    """PRs Claude opened in `[since, until]` (by `created_at`), with their cost.

    Per-PR cost is the full cost of the sessions behind it, so two PRs sharing
    a session each show it. The summary instead counts every session once
    across all PRs in scope, and (like `top_by_cost`) covers the whole filtered
    range, not just the `limit`-capped rows. Raises ValueError on a bad `sort`.
    """
    if sort not in _SORTS:
        raise ValueError(f"sort must be one of {', '.join(_SORTS)}, got {sort!r}")

    conditions = [
        ClaudePullRequest.created_at >= dt.datetime(since.year, since.month, since.day),
        ClaudePullRequest.created_at
        < dt.datetime(until.year, until.month, until.day) + dt.timedelta(days=1),
    ]
    if user:
        conditions.append(func.lower(ClaudePullRequest.user_email) == user.lower())
    if repo:
        conditions.append(func.lower(ClaudePullRequest.repo) == repo.lower())

    prs = list(db.execute(select(ClaudePullRequest).where(*conditions)).scalars())

    behind = behind_many(db, prs)
    distinct: dict[str, SessionRow] = {}
    for sessions in behind.values():
        for s in sessions:
            distinct.setdefault(s.session_id, s)
    ids = sorted(distinct)
    models = load_models(db, ids)
    activity = load_activity(db, ids)

    prs.sort(key=lambda p: (p.created_at, p.pr_url), reverse=True)
    allow = project_allowlist()
    all_rows = [_pr_row(pr, behind[pr.pr_url], models, activity, allow) for pr in prs]
    top = sorted(all_rows, key=lambda r: r["cost_usd"], reverse=True)[:_TOP_N]
    rows = all_rows
    if sort == "cost_usd":
        rows = sorted(rows, key=lambda r: r["cost_usd"], reverse=True)
    if limit is not None:
        rows = rows[:limit]

    tracking_since = db.execute(select(func.min(ClaudePullRequest.created_at))).scalar()
    return {
        "pull_requests": rows,
        "summary": {
            "prs": len(prs),
            "sessions": len(distinct),
            "cost_usd": float(sum(session_cost(models, sid) for sid in distinct)),
            "median_cost_usd": (
                float(statistics.median(r["cost_usd"] for r in all_rows)) if all_rows else 0.0
            ),
        },
        "top_by_cost": top,
        "tracking_since": iso(tracking_since),
    }


def pr_detail(db: Session, pr_url: str) -> dict | None:
    """One PR with its per-session breakdown; `None` if the URL is unknown."""
    pr = db.get(ClaudePullRequest, pr_url)
    if pr is None:
        return None

    sessions = sessions_behind(db, pr)
    ids = [s.session_id for s in sessions]
    models = load_models(db, ids)
    activity = load_activity(db, ids)

    siblings = list(
        db.execute(
            select(ClaudePullRequest).where(
                or_(
                    and_(
                        func.lower(ClaudePullRequest.user_email) == pr.user_email.lower(),
                        func.lower(ClaudePullRequest.repo) == pr.repo.lower(),
                    ),
                    ClaudePullRequest.session_id.in_(ids),
                ),
                ClaudePullRequest.pr_url != pr.pr_url,
            )
        ).scalars()
    )
    shared: dict[str, int] = defaultdict(int)
    for other_sessions in behind_many(db, siblings).values():
        for s in other_sessions:
            shared[s.session_id] += 1

    detail = _pr_row(pr, sessions, models, activity, project_allowlist())
    detail["sessions"] = [
        {
            "session_id": s.session_id,
            "started_at": iso(s.started_at),
            "ended_at": iso(s.ended_at),
            "model": s.model,
            "cost_usd": session_cost(models, s.session_id),
            "prompts": s.prompts,
            "tool_calls": s.tool_calls,
            "api_errors": s.api_errors,
            "active_user_seconds": (
                activity[s.session_id].active_user_seconds if s.session_id in activity else 0
            ),
            "active_cli_seconds": (
                activity[s.session_id].active_cli_seconds if s.session_id in activity else 0
            ),
            "shared_with": shared.get(s.session_id, 0),
        }
        for s in sessions
    ]
    return detail


def search_prs(
    db: Session, since: dt.date, until: dt.date, *, q: str, offset: int, limit: int
) -> dict:
    """Search the whole period, attributing sessions only for this page."""
    pr = ClaudePullRequest
    scope = (
        pr.created_at >= dt.datetime.combine(since, dt.time.min),
        pr.created_at < dt.datetime.combine(until + dt.timedelta(days=1), dt.time.min),
    )
    term = q.strip().lower()
    allow = project_allowlist()
    if term:
        # Only extracted ticket keys are searchable on branches. Check candidates
        # with the same project and position rules used to render each row.
        branch_candidates = select(pr.pr_url, pr.head_branch).where(
            *scope, pr.head_branch.icontains(term, autoescape=True)
        )
        tickets = [
            url
            for url, branch in db.execute(branch_candidates)
            if any(term in key.lower() for key in pr_keys("", branch, allow=allow))
        ]
        fields = (pr.title, func.concat("#", pr.number), pr.repo, pr.user_email, pr.github_login)
        match = or_(
            *(field.icontains(term, autoescape=True) for field in fields),
            pr.pr_url == any_(tickets),
        )
        scope = (*scope, match)

    total = db.scalar(select(func.count()).select_from(pr).where(*scope))
    page = (
        select(pr)
        .where(*scope)
        .order_by(pr.created_at.desc(), pr.pr_url.desc())
        .offset(offset)
        .limit(limit)
    )
    prs = list(db.scalars(page))
    behind = behind_many(db, prs)
    ids = sorted({s.session_id for sessions in behind.values() for s in sessions})
    models = load_models(db, ids)
    activity = load_activity(db, ids)
    return {
        "pull_requests": [_pr_row(p, behind[p.pr_url], models, activity, allow) for p in prs],
        "total": total,
    }
