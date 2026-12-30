"""Fetch, rule and assemble the security posture board.

SQL here is limited to date filters, GROUP BY, SUM, COUNT, MIN and MAX; every
ratio, threshold and set decision lives in Python (security_rules). Emails and
org ids are lowercased as they are read, so the rules compare like with like.
"""

import datetime as dt
from collections import defaultdict
from dataclasses import replace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    ClaudeOrg,
    ClaudePullRequest,
    DailyCoworkUserMcpStats,
    DailyCoworkUserStats,
    DailyMcpUserStats,
    DailyOrgUsage,
    DailyRepoStats,
    DailyUserCommandStats,
    DailyUserStats,
    OrgMember,
    ScimGroup,
    ScimGroupMember,
    ScimUser,
)
from app.services import security_rules as rules
from app.services.seat_revocation import _deactivated_emails
from app.services.seats import seat_adoption
from app.services.security import identity_mismatches

AREAS = ("identity", "commands", "mcp", "external_code", "coverage")
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
PR_DAYS = 60
EMPTY_EXTERNAL_CODE: dict[str, Any] = {"repos": 0, "prs": 0, "owners": [], "unknown_owner_repos": 0}


def _low(value: str) -> str:
    return value.strip().lower()


def _area(key: str, count: int, findings: list[rules.Finding], stats: dict[str, int]) -> dict:
    severities = [f["severity"] for f in findings if f["area"] == key]
    worst = min(severities, key=SEVERITY_ORDER.__getitem__) if severities else None
    return {"key": key, "count": count, "severity": worst, "stats": stats}


def _areas(
    findings: list[rules.Finding],
    *,
    holds_seat: int,
    ext_code: dict[str, Any],
    coverage: dict[str, int],
    approved: int,
    servers: int,
    rare: int,
) -> list[dict]:
    n = {
        r: sum(1 for f in findings if f["rule"] == r)
        for r in (
            "external_account",
            "active_after_deactivation",
            "command_spike",
            "credential_tool_first_use",
            "credential_plus_network",
            "team_outlier",
            "new_mcp_server",
        )
    }
    return [
        _area(
            "identity",
            n["external_account"] + n["active_after_deactivation"] + holds_seat,
            findings,
            {
                "external_accounts": n["external_account"],
                "active_after_deactivation": n["active_after_deactivation"],
                "holds_seat": holds_seat,
                "approved_external_accounts": approved,
            },
        ),
        _area(
            "commands",
            n["command_spike"]
            + n["credential_tool_first_use"]
            + n["credential_plus_network"]
            + n["team_outlier"],
            findings,
            {
                k: n[k]
                for k in (
                    "command_spike",
                    "credential_tool_first_use",
                    "credential_plus_network",
                    "team_outlier",
                )
            },
        ),
        _area(
            "mcp", n["new_mcp_server"], findings, {"servers_30d": servers, "rare_servers_30d": rare}
        ),
        _area(
            "external_code",
            ext_code["repos"],
            findings,
            {
                "owners": len(ext_code["owners"]),
                "prs_60d": ext_code["prs"],
                "unknown_owner_repos": ext_code["unknown_owner_repos"],
            },
        ),
        _area("coverage", coverage["active_seats"], findings, coverage),
    ]


def _activity_bounds(
    db: Session, *extra: dt.date | None
) -> tuple[dt.date | None, dt.date | None]:
    """First and last day with activity of any kind the board reads."""
    days = [day for day in extra if day is not None]
    for model in (
        DailyUserStats,
        DailyCoworkUserStats,
        DailyOrgUsage,
        DailyMcpUserStats,
        DailyCoworkUserMcpStats,
        DailyRepoStats,
    ):
        bounds = db.execute(select(func.min(model.date), func.max(model.date))).one()
        days += [day for day in bounds if day is not None]
    created = ClaudePullRequest.created_at
    bounds = db.execute(select(func.min(created), func.max(created))).one()
    days += [moment.date() for moment in bounds if moment is not None]
    return (min(days), max(days)) if days else (None, None)


