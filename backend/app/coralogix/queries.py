import re
from collections.abc import Sequence

from app.config import get_settings

APP = f"$l.applicationName == '{get_settings().claude_application}'"
EMAIL = "$d.process.tags['user.email'] as user_email"
SESSION = "$d.process.tags['claude.session.id']"
ORG = "$d.process.tags['organization.id'] as org_id"
EMAIL_BATCH = 40

_EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+$")


def safe_email(value: str) -> str:
    email = value.lower()
    if not _EMAIL_RE.fullmatch(email):
        raise ValueError(f"invalid email: {value!r}")
    return email


def _email_or_chain(
    emails: Sequence[str],
    field: str = "$d.process.tags['user.email']",
) -> str:
    """Validates and renders emails as an OR-chain because DataPrime rejects
    the `in (...)` form (HTTP 400: unexpected parameter list). EMAIL_BATCH
    stays below DataPrime's expression-depth ceiling of 50.
    """
    if not emails:
        raise ValueError("emails must not be empty")
    if len(emails) > EMAIL_BATCH:
        raise ValueError(
            f"emails batch of {len(emails)} exceeds EMAIL_BATCH={EMAIL_BATCH}"
        )
    safe_emails = []
    for email in emails:
        normalized = safe_email(email)
        if email.lower() != normalized:
            raise ValueError(f"invalid email: {email!r}")
        safe_emails.append(email)
    return " || ".join(
        f"{field} == '{email}'" for email in safe_emails
    )


def q_org_usage() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {EMAIL}, {ORG} aggregate
    count() as requests,
    sum($d.tags['claude.api.cost_usd']:number) as cost_usd,
    sum($d.tags['claude.api.input_tokens']:number) as input_tokens,
    sum($d.tags['claude.api.output_tokens']:number) as output_tokens,
    sum($d.tags['claude.api.cache_read_tokens']:number) as cache_read_tokens,
    sum($d.tags['claude.api.cache_creation_tokens']:number) as cache_creation_tokens,
    approx_count_distinct({SESSION}) as sessions,
    min($m.timestamp) as first_ts,
    max($m.timestamp) as last_ts"""


def q_org_limit_errors() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.error'
    && $d.tags['claude.api.status_code'] == '429'
| select {EMAIL}, {ORG}, $m.timestamp as ts,
    $d.tags['claude.api.error']:string as message"""


def q_org_sessions(emails: Sequence[str]) -> str:
    or_chain = _email_or_chain(emails)
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request' && ({or_chain})
| groupby {EMAIL}, {SESSION} as session_id, {ORG}
  aggregate min($m.timestamp) as start_ts, max($m.timestamp) as end_ts"""

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def safe_session_id(value: str) -> str:
    if not _SESSION_ID_RE.match(value):
        raise ValueError(f"invalid session id: {value!r}")
    return value


def _count_by_user(op: str, alias: str) -> str:
    return f"""source spans
| filter {APP} && $l.operationName == '{op}'
| groupby {EMAIL} aggregate count() as {alias}"""


def q_api_by_user() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {EMAIL} aggregate
    count() as requests,
    sum($d.tags['claude.api.cost_usd']:number) as cost_usd,
    sum($d.tags['claude.api.input_tokens']:number) as input_tokens,
    sum($d.tags['claude.api.output_tokens']:number) as output_tokens,
    sum($d.tags['claude.api.cache_read_tokens']:number) as cache_read_tokens,
    sum($d.tags['claude.api.cache_creation_tokens']:number) as cache_creation_tokens"""


def q_sessions_by_user() -> str:
    return f"""source spans
| filter {APP} && ($l.operationName == 'session.start'
    || $l.operationName == 'api.request'
    || $l.operationName == 'user.prompt'
    || $l.operationName == 'prompt')
| groupby {EMAIL} aggregate distinct_count({SESSION}) as sessions"""


def q_prompts_by_user() -> str:
    return _count_by_user("user.prompt", "prompts")


def q_tools_by_user() -> str:
    return _count_by_user("tool.result", "tool_calls")


def q_subagents_by_user() -> str:
    return _count_by_user("subagent.start", "subagents")


def q_errors_by_user() -> str:
    return _count_by_user("api.error", "api_errors")


