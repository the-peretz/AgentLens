"""Discover available analytics from retained rollups, without querying the SIEM."""

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app import models as m
from app.services.ticket_keys import extract_keys, pr_keys, project_allowlist


def _has_tickets(db: Session) -> bool:
    allow = project_allowlist()
    pr = m.ClaudePullRequest
    candidates = select(pr.title, pr.head_branch).where(
        pr.title.contains("-") | pr.head_branch.contains("-")
    )
    for title, branch in db.execute(candidates.execution_options(yield_per=256)):
        if pr_keys(title, branch, allow=allow):
            return True
    session = m.SessionSummary
    # Only a branch holding something shaped like a key can match; teams reuse branches.
    branches = (
        select(session.branch)
        .where(
            session.started_at.is_not(None),
            session.branch.regexp_match("[A-Za-z][A-Za-z0-9]{1,9}-[0-9]"),
        )
        .distinct()
    )
    return any(
        extract_keys(branch, kind="branch", allow=allow)
        for branch in db.scalars(branches.execution_options(yield_per=256))
    )


def available_signals(db: Session, *, security: bool = False, admin: bool = False) -> list[str]:
    sources = {
        "users": m.DailyUserStats,
        "sessions": m.SessionSummary,
        "models": m.DailyModelStats,
        "skills": m.DailySkillStats,
        "repos": m.DailyRepoStats,
        "context": m.DailyContextStats,
        "impact": m.DailyImpactStats,
        "subagents": m.DailySubagentStats,
        "mcp-health": m.DailyMcpStats,
        "cowork": m.DailyCoworkUserStats,
        "pull-requests": m.ClaudePullRequest,
        "tools": m.DailyToolStats,
    }
    if security:
        sources.update(
            {
                "security-commands": m.DailyUserCommandStats,
                "security-tools": m.DailyUserToolStats,
                "security-mcp": m.DailyMcpUserStats,
                "security-desktop-mcp": m.DailyCoworkUserMcpStats,
                "security-desktop-hooks": m.DailyCoworkUserHookStats,
                "security-desktop-tools": m.DailyCoworkUserToolStats,
            }
        )
    checks = [select(1).select_from(model).exists() for model in sources.values()]
    present = db.execute(select(*checks)).one()
    signals = [name for name, seen in zip(sources, present, strict=True) if seen]
    # Numeric columns default to zero even when a producer omits the field.
    # Require positive evidence at least once within retained history.
    user = m.DailyUserStats
    fields = {
        "user-models": cast(user.models_used, String) != "{}",
        "session-counts": user.sessions > 0,
        "prompts": user.prompts > 0,
        "tool-calls": user.tool_calls > 0,
        "errors": user.api_errors > 0,
    }
    # Aggregate all requested fields for a table in one pass. PR and ticket
    # totals come from SessionModelUsage, independently of SessionSummary.
    for required, prefix, model in (
        ("users", "", user),
        ("models", "model-", m.DailyModelStats),
        ("sessions", "session-", m.SessionSummary),
        ("sessions", "session-model-", m.SessionModelUsage),
        ("skills", "skill-", m.DailySkillTokenStats),
        ("cowork", "desktop-", m.DailyCoworkUserStats),
        ("cowork", "desktop-model-", m.DailyCoworkModelStats),
        ("cowork", "desktop-mcp-", m.DailyCoworkMcpToolStats),
    ):
        if required not in signals:
            continue
        measures = {}
        if model is user:
            measures.update(fields)
        if model in (user, m.DailyModelStats):
            measures["cache-read"] = model.cache_read_tokens > 0
            measures["cache-creation"] = model.cache_creation_tokens > 0
        if model not in (m.DailyCoworkModelStats, m.DailyCoworkMcpToolStats):
            measures["input"] = model.input_tokens > 0
            measures["output"] = model.output_tokens > 0
        if admin:
            measures["billing"] = model.cost_usd > 0
        if measures:
            values = db.execute(select(*(func.bool_or(expr) for expr in measures.values()))).one()
            signals.extend(prefix + key for key, seen in zip(measures, values, strict=True) if seen)
    if admin and "subagents" in signals:
        paid = select(1).where(m.DailySubagentModelStats.cost_usd > 0)
        if db.scalar(select(paid.exists())):
            signals.append("subagent-billing")
    if ("sessions" in signals or "pull-requests" in signals) and _has_tickets(db):
        signals.append("tickets")
    return signals
