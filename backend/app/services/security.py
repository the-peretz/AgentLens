"""Security-team inventory: what each user's agents can reach and run.

Aggregation is done in SQL (group_by per table) and merged per email in
Python. Hooks group by (hook_name, managed_only): no aggregate touches a
Boolean column (SQLite/Postgres diverge on that). Nothing here is cached and
no payload key looks like a cost field.
"""

import datetime as dt
from collections.abc import Iterator
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    DailyCoworkUserHookStats,
    DailyCoworkUserMcpStats,
    DailyCoworkUserStats,
    DailyCoworkUserToolStats,
    DailyMcpUserStats,
    DailyUserCommandStats,
    DailyUserStats,
    DailyUserToolStats,
)
from app.services.command_family import OTHER, WATCHLIST
from app.services.seat_revocation import _deactivated_emails, build_revocation_report

_IN_CHUNK = 500


def _rows(db: Session, stmt: Any, col: Any, emails: set[str] | None) -> Iterator[Any]:
    """Run `stmt`, restricted to `emails` (chunked) when it is not None.

    An empty set is a real group with no members: it yields nothing.
    """
    if emails is None:
        yield from db.execute(stmt).all()
        return
    ordered = sorted(emails)
    for i in range(0, len(ordered), _IN_CHUNK):
        yield from db.execute(stmt.where(col.in_(ordered[i : i + _IN_CHUNK]))).all()


def _in_range(model: Any, since: dt.date, until: dt.date) -> list[Any]:
    return [model.date >= since, model.date <= until]


def inventory(
    db: Session, since: dt.date, until: dt.date, emails: set[str] | None
) -> dict[str, Any]:
    users: dict[str, dict[str, Any]] = {}
    servers: dict[str, set[str]] = {}
    tools: dict[str, set[tuple[str, str]]] = {}

    def user(email: str) -> dict[str, Any]:
        return users.setdefault(
            email,
            {
                "email": email,
                "mcp_servers": 0,
                "tools": 0,
                "families": {},
                "watchlist_calls": 0,
                "other_calls": 0,
                "prod_hint_calls": 0,
                "rejects": 0,
                "hook_blocks": 0,
            },
        )

    stmt: Any
    for model in (DailyMcpUserStats, DailyCoworkUserMcpStats):
        stmt = (
            select(
                model.user_email, model.server_name, func.sum(model.connections + model.failures)
            )
            .where(*_in_range(model, since, until))
            .group_by(model.user_email, model.server_name)
        )
        for email, server, activity in _rows(db, stmt, model.user_email, emails):
            user(email)
            if int(activity or 0) > 0:
                servers.setdefault(email, set()).add(server)

    cli = DailyUserToolStats
    stmt = (
        select(cli.user_email, cli.tool_name, cli.mcp_server_name, func.sum(cli.rejects))
        .where(*_in_range(cli, since, until))
        .group_by(cli.user_email, cli.tool_name, cli.mcp_server_name)
    )
    for email, tool, server, rejects in _rows(db, stmt, cli.user_email, emails):
        user(email)["rejects"] += int(rejects or 0)
        tools.setdefault(email, set()).add((tool, server))

    dtool = DailyCoworkUserToolStats
    stmt = (
        select(dtool.user_email, dtool.tool_name, func.sum(dtool.rejected))
        .where(*_in_range(dtool, since, until))
        .group_by(dtool.user_email, dtool.tool_name)
    )
    for email, tool, rejected in _rows(db, stmt, dtool.user_email, emails):
        user(email)["rejects"] += int(rejected or 0)
        tools.setdefault(email, set()).add((tool, ""))

    hook = DailyCoworkUserHookStats
    stmt = (
        select(hook.user_email, func.sum(hook.blocking_errors))
        .where(*_in_range(hook, since, until))
        .group_by(hook.user_email)
    )
    for email, blocks in _rows(db, stmt, hook.user_email, emails):
        user(email)["hook_blocks"] += int(blocks or 0)

    cmd = DailyUserCommandStats
    stmt = (
        select(cmd.user_email, cmd.family, func.sum(cmd.calls), func.sum(cmd.prod_hint_calls))
        .where(*_in_range(cmd, since, until))
        .group_by(cmd.user_email, cmd.family)
    )
    family_totals: dict[str, int] = {}
    for email, family, calls, prod in _rows(db, stmt, cmd.user_email, emails):
        u = user(email)
        n = int(calls or 0)
        u["prod_hint_calls"] += int(prod or 0)
        if family == OTHER or family not in WATCHLIST:
            u["other_calls"] += n
        else:
            u["watchlist_calls"] += n
            u["families"][family] = u["families"].get(family, 0) + n
            family_totals[family] = family_totals.get(family, 0) + n

    for email, u in users.items():
        u["mcp_servers"] = len(servers.get(email, ()))
        u["tools"] = len(tools.get(email, ()))

    ranked = sorted(
        (f for f, n in family_totals.items() if n > 0), key=lambda f: (-family_totals[f], f)
    )
    return {
        "families": ranked,
        "users": sorted(users.values(), key=lambda u: (-u["watchlist_calls"], u["email"])),
    }


