import datetime as dt

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models import (
    DailyContextStats,
    DailyImpactStats,
    DailyMcpStats,
    DailyMcpUserStats,
    DailyRepoImpactStats,
    DailyRepoStats,
    DailySkillStats,
    DailySkillTokenStats,
    SessionSummary,
)
from app.services.skills_agg import skill_rows, totals_by


def _range_filter(model, since: dt.date, until: dt.date):  # noqa: ANN001, ANN201
    return (model.date >= since, model.date <= until)


def _skill_token_totals(
    db: Session, group_col, *where  # noqa: ANN001, ANN002
) -> dict:
    """(input+output tokens, cost) summed per group_col value."""
    return {
        key: (int(inp or 0) + int(out or 0), float(cost or 0.0))
        for key, inp, out, cost in db.execute(
            select(
                group_col,
                func.sum(DailySkillTokenStats.input_tokens),
                func.sum(DailySkillTokenStats.output_tokens),
                func.sum(DailySkillTokenStats.cost_usd),
            )
            .where(*where)
            .group_by(group_col)
        )
    }


def skills(db: Session, since: dt.date, until: dt.date) -> dict:
    rows = skill_rows(db, *_range_filter(DailySkillStats, since, until))
    tokens = _skill_token_totals(
        db,
        DailySkillTokenStats.skill_name,
        *_range_filter(DailySkillTokenStats, since, until),
    )
    for s in rows:
        tok, cost = tokens.get(s["skill_name"], (0, 0.0))
        s["tokens"] = tok
        s["cost_usd"] = round(cost, 2)
    return {"skills": rows}


def skill_detail(db: Session, skill_name: str, since: dt.date, until: dt.date) -> dict | None:
    where = (
        DailySkillStats.skill_name == skill_name,
        *_range_filter(DailySkillStats, since, until),
    )
    daily = totals_by(db, "date", *where)
    if not daily:
        return None
    users = totals_by(db, "user_email", *where)
    token_where = (
        DailySkillTokenStats.skill_name == skill_name,
        *_range_filter(DailySkillTokenStats, since, until),
    )
    tokens_by_date = _skill_token_totals(db, DailySkillTokenStats.date, *token_where)
    tokens_by_user = _skill_token_totals(
        db, DailySkillTokenStats.user_email, *token_where
    )
    all_dates = sorted(set(daily) | set(tokens_by_date))
    all_users = set(users) | set(tokens_by_user)
    return {
        "daily": [
            {
                "date": d.isoformat(),
                "invocations": daily.get(d, 0),
                "tokens": tokens_by_date.get(d, (0, 0.0))[0],
                "cost_usd": round(tokens_by_date.get(d, (0, 0.0))[1], 2),
            }
            for d in all_dates
        ],
        "users": [
            {
                "user_email": e,
                "invocations": users.get(e, 0),
                "tokens": tokens_by_user.get(e, (0, 0.0))[0],
                "cost_usd": round(tokens_by_user.get(e, (0, 0.0))[1], 2),
            }
            for e in sorted(
                all_users, key=lambda e: (-users.get(e, 0), e)
            )
        ],
    }


def repos(db: Session, since: dt.date, until: dt.date) -> dict:
    rows = db.execute(
        select(
            DailyRepoStats.repo,
            func.sum(DailyRepoStats.sessions),
            func.count(distinct(DailyRepoStats.user_email)),
            func.sum(DailyRepoStats.reads),
            func.sum(DailyRepoStats.edits),
        )
        .where(*_range_filter(DailyRepoStats, since, until))
        .group_by(DailyRepoStats.repo)
        .order_by(func.sum(DailyRepoStats.sessions).desc())
    ).all()
    return {
        "repos": [
            {"repo": r, "sessions": int(s), "users": int(u), "reads": int(rd), "edits": int(ed)}
            for r, s, u, rd, ed in rows
        ]
    }


