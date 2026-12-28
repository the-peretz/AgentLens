"""Aggregate visible native observations independently for each OTLP signal."""

import datetime as dt

from sqlalchemy import Numeric, func, literal, select, union_all
from sqlalchemy.orm import Session

from app.models import NativeObservation
from app.otlp import SIGNALS, TOKEN_TYPES

COUNTERS = (
    "requests",
    "api_errors",
    "prompts",
    "tool_calls",
    "skills",
    "subagent_completions",
    "mcp_connections",
    "mcp_failures",
    "mcp_disconnects",
    "interactions",
    "hooks",
    "sessions",
    "pull_requests",
    "commits",
    "lines_added",
    "lines_removed",
    "subagents",
    "skill_calls",
    *TOKEN_TYPES.values(),
)
SECURITY_COUNTERS = ("permission_changes", "safety_events", "tool_decisions", "rejections")


def native_activity(
    db: Session, start: dt.date, end: dt.date, *, admin: bool, security: bool
) -> dict:
    obs = NativeObservation
    in_range = obs.date.between(start, end)
    visible = [obs.date <= dt.date.today()]
    counters = list(COUNTERS)
    # Remove restricted observations before counting records, sessions or freshness.
    # A request with embedded cost still contributes its public measures.
    if admin:
        counters.append("cost_usd")
    else:
        visible.append(obs.name != "cost.usage")
    if security:
        counters.extend(SECURITY_COUNTERS)
    else:
        visible.append(
            obs.name.not_in(
                (
                    "permission_mode_changed",
                    "safety_event",
                    "tool_decision",
                    "code_edit_tool.decision",
                )
            )
        )

    # Each independent lookup can stop at the first visible entry in the
    # signal/time index, even when the selected period has no observations.
    latest = union_all(
        *(
            select(
                literal(signal).label("signal"),
                select(obs.occurred_at)
                .where(obs.signal == signal, *visible)
                .order_by(obs.occurred_at.desc())
                .limit(1)
                .scalar_subquery()
                .label("latest_at"),
            )
            for signal in SIGNALS
        )
    ).subquery()
    duration = obs.measures["duration_ms"].astext.cast(Numeric)
    request = obs.name.in_(("api_request", "llm_request"))
    totals = (
        select(
            obs.signal,
            func.count().label("records"),
            func.count(obs.session_hash.distinct()).label("distinct_sessions"),
            func.count(duration).filter(request).label("timed_requests"),
            func.avg(duration).filter(request).label("avg_request_duration_ms"),
            *(func.sum(obs.measures[key].astext.cast(Numeric)).label(key) for key in counters),
        )
        .where(in_range, *visible)
        .group_by(obs.signal)
        .subquery()
    )
    query = select(latest.c.signal, latest.c.latest_at, totals).outerjoin(
        totals, latest.c.signal == totals.c.signal
    )
    result = {}
    for row in db.execute(query).mappings():
        measures = {
            key: float(row[key]) if key == "cost_usd" else int(row[key])
            for key in counters
            if row[key] is not None
        }
        if row["distinct_sessions"]:
            measures["distinct_sessions"] = row["distinct_sessions"]
        if row["timed_requests"]:
            measures["timed_requests"] = row["timed_requests"]
            measures["avg_request_duration_ms"] = float(row["avg_request_duration_ms"])
        result[row["signal"]] = {
            "count": row["records"] or 0,
            "latest_at": row["latest_at"],
            "measures": measures,
        }
    return result