def user_security_detail(db: Session, email: str, since: dt.date, until: dt.date) -> dict[str, Any]:
    email = email.strip().lower()
    only = {email}

    def run(stmt: Any, col: Any) -> list[Any]:
        return list(_rows(db, stmt, col, only))

    stmt: Any
    mcp: list[dict[str, Any]] = []
    for client, model in (("cli", DailyMcpUserStats), ("desktop", DailyCoworkUserMcpStats)):
        stmt = (
            select(model.server_name, func.sum(model.connections), func.sum(model.failures))
            .where(*_in_range(model, since, until))
            .group_by(model.server_name)
        )
        for name, conns, fails in run(stmt, model.user_email):
            mcp.append(
                {
                    "server_name": name,
                    "client": client,
                    "connections": int(conns or 0),
                    "failures": int(fails or 0),
                }
            )
    mcp.sort(key=lambda r: (r["server_name"], r["client"]))

    tool_rows: list[dict[str, Any]] = []
    cli = DailyUserToolStats
    stmt = (
        select(
            cli.tool_name,
            cli.mcp_server_name,
            func.sum(cli.calls),
            func.sum(cli.failures),
            func.sum(cli.accepts),
            func.sum(cli.rejects),
        )
        .where(*_in_range(cli, since, until))
        .group_by(cli.tool_name, cli.mcp_server_name)
    )
    for name, server, calls, fails, acc, rej in run(stmt, cli.user_email):
        tool_rows.append(_tool(name, server, "cli", calls, fails, acc, rej))
    dtool = DailyCoworkUserToolStats
    stmt = (
        select(
            dtool.tool_name,
            func.sum(dtool.results),
            func.sum(dtool.failures),
            func.sum(dtool.accepted),
            func.sum(dtool.rejected),
        )
        .where(*_in_range(dtool, since, until))
        .group_by(dtool.tool_name)
    )
    for name, calls, fails, acc, rej in run(stmt, dtool.user_email):
        tool_rows.append(_tool(name, "", "desktop", calls, fails, acc, rej))
    tool_rows.sort(key=lambda r: (-r["calls"], r["tool_name"], r["mcp_server_name"], r["client"]))

    cmd = DailyUserCommandStats
    stmt = (
        select(
            cmd.family, func.sum(cmd.calls), func.sum(cmd.prod_hint_calls), func.max(cmd.sessions)
        )
        .where(*_in_range(cmd, since, until))
        .group_by(cmd.family)
    )
    families = [
        {
            "family": f,
            "calls": int(c or 0),
            "prod_hint_calls": int(p or 0),
            "sessions": int(s or 0),
        }
        for f, c, p, s in run(stmt, cmd.user_email)
    ]
    families.sort(key=lambda r: (-r["calls"], r["family"]))

    hk = DailyCoworkUserHookStats
    stmt = (
        select(hk.hook_name, hk.managed_only, func.sum(hk.executions), func.sum(hk.blocking_errors))
        .where(*_in_range(hk, since, until))
        .group_by(hk.hook_name, hk.managed_only)
    )
    hooks = [
        {
            "hook_name": n,
            "managed_only": bool(m),
            "executions": int(e or 0),
            "blocking_errors": int(b or 0),
        }
        for n, m, e, b in run(stmt, hk.user_email)
    ]
    hooks.sort(key=lambda r: (r["hook_name"], r["managed_only"]))

    if not (mcp or tool_rows or families or hooks):
        raise LookupError(f"no activity for {email} in range")
    return {
        "email": email,
        "mcp_servers": mcp,
        "tools": tool_rows,
        "families": families,
        "hooks": hooks,
        "rejects": sum(r["rejects"] for r in tool_rows),
        "hook_blocks": sum(h["blocking_errors"] for h in hooks),
    }


def _tool(
    name: str, server: str, client: str, calls: Any, fails: Any, acc: Any, rej: Any
) -> dict[str, Any]:
    return {
        "tool_name": name,
        "mcp_server_name": server,
        "client": client,
        "calls": int(calls or 0),
        "failures": int(fails or 0),
        "accepts": int(acc or 0),
        "rejects": int(rej or 0),
    }


def identity_mismatches(db: Session, *, now: dt.datetime) -> dict[str, Any]:
    """Deactivated people who still hold a seat or still produce activity.

    Activity is CLI and Desktop, all history. A person counts as active after
    deactivation only on a day strictly later than deactivation date + 2 days
    (the 48h grace of seat_revocation). Rows with no deactivation date cannot
    be compared, so they are listed apart with their last activity.
    """
    report = build_revocation_report(db, now=now)
    deactivated = _deactivated_emails(db)

    days: dict[str, set[dt.date]] = {}
    for model in (DailyUserStats, DailyCoworkUserStats):
        stmt = select(model.user_email, model.date).group_by(model.user_email, model.date)
        for email, day in _rows(db, stmt, model.user_email, set(deactivated)):
            days.setdefault(email, set()).add(day)

    still_active: list[dict[str, Any]] = []
    untracked: list[dict[str, Any]] = []
    for email in sorted(deactivated):
        activity = days.get(email)
        if not activity:
            continue
        deactivated_at = deactivated[email]
        if deactivated_at is None:
            untracked.append({"email": email, "last_activity": max(activity).isoformat()})
            continue
        cutoff = deactivated_at.date() + dt.timedelta(days=2)
        after = sorted(d for d in activity if d > cutoff)
        if after:
            still_active.append(
                {
                    "email": email,
                    "deactivated_at": deactivated_at.isoformat(),
                    "first_after": after[0].isoformat(),
                    "last_after": after[-1].isoformat(),
                }
            )

    return {
        "holds_seat": sorted(
            (
                {
                    "email": o.email,
                    "deactivated_at": o.deactivated_at.isoformat() if o.deactivated_at else None,
                    "teams": [t.org_name for t in o.teams],
                }
                for o in report.outstanding
            ),
            key=lambda r: r["email"],
        ),
        "still_active": still_active,
        "untracked": untracked,
        "stale_rosters": [
            {"org_name": t.org_name, "uploaded_at": t.uploaded_at.isoformat()}
            for t in report.stale
        ],
    }