def repo_detail(db: Session, repo: str, since: dt.date, until: dt.date) -> dict:
    """Per-contributor AI-driven activity for one repo.

    Joins three sources by user_email: DailyRepoImpactStats (commits /
    prs_created / LOC — telemetry counters, so "PRs created via Claude
    Code", never open-PR state), DailyRepoStats (sessions/reads/edits) and
    SessionSummary (cost + recent sessions; started_at is a DateTime, so
    the date range widens to [since 00:00, until+1d 00:00)).

    Unknown repo returns the zero/empty shape rather than raising — the
    page renders an EmptyState, matching how empty ranges behave.
    """
    impact_where = (
        DailyRepoImpactStats.repo == repo,
        *_range_filter(DailyRepoImpactStats, since, until),
    )
    impact_users = db.execute(
        select(
            DailyRepoImpactStats.user_email,
            func.sum(DailyRepoImpactStats.commits),
            func.sum(DailyRepoImpactStats.prs_created),
            func.sum(DailyRepoImpactStats.loc_added),
            func.sum(DailyRepoImpactStats.loc_removed),
            func.max(DailyRepoImpactStats.date),
        )
        .where(*impact_where)
        .group_by(DailyRepoImpactStats.user_email)
    ).all()
    activity_users = db.execute(
        select(
            DailyRepoStats.user_email,
            func.sum(DailyRepoStats.sessions),
            func.sum(DailyRepoStats.reads),
            func.sum(DailyRepoStats.edits),
            func.max(DailyRepoStats.date),
        )
        .where(DailyRepoStats.repo == repo, *_range_filter(DailyRepoStats, since, until))
        .group_by(DailyRepoStats.user_email)
    ).all()
    started_lo = dt.datetime.combine(since, dt.time.min)
    started_hi = dt.datetime.combine(until + dt.timedelta(days=1), dt.time.min)
    session_where = (
        SessionSummary.repo == repo,
        SessionSummary.started_at >= started_lo,
        SessionSummary.started_at < started_hi,
    )
    cost_users = db.execute(
        select(SessionSummary.user_email, func.sum(SessionSummary.cost_usd))
        .where(*session_where)
        .group_by(SessionSummary.user_email)
    ).all()

    contributors: dict[str, dict] = {}

    def entry(email: str) -> dict:
        return contributors.setdefault(
            email,
            {"user_email": email, "commits": 0, "prs_created": 0,
             "loc_added": 0, "loc_removed": 0, "sessions": 0, "reads": 0,
             "edits": 0, "cost_usd": 0.0, "last_active": None},
        )

    def bump_last_active(row: dict, day: dt.date | None) -> None:
        if day and (row["last_active"] is None or day.isoformat() > row["last_active"]):
            row["last_active"] = day.isoformat()

    for email, commits, prs, added, removed, last in impact_users:
        c = entry(email)
        c["commits"] = int(commits)
        c["prs_created"] = int(prs)
        c["loc_added"] = int(added)
        c["loc_removed"] = int(removed)
        bump_last_active(c, last)
    for email, sessions, reads, edits, last in activity_users:
        c = entry(email)
        c["sessions"] = int(sessions)
        c["reads"] = int(reads)
        c["edits"] = int(edits)
        bump_last_active(c, last)
    for email, cost in cost_users:
        entry(email)["cost_usd"] = round(float(cost or 0.0), 2)

    rows = sorted(contributors.values(), key=lambda c: (-c["commits"], c["user_email"]))

    daily = db.execute(
        select(
            DailyRepoImpactStats.date,
            func.sum(DailyRepoImpactStats.commits),
            func.sum(DailyRepoImpactStats.loc_added),
            func.sum(DailyRepoImpactStats.loc_removed),
        )
        .where(*impact_where)
        .group_by(DailyRepoImpactStats.date)
        .order_by(DailyRepoImpactStats.date)
    ).all()
    recent = db.execute(
        select(SessionSummary)
        .where(*session_where)
        .order_by(SessionSummary.started_at.desc())
        .limit(20)
    ).scalars().all()

    return {
        "summary": {
            "commits": sum(c["commits"] for c in rows),
            "prs_created": sum(c["prs_created"] for c in rows),
            "loc_added": sum(c["loc_added"] for c in rows),
            "loc_removed": sum(c["loc_removed"] for c in rows),
            "sessions": sum(c["sessions"] for c in rows),
            "contributors": len(rows),
            "cost_usd": round(sum(c["cost_usd"] for c in rows), 2),
        },
        "contributors": rows,
        "daily": [
            {"date": d.isoformat(), "commits": int(c), "loc_added": int(a),
             "loc_removed": int(rm)}
            for d, c, a, rm in daily
        ],
        "recent_sessions": [
            {"session_id": s.session_id, "user_email": s.user_email,
             "started_at": s.started_at.isoformat() if s.started_at else None,
             "cost_usd": s.cost_usd, "prompts": s.prompts}
            for s in recent
        ],
    }


def context_files(db: Session, since: dt.date, until: dt.date) -> dict:
    rows = db.execute(
        select(
            DailyContextStats.file_path,
            DailyContextStats.memory_type,
            func.sum(DailyContextStats.sessions_loaded),
            func.count().over(),  # every file, counted before the limit
        )
        .where(*_range_filter(DailyContextStats, since, until))
        .group_by(DailyContextStats.file_path, DailyContextStats.memory_type)
        .order_by(func.sum(DailyContextStats.sessions_loaded).desc())
        .limit(200)
    ).all()
    return {
        "files": [
            {"file_path": f, "memory_type": m, "sessions_loaded": int(n)} for f, m, n, _ in rows
        ],
        "total": rows[0][3] if rows else 0,
    }


