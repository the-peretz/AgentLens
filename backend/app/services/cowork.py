"""Read-side queries over the daily_cowork_* tables.

Raises ValueError/LookupError, never HTTPException -- MCP tools call these too,
and a FastAPI exception surfaces as a JSON-RPC error with no useful message.
"""

import datetime as dt
from typing import Any

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from app.models import (
    DailyCoworkHookStats,
    DailyCoworkMcpStats,
    DailyCoworkMcpToolStats,
    DailyCoworkModelStats,
    DailyCoworkPluginStats,
    DailyCoworkToolStats,
    DailyCoworkUserStats,
)


def _check_range(start: dt.date, end: dt.date) -> None:
    if end < start:
        raise ValueError(f"end date {end} is before start date {start}")


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def cowork_overview(db: Session, start: dt.date, end: dt.date) -> dict[str, Any]:
    _check_range(start, end)
    t = DailyCoworkUserStats
    totals_row = db.execute(
        select(
            func.coalesce(func.sum(t.cost_usd), 0.0),
            func.coalesce(func.sum(t.requests), 0),
            func.coalesce(func.sum(t.input_tokens), 0),
            func.coalesce(func.sum(t.output_tokens), 0),
            func.count(func.distinct(t.user_email)),
        ).where(t.date >= start, t.date <= end)
    ).one()

    daily_rows = db.execute(
        select(
            t.date,
            func.coalesce(func.sum(t.cost_usd), 0.0),
            func.coalesce(func.sum(t.requests), 0),
        )
        .where(t.date >= start, t.date <= end)
        .group_by(t.date)
        .order_by(t.date)
    ).all()

    return {
        "totals": {
            "cost_usd": round(float(totals_row[0]), 6),
            "requests": int(totals_row[1]),
            "input_tokens": int(totals_row[2]),
            "output_tokens": int(totals_row[3]),
            "users": int(totals_row[4]),
        },
        "daily": [
            {
                "date": d.isoformat(),
                "cost_usd": round(float(cost), 6),
                "requests": int(reqs),
            }
            for d, cost, reqs in daily_rows
        ],
    }


# The `by_cost=False` orders below are for viewers who do not see amounts.


def cowork_users(
    db: Session, start: dt.date, end: dt.date, *, by_cost: bool = True
) -> list[dict[str, Any]]:
    _check_range(start, end)
    t = DailyCoworkUserStats
    rows = db.execute(
        select(
            t.user_email,
            func.sum(t.cost_usd),
            func.sum(t.requests),
            func.sum(t.input_tokens),
            func.sum(t.output_tokens),
            func.sum(t.session_ids_seen),
            func.sum(t.prompts),
            func.sum(t.tool_calls),
        )
        .where(t.date >= start, t.date <= end)
        .group_by(t.user_email)
        .order_by(func.sum(t.cost_usd if by_cost else t.requests).desc(), t.user_email)
    ).all()
    return [
        {
            "user_email": email,
            "cost_usd": round(float(cost or 0), 6),
            "requests": int(reqs or 0),
            "input_tokens": int(inp or 0),
            "output_tokens": int(out or 0),
            "session_ids_seen": int(sess or 0),
            "prompts": int(prompts or 0),
            "tool_calls": int(tools or 0),
        }
        for email, cost, reqs, inp, out, sess, prompts, tools in rows
    ]


def cowork_models(
    db: Session, start: dt.date, end: dt.date, *, by_cost: bool = True
) -> list[dict[str, Any]]:
    _check_range(start, end)
    t = DailyCoworkModelStats
    rows = db.execute(
        select(t.model, func.sum(t.requests), func.sum(t.cost_usd))
        .where(t.date >= start, t.date <= end)
        .group_by(t.model)
        .order_by(func.sum(t.cost_usd if by_cost else t.requests).desc(), t.model)
    ).all()
    return [
        {"model": m, "requests": int(r or 0), "cost_usd": round(float(c or 0), 6)}
        for m, r, c in rows
    ]


