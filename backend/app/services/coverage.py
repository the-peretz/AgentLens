"""Aggregate visible native observations independently for each OTLP signal."""

import datetime as dt

from sqlalchemy import Numeric, func, select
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

    duration = obs.measures["duration_ms"].astext.cast(Numeric)
    request = in_range & obs.name.in_(("api_request", "llm_request"))
    query = (
        select(
            obs.signal,
            func.max(obs.occurred_at).label("latest_at"),
            func.count().filter(in_range).label("records"),
            func.count(obs.session_hash.distinct()).filter(in_range).label("distinct_sessions"),
            func.count(duration).filter(request).label("timed_requests"),
            func.avg(duration).filter(request).label("avg_request_duration_ms"),
            *(
                func.sum(obs.measures[key].astext.cast(Numeric)).filter(in_range).label(key)
                for key in counters
            ),
        )
        .where(*visible)
        .group_by(obs.signal)
    )
    result = {signal: {"count": 0, "latest_at": None, "measures": {}} for signal in SIGNALS}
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
            "count": row["records"],
            "latest_at": row["latest_at"],
            "measures": measures,
        }
    return result
