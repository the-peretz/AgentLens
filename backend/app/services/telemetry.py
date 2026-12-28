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
    branches = select(session.branch).where(
        session.started_at.is_not(None), session.branch.contains("-")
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
        "input": user.input_tokens > 0,
        "output": user.output_tokens > 0,
        "cache-read": user.cache_read_tokens > 0,
    }
    if admin:
        fields["billing"] = user.cost_usd > 0
    if "users" in signals:
        values = db.execute(select(*(func.bool_or(expr) for expr in fields.values()))).one()
        signals.extend(name for name, seen in zip(fields, values, strict=True) if seen)
    for label, column in (
        ("desktop-input", m.DailyCoworkUserStats.input_tokens),
        ("desktop-output", m.DailyCoworkUserStats.output_tokens),
    ):
        if "cowork" in signals and db.scalar(select(select(1).where(column > 0).exists())):
            signals.append(label)
    if ("sessions" in signals or "pull-requests" in signals) and _has_tickets(db):
        signals.append("tickets")
    return signals
