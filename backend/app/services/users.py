import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    DailyImpactStats,
    DailyRepoImpactStats,
    DailyRepoStats,
    DailySkillStats,
    DailyUserStats,
    SessionSummary,
)
from app.services.skills_agg import totals_by

_SORTS = {"cost_usd", "sessions", "prompts", "subagents"}


def _latest_names(db: Session, emails: list[str]) -> dict[str, tuple[str, dt.datetime | None]]:
    out: dict[str, tuple[str, dt.datetime | None]] = {}
    if not emails:
        return out
    rows = db.execute(
        select(SessionSummary.user_email, SessionSummary.user_name, SessionSummary.started_at)
        .where(SessionSummary.user_email.in_(emails))
        # DISTINCT ON keeps the first row per person: the latest dated session.
        .distinct(SessionSummary.user_email)
        .order_by(SessionSummary.user_email, SessionSummary.started_at.desc().nullslast())
    ).all()
    for email, name, started in rows:
        out[email] = (name or "", started)
    return out


def _newest_seen(
    session_at: dt.datetime | None, activity_day: dt.date | None
) -> dt.datetime | None:
    """The later of a session timestamp and a day of recorded activity.

    The activity date is widened to midnight so the two are comparable and the
    result is always a naive-UTC datetime -- timestamps crossing the API
    boundary are ISO strings, never bare dates (CLAUDE.md), and mixing the two
    precisions would break parseUtc/fmtRelative on the frontend.

    A real session timestamp therefore wins on any day it exists, since
    midnight of the same date can never be later; the fallback only takes over
    when activity is on a strictly later day, which is exactly the broken case.
    """
    if activity_day is None:
        return session_at
    activity_at = dt.datetime.combine(activity_day, dt.time.min)
    if session_at is None or activity_at > session_at:
        return activity_at
    return session_at


def list_users(
    db: Session,
    since: dt.date,
    until: dt.date,
    sort: str = "cost_usd",
    limit: int | None = 100,
    emails: set[str] | None = None,
) -> dict:
    """List per-user usage totals over a date range, sorted and optionally capped.

    `emails` optionally constrains the result to one identity provider group's
    members. `None` means "no filter"; an EMPTY SET means "a real group with
    no members" and must yield zero users. Test `is not None`, never
    truthiness -- `if emails:` collapses the two and returns the
    company-wide view under a group label.
    """
    if sort not in _SORTS:
        raise ValueError(f"sort must be one of {sorted(_SORTS)}")
    rows_stmt = (
        select(
            DailyUserStats.user_email,
            func.sum(DailyUserStats.sessions).label("sessions"),
            func.sum(DailyUserStats.prompts).label("prompts"),
            func.sum(DailyUserStats.subagents).label("subagents"),
            func.sum(DailyUserStats.cost_usd).label("cost_usd"),
            func.sum(DailyUserStats.tool_calls).label("tool_calls"),
            func.sum(DailyUserStats.api_errors).label("api_errors"),
            func.sum(DailyUserStats.input_tokens + DailyUserStats.output_tokens).label(
                "tokens"
            ),
        )
        .where(DailyUserStats.date >= since, DailyUserStats.date <= until)
        .group_by(DailyUserStats.user_email)
    )
    if emails is not None:
        rows_stmt = rows_stmt.where(DailyUserStats.user_email.in_(emails))
    rows = db.execute(rows_stmt).all()
    names = _latest_names(db, [r.user_email for r in rows])
    activity_stmt = (
        select(
            DailyUserStats.user_email,
            func.max(DailyUserStats.date),
        )
        .where(DailyUserStats.date >= since, DailyUserStats.date <= until)
        .group_by(DailyUserStats.user_email)
    )
    if emails is not None:
        activity_stmt = activity_stmt.where(DailyUserStats.user_email.in_(emails))
    activity = {email: day for email, day in db.execute(activity_stmt).all()}
    users = []
    for r in rows:
        user_name, last_seen_dt = names.get(r.user_email, ("", None))
        last_seen_dt = _newest_seen(last_seen_dt, activity.get(r.user_email))
        users.append(
            {
                "user_email": r.user_email,
                "user_name": user_name,
                "last_seen": last_seen_dt.isoformat() if last_seen_dt else None,
                "sessions": int(r.sessions),
                "prompts": int(r.prompts),
                "subagents": int(r.subagents or 0),
                "cost_usd": float(r.cost_usd),
                "tool_calls": int(r.tool_calls),
                "api_errors": int(r.api_errors),
                "tokens": int(r.tokens or 0),
            }
        )
    users.sort(key=lambda u: u[sort], reverse=True)
    totals = {
        "cost_usd": sum(u["cost_usd"] for u in users),
        "tokens": sum(u["tokens"] for u in users),
    }
    return {"users": users if limit is None else users[:limit], "totals": totals}