def impact(db: Session, since: dt.date, until: dt.date) -> dict:
    daily = db.execute(
        select(
            DailyImpactStats.date,
            func.sum(DailyImpactStats.loc_added),
            func.sum(DailyImpactStats.loc_removed),
            func.sum(DailyImpactStats.commits),
            func.sum(DailyImpactStats.prs),
        )
        .where(*_range_filter(DailyImpactStats, since, until))
        .group_by(DailyImpactStats.date)
        .order_by(DailyImpactStats.date)
    ).all()
    users = db.execute(
        select(
            DailyImpactStats.user_email,
            func.sum(DailyImpactStats.loc_added),
            func.sum(DailyImpactStats.commits),
            func.sum(DailyImpactStats.prs),
            func.sum(DailyImpactStats.active_user_seconds),
            func.sum(DailyImpactStats.edit_accepts),
            func.sum(DailyImpactStats.edit_rejects),
        )
        .where(*_range_filter(DailyImpactStats, since, until))
        .group_by(DailyImpactStats.user_email)
        .order_by(func.sum(DailyImpactStats.loc_added).desc())
    ).all()
    totals = {
        "loc_added": sum(int(r[1]) for r in daily),
        "loc_removed": sum(int(r[2]) for r in daily),
        "commits": sum(int(r[3]) for r in daily),
        "prs": sum(int(r[4]) for r in daily),
    }
    return {
        "totals": totals,
        "daily": [
            {"date": d.isoformat(), "loc_added": int(a), "loc_removed": int(rm),
             "commits": int(c), "prs": int(p)}
            for d, a, rm, c, p in daily
        ],
        "users": [
            {
                "user_email": e,
                "loc_added": int(a),
                "commits": int(c),
                "prs": int(p),
                "active_user_seconds": int(act),
                "accept_rate": round(int(acc) / (int(acc) + int(rej)), 4)
                if (int(acc) + int(rej))
                else 0.0,
            }
            for e, a, c, p, act, acc, rej in users
        ],
    }


def mcp_health(db: Session, since: dt.date, until: dt.date) -> dict:
    rows = db.execute(
        select(
            DailyMcpStats.server_name,
            DailyMcpStats.transport,
            func.sum(DailyMcpStats.connections),
            func.sum(DailyMcpStats.failures),
            func.sum(DailyMcpStats.disconnects),
            func.sum(DailyMcpStats.avg_connect_ms * DailyMcpStats.connections),
        )
        .where(*_range_filter(DailyMcpStats, since, until))
        .group_by(DailyMcpStats.server_name, DailyMcpStats.transport)
    ).all()
    totals: dict[str, list[float]] = {}
    transport_weight: dict[str, dict[str, int]] = {}
    for name, transport, conns, fails, disc, weighted_ms in rows:
        t = totals.setdefault(name, [0.0, 0.0, 0.0, 0.0])
        t[0] += int(conns)
        t[1] += int(fails)
        t[2] += int(disc)
        t[3] += float(weighted_ms or 0.0)
        if transport:
            w = transport_weight.setdefault(name, {})
            w[transport] = w.get(transport, 0) + int(conns) + int(fails)
    servers = []
    for name, (conns_f, fails_f, disc_f, weighted) in totals.items():
        conns, fails = int(conns_f), int(fails_f)
        total = conns + fails
        weights = transport_weight.get(name)
        servers.append(
            {
                "server_name": name,
                "transport": max(weights.items(), key=lambda kv: kv[1])[0] if weights else "",
                "connections": conns,
                "failures": fails,
                "disconnects": int(disc_f),
                "failure_rate": round(fails / total, 4) if total else 0.0,
                "avg_connect_ms": weighted / conns if conns else 0.0,
            }
        )
    servers.sort(key=lambda s: -int(totals[str(s["server_name"])][1]))
    return {"servers": servers}


def mcp_detail(db: Session, server: str, since: dt.date, until: dt.date) -> dict:
    """Per-user connection activity for one MCP server.

    Follows the repo_detail convention: an unknown server (server names are
    free-form strings, never validated against a fixed set) returns the
    zero/empty shape rather than raising, so the page renders an EmptyState
    exactly like an empty date range would.
    """
    rows = db.execute(
        select(
            DailyMcpUserStats.user_email,
            func.sum(DailyMcpUserStats.connections),
            func.sum(DailyMcpUserStats.failures),
            func.max(DailyMcpUserStats.date),
        )
        .where(
            DailyMcpUserStats.server_name == server,
            *_range_filter(DailyMcpUserStats, since, until),
        )
        .group_by(DailyMcpUserStats.user_email)
    ).all()

    users = []
    for email, connections, failures, last in rows:
        conns, fails = int(connections), int(failures)
        total = conns + fails
        if total == 0:
            continue
        users.append(
            {
                "user_email": email,
                "connections": conns,
                "failures": fails,
                "failure_rate": round(fails / total, 4) if total else 0.0,
                "last_active": last.isoformat() if last else None,
            }
        )
    users.sort(key=lambda u: (-(u["connections"] + u["failures"]), u["user_email"]))

    return {
        "server_name": server,
        "summary": {
            "connections": sum(u["connections"] for u in users),
            "failures": sum(u["failures"] for u in users),
            "users": len(users),
        },
        "users": users,
    }