def _empty_board() -> dict[str, Any]:
    areas = _areas(
        [],
        holds_seat=0,
        ext_code=EMPTY_EXTERNAL_CODE,
        coverage={"total_seats": 0, "active_seats": 0, "no_team_users": 0},
        approved=0,
        servers=0,
        rare=0,
    )
    return {
        "window": None,
        "areas": areas,
        "findings": [],
        "heatmap": {"families": [], "rows": []},
        "external_code": dict(EMPTY_EXTERNAL_CODE),
        "notes": {
            "org_list_updated_at": None,
            "unknown_org_check": False,
            "mcp_history_ok": False,
            "baseline_ok": False,
            "command_window": None,
        },
    }


def _command_data(
    db: Session, w: rules.Window
) -> tuple[rules.Calls, rules.Calls, dict[tuple[str, dt.date], set[str]]]:
    stmt = (
        select(
            DailyUserCommandStats.date,
            DailyUserCommandStats.user_email,
            DailyUserCommandStats.family,
            func.sum(DailyUserCommandStats.calls),
        )
        .where(
            DailyUserCommandStats.date >= w.baseline_start, DailyUserCommandStats.date <= w.week_end
        )
        .group_by(
            DailyUserCommandStats.date,
            DailyUserCommandStats.user_email,
            DailyUserCommandStats.family,
        )
    )
    week: rules.Calls = defaultdict(int)
    base: rules.Calls = defaultdict(int)
    daily: dict[tuple[str, dt.date], set[str]] = defaultdict(set)
    for day, email, family, calls in db.execute(stmt):
        key, total = (_low(email), family), int(calls or 0)
        if total <= 0:
            continue
        if day >= w.week_start:
            week[key] += total
            daily[(key[0], day)].add(family)
        elif day <= w.baseline_end:
            base[key] += total
    return week, base, daily


def _established(db: Session, w: rules.Window) -> set[str]:
    stmt = (
        select(DailyUserStats.user_email, DailyUserStats.date)
        .where(DailyUserStats.date >= w.baseline_start, DailyUserStats.date <= w.baseline_end)
        .group_by(DailyUserStats.user_email, DailyUserStats.date)
    )
    seen: dict[str, int] = defaultdict(int)
    for email, _ in db.execute(stmt):
        seen[_low(email)] += 1
    return {e for e, n in seen.items() if n >= rules.ESTABLISHED_MIN_DAYS}


def _groups(db: Session) -> tuple[rules.Teams, int]:
    stmt = (
        select(ScimGroup.display_name, ScimUser.email)
        .join(ScimGroupMember, ScimGroupMember.group_scim_id == ScimGroup.scim_id)
        .join(ScimUser, ScimUser.scim_id == ScimGroupMember.user_scim_id)
        .where(ScimUser.active.is_(True))
    )
    groups: rules.Teams = defaultdict(set)
    for name, email in db.execute(stmt):
        groups[name].add(_low(email))
    total = db.execute(
        select(func.count()).select_from(ScimUser).where(ScimUser.active.is_(True))
    ).scalar_one()
    return dict(groups), int(total)


def _activity(
    db: Session, w: rules.Window
) -> tuple[dict[str, set[dt.date]], dict[str, dict[str, int]], dict[str, set[dt.date]]]:
    """(days from CLI+Desktop, org requests, days from org usage), keyed by email."""
    stats_days: dict[str, set[dt.date]] = defaultdict(set)
    for model in (DailyUserStats, DailyCoworkUserStats):
        stmt = (
            select(model.user_email, model.date)
            .where(model.date >= w.lookback_start, model.date <= w.week_end)
            .group_by(model.user_email, model.date)
        )
        for email, day in db.execute(stmt):
            stats_days[_low(email)].add(day)
    org_requests: dict[str, dict[str, int]] = defaultdict(dict)
    org_days: dict[str, set[dt.date]] = defaultdict(set)
    org_stmt = (
        select(
            DailyOrgUsage.user_email,
            DailyOrgUsage.org_id,
            DailyOrgUsage.date,
            func.sum(DailyOrgUsage.requests),
        )
        .where(DailyOrgUsage.date >= w.lookback_start, DailyOrgUsage.date <= w.week_end)
        .group_by(DailyOrgUsage.user_email, DailyOrgUsage.org_id, DailyOrgUsage.date)
    )
    for email, org, day, requests in db.execute(org_stmt):
        e, o = _low(email), _low(org)
        org_requests[e][o] = org_requests[e].get(o, 0) + int(requests or 0)
        org_days[e].add(day)
    return stats_days, org_requests, org_days