def q_models_daily() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby $d.tags['claude.model'] as model aggregate
    count() as requests,
    sum($d.tags['claude.api.cost_usd']:number) as cost_usd,
    sum($d.tags['claude.api.input_tokens']:number) as input_tokens,
    sum($d.tags['claude.api.output_tokens']:number) as output_tokens,
    sum($d.tags['claude.api.cache_read_tokens']:number) as cache_read_tokens,
    sum($d.tags['claude.api.cache_creation_tokens']:number) as cache_creation_tokens"""


def q_models_by_user() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {EMAIL}, $d.tags['claude.model'] as model aggregate count() as requests"""


def q_skill_invokes() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'skill.invoke'
| groupby {EMAIL},
    $d.tags['claude.skill.name'] as skill_name,
    $d.tags['claude.skill.plugin'] as plugin
  aggregate count() as invocations"""


def q_skill_results() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'skill.result'
| groupby {EMAIL},
    $d.tags['claude.skill.name'] as skill_name,
    $d.tags['claude.skill.plugin'] as plugin,
    $d.tags['claude.skill.success'] as success
  aggregate count() as invocations,
    avg($d.tags['claude.skill.duration_ms']:number) as avg_duration_ms"""


def q_skill_turns() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'skill.result'
| groupby {EMAIL},
    {SESSION} as session_id,
    $d.tags['claude.prompt.id'] as prompt_id,
    $d.tags['claude.skill.name'] as skill_name
  aggregate count() as invocations"""


def q_api_by_turn() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {SESSION} as session_id,
    $d.tags['claude.prompt.id'] as prompt_id
  aggregate
    sum($d.tags['claude.api.input_tokens']:number) as input_tokens,
    sum($d.tags['claude.api.output_tokens']:number) as output_tokens,
    sum($d.tags['claude.api.cost_usd']:number) as cost_usd"""


def q_repo_sessions() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'session.start'
| groupby {EMAIL},
    $d.process.tags['claude.repo.name'] as repo,
    $d.process.tags['claude.repo.branch'] as branch
  aggregate distinct_count({SESSION}) as sessions"""


def q_repo_file_ops() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'tool.result'
| groupby {EMAIL},
    $d.process.tags['claude.repo.name'] as repo,
    $d.tags['claude.tool.name'] as tool
  aggregate count() as ops"""


def q_context_loads() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'context.loaded'
| groupby $d.tags['claude.context.file_path'] as file_path,
    $d.tags['claude.context.memory_type'] as memory_type
  aggregate distinct_count({SESSION}) as sessions_loaded"""


def q_impact_metrics() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'metric'
| groupby {EMAIL},
    $d.tags['claude.metric.name'] as metric,
    $d.tags['claude.metric.type'] as metric_type
  aggregate sum($d.tags['claude.metric.value']:number) as total"""


def q_repo_impact_metrics() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'metric'
| groupby {EMAIL},
    $d.process.tags['claude.repo.name'] as repo,
    $d.tags['claude.metric.name'] as metric,
    $d.tags['claude.metric.type'] as metric_type
  aggregate sum($d.tags['claude.metric.value']:number) as total"""


def q_mcp_connections() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'mcp.connection'
| groupby $d.tags['claude.mcp.server_name'] as server_name,
    $d.tags['claude.mcp.status'] as status,
    $d.tags['claude.mcp.transport_type'] as transport
  aggregate count() as events,
    avg($d.tags['claude.mcp.duration_ms']:number) as avg_ms"""


def q_mcp_user_connections() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'mcp.connection'
| groupby {EMAIL},
    $d.tags['claude.mcp.server_name'] as server_name,
    $d.tags['claude.mcp.status'] as status
  aggregate count() as events"""


def q_session_meta() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'session.start'
| choose {SESSION} as session_id,
    $d.process.tags['user.email'] as user_email,
    $d.process.tags['user.name'] as user_name,
    $d.process.tags['claude.repo.name'] as repo,
    $d.process.tags['claude.repo.branch'] as branch,
    $d.process.tags['terminal.type'] as terminal_type,
    $d.tags['claude.model'] as model,
    $m.timestamp as started_at"""