def cowork_tools(db: Session, start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    _check_range(start, end)
    t = DailyCoworkToolStats
    rows = db.execute(
        select(
            t.tool_name,
            func.sum(t.decisions), func.sum(t.accepted), func.sum(t.rejected),
            func.sum(t.results), func.sum(t.successes), func.sum(t.failures),
        )
        .where(t.date >= start, t.date <= end)
        .group_by(t.tool_name)
        .order_by(func.sum(t.results).desc())
    ).all()
    out = []
    for name, dec, acc, rej, res, succ, fail in rows:
        dec_i, res_i = int(dec or 0), int(res or 0)
        out.append({
            "tool_name": name,
            "decisions": dec_i,
            "accepted": int(acc or 0),
            "rejected": int(rej or 0),
            "accept_rate": _rate(int(acc or 0), dec_i),
            "results": res_i,
            "successes": int(succ or 0),
            "failures": int(fail or 0),
            "success_rate": _rate(int(succ or 0), res_i),
        })
    return out


def cowork_hooks(db: Session, start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    _check_range(start, end)
    t = DailyCoworkHookStats
    rows = db.execute(
        select(
            t.hook_name,
            func.max(t.hook_event),
            func.max(cast(t.managed_only, Integer)),
            func.sum(t.executions), func.sum(t.successes),
            func.sum(t.blocking_errors), func.sum(t.cancelled),
            func.sum(t.non_blocking_errors),
            func.sum(t.avg_duration_ms * t.executions),
        )
        .where(t.date >= start, t.date <= end)
        .group_by(t.hook_name)
        .order_by(func.sum(t.executions).desc())
    ).all()
    out = []
    for name, event, managed, execs, succ, block, canc, nonblock, dur_weighted in rows:
        execs_i = int(execs or 0)
        failures = int(block or 0) + int(canc or 0) + int(nonblock or 0)
        avg_ms = round(float(dur_weighted or 0) / execs_i, 2) if execs_i else 0.0
        out.append({
            "hook_name": name,
            "hook_event": event or "",
            "managed_only": bool(managed),
            "executions": execs_i,
            "successes": int(succ or 0),
            "blocking_errors": int(block or 0),
            "cancelled": int(canc or 0),
            "non_blocking_errors": int(nonblock or 0),
            "failure_rate": _rate(failures, execs_i),
            "avg_duration_ms": avg_ms,
        })
    return out


def cowork_plugins(db: Session, start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    _check_range(start, end)
    t = DailyCoworkPluginStats
    rows = db.execute(
        select(
            t.plugin_name,
            func.max(t.plugin_scope),
            func.max(t.enabled_via),
            func.sum(t.loads),
            func.max(t.users),
            func.max(cast(t.has_hooks, Integer)),
            func.max(cast(t.has_mcp, Integer)),
        )
        .where(t.date >= start, t.date <= end)
        .group_by(t.plugin_name)
        .order_by(func.sum(t.loads).desc())
    ).all()
    return [
        {
            "plugin_name": name,
            "plugin_scope": scope or "",
            "enabled_via": via or "",
            "loads": int(loads or 0),
            "users": int(users or 0),
            "has_hooks": bool(hooks),
            "has_mcp": bool(mcp),
        }
        for name, scope, via, loads, users, hooks, mcp in rows
    ]


def cowork_mcp(
    db: Session, start: dt.date, end: dt.date, *, by_cost: bool = True
) -> dict[str, Any]:
    _check_range(start, end)
    s, tt = DailyCoworkMcpStats, DailyCoworkMcpToolStats
    server_rows = db.execute(
        select(s.server_name, func.sum(s.connections), func.sum(s.failures),
               func.sum(s.disconnects), func.sum(s.avg_ms * s.connections))
        .where(s.date >= start, s.date <= end)
        .group_by(s.server_name)
        .order_by(func.sum(s.failures).desc())
    ).all()
    tool_rows = db.execute(
        select(tt.server_name, tt.tool_name, func.sum(tt.calls),
               func.sum(tt.cost_usd))
        .where(tt.date >= start, tt.date <= end)
        .group_by(tt.server_name, tt.tool_name)
        .order_by(
            func.sum(tt.cost_usd if by_cost else tt.calls).desc(), tt.server_name, tt.tool_name
        )
    ).all()
    servers = []
    for name, conn, fail, disc, ms_weighted in server_rows:
        conn_i, fail_i, disc_i = int(conn or 0), int(fail or 0), int(disc or 0)
        avg_ms = round(float(ms_weighted or 0) / conn_i, 2) if conn_i else 0.0
        servers.append({
            "server_name": name,
            "connections": conn_i,
            "failures": fail_i,
            "disconnects": disc_i,
            "failure_rate": _rate(fail_i, conn_i + fail_i),
            "avg_ms": avg_ms,
        })
    return {
        "servers": servers,
        "tools": [
            {
                "server_name": srv,
                "tool_name": tool,
                "calls": int(calls or 0),
                "cost_usd": round(float(cost or 0), 6),
            }
            for srv, tool, calls, cost in tool_rows
        ],
    }