def _mcp(
    db: Session, w: rules.Window
) -> tuple[dict[str, dt.date], dict[str, str], dt.date | None, dict[str, set[str]], dict[str, int]]:
    first: dict[str, dt.date] = {}
    sources: dict[str, str] = {}
    mins: list[dt.date] = []
    for model, source in ((DailyMcpUserStats, "cli"), (DailyCoworkUserMcpStats, "desktop")):
        rows = db.execute(
            select(model.server_name, func.min(model.date)).group_by(model.server_name)
        ).all()
        for name, day in rows:
            if name in first:
                first[name] = min(first[name], day)
                sources[name] = "both" if sources[name] != source else source
            else:
                first[name], sources[name] = day, source
        table_min = db.execute(select(func.min(model.date))).scalar_one()
        if table_min is not None:
            mins.append(table_min)
    users_30d: dict[str, set[str]] = defaultdict(set)
    week_users: dict[str, set[str]] = defaultdict(set)
    for model in (DailyMcpUserStats, DailyCoworkUserMcpStats):
        stmt = (
            select(model.server_name, model.user_email, model.date)
            .where(model.date >= w.lookback_start, model.date <= w.week_end)
            .group_by(model.server_name, model.user_email, model.date)
        )
        for name, email, day in db.execute(stmt):
            users_30d[name].add(_low(email))
            if day >= w.week_start:
                week_users[name].add(_low(email))
    return (
        first,
        sources,
        max(mins) if mins else None,
        users_30d,
        {n: len(u) for n, u in week_users.items()},
    )


def _external_code(db: Session, w: rules.Window, owners: frozenset[str]) -> dict[str, Any]:
    people: dict[str, set[str]] = defaultdict(set)
    stmt = (
        select(DailyRepoStats.repo, DailyRepoStats.user_email)
        .where(DailyRepoStats.date >= w.lookback_start, DailyRepoStats.date <= w.week_end)
        .group_by(DailyRepoStats.repo, DailyRepoStats.user_email)
    )
    for repo, email in db.execute(stmt):
        people[repo].add(_low(email))
    since = dt.datetime.combine(w.week_end - dt.timedelta(days=PR_DAYS - 1), dt.time.min)
    before = dt.datetime.combine(w.week_end + dt.timedelta(days=1), dt.time.min)
    prs = [
        (repo, _low(email))
        for repo, email in db.execute(
            select(ClaudePullRequest.repo, ClaudePullRequest.user_email).where(
                ClaudePullRequest.created_at >= since, ClaudePullRequest.created_at < before
            )
        )
    ]
    return rules.external_code(people, prs, owners)