def q_pr_created() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'pr.created'
| choose {SESSION} as session_id,
    $d.process.tags['user.email'] as user_email,
    $d.process.tags['user.github_login'] as github_login,
    $d.tags['claude.pr.url'] as pr_url,
    $d.tags['claude.pr.repo'] as repo,
    $d.tags['claude.pr.number'] as number,
    $d.tags['claude.pr.title'] as title,
    $d.tags['claude.pr.head_branch'] as head_branch,
    $d.tags['claude.pr.base_branch'] as base_branch,
    $d.tags['claude.pr.source'] as source,
    $m.timestamp as created_at"""


def q_session_end() -> str:
    # One row per session: a stop is emitted every turn, and raw spans would
    # reach the row cap long before the sessions do.
    return _session_agg("session.stop", "max($m.timestamp) as ended_at")


def _session_agg(op: str, aggs: str) -> str:
    return f"""source spans
| filter {APP} && $l.operationName == '{op}'
| groupby {SESSION} as session_id aggregate {aggs}"""


def q_session_api() -> str:
    return _session_agg(
        "api.request",
        "sum($d.tags['claude.api.cost_usd']:number) as cost_usd, "
        "sum($d.tags['claude.api.input_tokens']:number) as input_tokens, "
        "sum($d.tags['claude.api.output_tokens']:number) as output_tokens",
    )


def q_session_tools() -> str:
    return _session_agg("tool.result", "count() as tool_calls")


def q_session_prompts() -> str:
    return _session_agg("user.prompt", "count() as prompts")


def q_session_errors() -> str:
    return _session_agg("api.error", "count() as api_errors")


def q_session_activity() -> str:
    """Everything the live session list counts, in one query instead of six.

    One row per (session, operation, model): `events` is the span count, the
    sums are only meaningful for api.request and `last_ts` for session.stop.
    """
    return f"""source spans
| filter {APP} && ($l.operationName == 'session.stop'
    || $l.operationName == 'api.request'
    || $l.operationName == 'tool.result'
    || $l.operationName == 'user.prompt'
    || $l.operationName == 'api.error')
| groupby {SESSION} as session_id, $l.operationName as op, $d.tags['claude.model'] as model
  aggregate count() as events,
    sum($d.tags['claude.api.cost_usd']:number) as cost_usd,
    sum($d.tags['claude.api.input_tokens']:number) as input_tokens,
    sum($d.tags['claude.api.output_tokens']:number) as output_tokens,
    max($m.timestamp) as last_ts"""


def q_tool_results() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'tool.result'
| groupby $d.tags['claude.tool.name'] as tool_name,
    $d.tags['claude.mcp.server_name'] as mcp_server_name,
    $d.tags['claude.mcp.tool_name'] as mcp_tool_name,
    $d.tags['claude.tool.success'] as success,
    $d.tags['claude.tool.decision'] as decision
  aggregate count() as calls,
    avg($d.tags['claude.tool.duration_ms']:number) as avg_duration_ms"""


def q_user_tool_results() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'tool.result'
| groupby {EMAIL},
    $d.tags['claude.tool.name'] as tool_name,
    $d.tags['claude.mcp.server_name'] as mcp_server_name,
    $d.tags['claude.mcp.tool_name'] as mcp_tool_name,
    $d.tags['claude.tool.success'] as success,
    $d.tags['claude.tool.decision'] as decision
  aggregate count() as calls"""


def q_user_bash_commands() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'tool.result'
    && $d.tags['claude.tool.name'] == 'Bash'
| groupby {EMAIL},
    $d.tags['claude.tool.summary'] as summary
  aggregate count() as calls,
    distinct_count({SESSION}) as sessions"""


def q_session_models() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {SESSION} as session_id, $d.tags['claude.model'] as model
  aggregate count() as requests"""


def q_session_model_usage() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {SESSION} as session_id, $d.tags['claude.model'] as model aggregate
    count() as requests,
    sum($d.tags['claude.api.cost_usd']:number) as cost_usd,
    sum($d.tags['claude.api.input_tokens']:number) as input_tokens,
    sum($d.tags['claude.api.output_tokens']:number) as output_tokens,
    sum($d.tags['claude.api.cache_read_tokens']:number) as cache_read_tokens,
    sum($d.tags['claude.api.cache_creation_tokens']:number) as cache_creation_tokens"""


def q_session_active_time() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'metric'
| filter $d.tags['claude.metric.name'] == 'claude_code.active_time.total'
| groupby {SESSION} as session_id, $d.tags['claude.metric.type'] as metric_type
  aggregate sum($d.tags['claude.metric.value']:number) as seconds"""


def q_session_spans(session_id: str) -> str:
    sid = safe_session_id(session_id)
    return f"""source spans