def user_detail(db: Session, email: str, since: dt.date, until: dt.date) -> dict | None:
    email = email.lower()
    daily_rows = db.execute(
        select(DailyUserStats)
        .where(
            DailyUserStats.user_email == email,
            DailyUserStats.date >= since,
            DailyUserStats.date <= until,
        )
        .order_by(DailyUserStats.date)
    ).scalars().all()
    if not daily_rows:
        return None

    daily = [
        {
            "date": r.date.isoformat(),
            "sessions": r.sessions,
            "prompts": r.prompts,
            "subagents": r.subagents or 0,
            "cost_usd": r.cost_usd,
            "tool_calls": r.tool_calls,
            "api_errors": r.api_errors,
        }
        for r in daily_rows
    ]
    totals = {
        "user_email": email,
        "sessions": sum(r.sessions for r in daily_rows),
        "prompts": sum(r.prompts for r in daily_rows),
        "subagents": sum(r.subagents or 0 for r in daily_rows),
        "cost_usd": round(sum(r.cost_usd for r in daily_rows), 4),
        "tool_calls": sum(r.tool_calls for r in daily_rows),
        "api_errors": sum(r.api_errors for r in daily_rows),
    }
    impact_by_repo = {
        str(repo): {
            "prs_created": int(p or 0),
            "loc_added": int(la or 0),
            "loc_removed": int(lr or 0),
            "commits": int(c or 0),
        }
        for repo, p, la, lr, c in db.execute(
            select(
                DailyRepoImpactStats.repo,
                func.sum(DailyRepoImpactStats.prs_created),
                func.sum(DailyRepoImpactStats.loc_added),
                func.sum(DailyRepoImpactStats.loc_removed),
                func.sum(DailyRepoImpactStats.commits),
            )
            .where(
                DailyRepoImpactStats.user_email == email,
                DailyRepoImpactStats.date >= since,
                DailyRepoImpactStats.date <= until,
            )
            .group_by(DailyRepoImpactStats.repo)
        )
    }
    _NO_IMPACT: dict[str, int | None] = {
        "prs_created": None, "loc_added": None, "loc_removed": None, "commits": None,
    }
    repos = [
        {
            "repo": repo,
            "sessions": int(s),
            "edits": int(e),
            **(impact_by_repo.get(str(repo)) or _NO_IMPACT),
        }
        for repo, s, e in db.execute(
            select(
                DailyRepoStats.repo,
                func.sum(DailyRepoStats.sessions),
                func.sum(DailyRepoStats.edits),
            )
            .where(
                DailyRepoStats.user_email == email,
                DailyRepoStats.date >= since,
                DailyRepoStats.date <= until,
            )
            .group_by(DailyRepoStats.repo)
            .order_by(func.sum(DailyRepoStats.sessions).desc())
        )
    ]
    skills = [
        {"skill_name": name, "invocations": n}
        for name, n in sorted(
            totals_by(
                db,
                "skill_name",
                DailySkillStats.user_email == email,
                DailySkillStats.date >= since,
                DailySkillStats.date <= until,
            ).items(),
            key=lambda kv: kv[1],
            reverse=True,
        )
    ]
    impact_row = db.execute(
        select(
            func.sum(DailyImpactStats.loc_added),
            func.sum(DailyImpactStats.loc_removed),
            func.sum(DailyImpactStats.commits),
            func.sum(DailyImpactStats.prs),
            func.sum(DailyImpactStats.active_user_seconds),
            func.sum(DailyImpactStats.edit_accepts),
            func.sum(DailyImpactStats.edit_rejects),
        ).where(
            DailyImpactStats.user_email == email,
            DailyImpactStats.date >= since,
            DailyImpactStats.date <= until,
        )
    ).one()
    impact = {
        "loc_added": int(impact_row[0] or 0),
        "loc_removed": int(impact_row[1] or 0),
        "commits": int(impact_row[2] or 0),
        "prs": int(impact_row[3] or 0),
        "active_user_seconds": int(impact_row[4] or 0),
        "edit_accepts": int(impact_row[5] or 0),
        "edit_rejects": int(impact_row[6] or 0),
    }
    return {"totals": totals, "daily": daily, "repos": repos, "skills": skills, "impact": impact}