def security_board(db: Session, *, until: dt.date, now: dt.datetime) -> dict[str, Any]:
    cmd_min, cmd_max = db.execute(
        select(func.min(DailyUserCommandStats.date), func.max(DailyUserCommandStats.date))
    ).one()
    # Command rules need command dates; every other check follows any activity, so
    # an organisation without (recent) command data still has those checks.
    w = rules.board_window(until, *_activity_bounds(db, cmd_min, cmd_max))
    if w is None:
        return _empty_board()
    cw = rules.board_window(until, cmd_min, cmd_max)
    w = replace(w, baseline_ok=cw is not None and cw.baseline_ok)
    cfg = get_settings()

    week: rules.Calls = {}
    base: rules.Calls = {}
    week_daily: dict[tuple[str, dt.date], set[str]] = {}
    established: set[str] = set()
    if cw is not None:
        week, base, week_daily = _command_data(db, cw)
        established = _established(db, cw)
    groups, active_total = _groups(db)
    teams = rules.split_teams(groups, active_total)
    stats_days, org_requests, org_days = _activity(db, w)

    org_rows = db.execute(select(ClaudeOrg.org_uuid, ClaudeOrg.updated_at)).all()
    org_check = bool(org_rows)
    known_orgs = (
        {_low(o) for o, _ in org_rows}
        | {_low(o) for o in rules.csv_set(cfg.security_known_org_ids)}
        if org_check
        else set()
    )
    updated = max((u for _, u in org_rows), default=None)
    updated_iso = updated.isoformat() if updated else None
    directory = {_low(e) for (e,) in db.execute(select(ScimUser.email))}
    directory |= {_low(e) for (e,) in db.execute(select(OrgMember.email))}
    allowed = rules.csv_set(cfg.security_allowed_external_emails)

    emails = set(stats_days) | set(org_requests)
    active = {
        e: rules.AccountActivity(
            org_requests.get(e, {}), frozenset(stats_days.get(e, set()) | org_days.get(e, set()))
        )
        for e in emails
    }
    deactivated = {_low(e): d for e, d in _deactivated_emails(db).items()}

    findings: list[rules.Finding] = []
    findings += rules.external_account(
        active,
        known_orgs,
        directory,
        rules.csv_set(cfg.security_internal_domains),
        updated_iso,
        w.week_end,
        allowed_emails=allowed,
    )
    findings += rules.active_after_deactivation(deactivated, stats_days, w)
    if cw is not None:
        if cw.baseline_ok:
            findings += rules.command_spike(week, base, established, cw.week_end)
            findings += rules.credential_tool_first_use(week, base, established, cw.week_end)
        findings += rules.credential_plus_network(week_daily, cw.week_end)
        if cw.baseline_ok:
            findings += rules.team_outlier(week, base, teams, cw.week_end)

    first_seen, sources, mcp_earliest, users_30d, week_users = _mcp(db, w)
    findings += rules.new_mcp_servers(first_seen, sources, week_users, mcp_earliest, w)
    ext_code = _external_code(db, w, rules.csv_set(cfg.security_internal_github_owners))
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["rule"], f["entity_key"]))

    in_team = set().union(*teams.values()) if teams else set()
    seats = seat_adoption(db, w.lookback_start, w.week_end)["summary"]
    heatmap: dict[str, Any] = {"families": [], "rows": []}
    if cw is not None:
        # The "no team" row counts people active in the period the commands cover.
        active_then = stats_days if cw.week_end == w.week_end else _activity(db, cw)[0]
        heatmap = rules.heatmap(week, teams, set(active_then), rules.outlier_cells(findings))
    areas = _areas(
        findings,
        holds_seat=len(identity_mismatches(db, now=now)["holds_seat"]),
        ext_code=ext_code,
        coverage={
            "total_seats": seats["total_seats"],
            "active_seats": seats["active_seats"],
            "no_team_users": len(set(stats_days) - in_team),
        },
        approved=len(allowed & emails),
        servers=len(users_30d),
        rare=sum(1 for u in users_30d.values() if len(u) <= rules.RARE_SERVER_MAX_USERS),
    )
    return {
        "window": w.as_dict(),
        "areas": areas,
        "findings": findings,
        "heatmap": heatmap,
        "external_code": ext_code,
        "notes": {
            "org_list_updated_at": updated_iso,
            "unknown_org_check": org_check,
            "mcp_history_ok": rules.mcp_history_ok(mcp_earliest, w),
            "baseline_ok": w.baseline_ok,
            "command_window": cw
            and {"week_start": cw.week_start.isoformat(), "week_end": cw.week_end.isoformat()},
        },
    }