| filter {APP} && {SESSION} == '{sid}'
| choose $l.operationName as op, $m.timestamp as ts,
    $d.tags['claude.tool.name'] as tool_name,
    $d.tags['claude.model'] as model,
    $d.tags['claude.api.cost_usd'] as cost_usd,
    $d.tags['claude.skill.name'] as skill_name,
    $d.tags['claude.subagent.type'] as subagent_type,
    $d.tags['claude.tool.summary'] as tool_summary
| orderby ts asc
| limit 5000"""


_SKILL_NAME_OK = re.compile(r"^[A-Za-z0-9._:-]{1,200}$")


def safe_skill_name(skill_name: str) -> str:
    """Raises ValueError on a name that cannot appear in telemetry.

    Same role as `safe_session_id`: the value arrives from a URL path and is
    interpolated into a DataPrime string literal, so an unescaped quote would
    let a caller close the literal and append their own pipeline stages.
    """
    if not _SKILL_NAME_OK.match(skill_name):
        raise ValueError(f"invalid skill name: {skill_name!r}")
    return skill_name


def q_skill_turns_for(skill_name: str) -> str:
    """The (session, turn) pairs one skill ran in.

    `skill.result` is the ONLY span carrying both claude.skill.name and
    claude.prompt.id, which is why the flow card is inherently the
    `tool_invocation` view and cannot use skills_agg's max-across-sources
    rule (see skill_flow's docstring).
    """
    name = safe_skill_name(skill_name)
    return f"""source spans
| filter {APP} && $l.operationName == 'skill.result'
    && $d.tags['claude.skill.name'] == '{name}'
| groupby {SESSION} as session_id,
    $d.tags['claude.prompt.id'] as prompt_id
  aggregate count() as invocations"""


_PROMPT_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

TURN_BATCH = 40


def safe_prompt_id(value: str) -> str:
    if not _PROMPT_ID_RE.match(value):
        raise ValueError(f"invalid prompt id: {value!r}")
    return value


def _turn_id_or_chain(prompt_ids: Sequence[str]) -> str:
    """Validates and renders a batch of turn ids as a DataPrime OR-chain.

    `... in ('a', 'b')` is a real DataPrime limitation (HTTP 400:
    "Compilation errors: unexpected parameter list"), not an MCP-guard
    artifact — an OR-chain of equality checks is the only form that works,
    and TURN_BATCH keeps its expression depth under DataPrime's ceiling of 50.
    """
    if not prompt_ids:
        raise ValueError("prompt_ids must not be empty")
    if len(prompt_ids) > TURN_BATCH:
        raise ValueError(
            f"prompt_ids batch of {len(prompt_ids)} exceeds TURN_BATCH={TURN_BATCH}"
        )
    safe_ids = [safe_prompt_id(pid) for pid in prompt_ids]
    return " || ".join(f"$d.tags['claude.prompt.id'] == '{pid}'" for pid in safe_ids)


def q_turn_tools(prompt_ids: Sequence[str]) -> str:
    """Per-turn tool/MCP/repo fan-out for one batch of the skill's own turns."""
    or_chain = _turn_id_or_chain(prompt_ids)
    return f"""source spans
| filter {APP} && $l.operationName == 'tool.result' && ({or_chain})
| groupby $d.tags['claude.prompt.id'] as prompt_id,
    $d.tags['claude.tool.name'] as tool_name,
    $d.tags['claude.mcp.server_name'] as mcp_server_name,
    $d.process.tags['claude.repo.name'] as repo
  aggregate count() as calls"""


def q_turn_models(prompt_ids: Sequence[str]) -> str:
    """Per-turn model usage for one batch of the skill's own turns."""
    or_chain = _turn_id_or_chain(prompt_ids)
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request' && ({or_chain})
| groupby $d.tags['claude.prompt.id'] as prompt_id,
    $d.tags['claude.model'] as model
  aggregate count() as requests"""


def q_session_model_turns() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request'
| groupby {SESSION} as session_id,
    {EMAIL},
    $d.tags['claude.model'] as model
  aggregate count() as requests,
    distinct_count($d.tags['claude.prompt.id']) as prompts"""
