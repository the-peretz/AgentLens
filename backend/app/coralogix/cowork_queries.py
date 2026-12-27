"""DataPrime query builders for Claude Desktop (Cowork) telemetry."""

from collections.abc import Sequence

from app.coralogix.queries import _email_or_chain

from app.config import get_settings

APP = f"$l.applicationname == '{get_settings().cowork_application}'"
EMAIL = "$d.logRecord.attributes['user.email']:string as user_email"
SESSION = "$d.logRecord.attributes['session.id']"
PROMPT = "$d.logRecord.attributes['prompt.id']"


def _event(name: str) -> str:
    return f"$d.logRecord.attributes['event.name'] == '{name}'"


def _attr(name: str) -> str:
    return f"$d.logRecord.attributes['{name}']"


def _key(name: str) -> str:
    """A groupby key: the attribute cast explicitly to string."""
    return f"{_attr(name)}:string"


ORG = f"{_key('organization.id')} as org_id"


def q_cowork_org_usage() -> str:
    return f"""source logs
| filter {APP} && {_event('api_request')}
| groupby {EMAIL}, {ORG} aggregate
    count() as requests,
    sum({_attr('cost_usd')}:number) as cost_usd,
    sum({_attr('input_tokens')}:number) as input_tokens,
    sum({_attr('output_tokens')}:number) as output_tokens,
    sum({_attr('cache_read_tokens')}:number) as cache_read_tokens,
    sum({_attr('cache_creation_tokens')}:number) as cache_creation_tokens,
    approx_count_distinct({SESSION}) as sessions,
    min($m.timestamp) as first_ts,
    max($m.timestamp) as last_ts"""


def q_cowork_org_sessions(emails: Sequence[str]) -> str:
    or_chain = _email_or_chain(
        emails,
        field=f"{_attr('user.email')}:string",
    )
    return f"""source logs
| filter {APP} && {_event('api_request')} && ({or_chain})
| groupby {EMAIL}, {SESSION} as session_id, {ORG}
  aggregate min($m.timestamp) as start_ts, max($m.timestamp) as end_ts"""


def q_cowork_api_by_user() -> str:
    """Per-user daily totals, grouped by (email, effort, speed).

    effort/speed are grouping keys rather than aggregates so the rollup can
    build the effort_mix/speed_mix JSON without a second query. The aggregate
    builder re-collapses these rows to one per user.
    """
    return f"""source logs
| filter {APP} && {_event('api_request')}
| groupby {EMAIL},
    {_key('effort')} as effort,
    {_key('speed')} as speed
  aggregate
    count() as requests,
    sum({_attr('cost_usd')}:number) as cost_usd,
    sum({_attr('input_tokens')}:number) as input_tokens,
    sum({_attr('output_tokens')}:number) as output_tokens,
    sum({_attr('cache_read_tokens')}:number) as cache_read_tokens,
    sum({_attr('cache_creation_tokens')}:number) as cache_creation_tokens,
    distinct_count({SESSION}) as session_ids_seen,
    distinct_count({PROMPT}) as prompts"""


def q_cowork_models() -> str:
    return f"""source logs
| filter {APP} && {_event('api_request')}
| groupby {_key('model')} as model aggregate
    count() as requests,
    sum({_attr('cost_usd')}:number) as cost_usd,
    sum({_attr('input_tokens')}:number) as input_tokens,
    sum({_attr('output_tokens')}:number) as output_tokens,
    sum({_attr('cache_read_tokens')}:number) as cache_read_tokens,
    sum({_attr('cache_creation_tokens')}:number) as cache_creation_tokens"""


def q_cowork_tool_results() -> str:
    return f"""source logs
| filter {APP} && {_event('tool_result')}
| groupby {_key('tool_name')} as tool_name,
    {_key('success')} as success
  aggregate count() as results,
    avg({_attr('duration_ms')}:number) as avg_duration_ms"""


def q_cowork_tool_results_by_user() -> str:
    """Per-user tool-call volume, for daily_cowork_user_stats.tool_calls.

    Deliberately separate from q_cowork_tool_results(), which groups by
    (tool_name, success) for the per-tool table. One groupby cannot serve both
    grains: the per-user roll-up needs user_email projected, and the per-tool
    roll-up needs tool_name. Two queries, one grain each.
    """
    return f"""source logs
| filter {APP} && {_event('tool_result')}
| groupby {EMAIL} aggregate count() as results"""


def q_cowork_tool_decisions() -> str:
    return f"""source logs
| filter {APP} && {_event('tool_decision')}
| groupby {_key('tool_name')} as tool_name,
    {_key('decision')} as decision
  aggregate count() as decisions"""


def q_cowork_hooks() -> str:
    """Per-hook daily reliability, from `hook_execution_complete` only.

    The complete event already carries num_hooks / num_success / num_blocking /
    num_cancelled / num_non_blocking_error / total_duration_ms, so pairing it
    against hook_execution_start would add a join and buy nothing.

    `managed_only` distinguishes hooks pushed from the org's managed-config repo
    from user-local ones -- direct feedback on whether org config works in
    practice.
    """
    return f"""source logs
| filter {APP} && {_event('hook_execution_complete')}
| groupby {_key('hook_name')} as hook_name,
    {_key('hook_event')} as hook_event,
    {_key('managed_only')} as managed_only
  aggregate count() as executions,
    sum({_attr('num_success')}:number) as successes,
    sum({_attr('num_blocking')}:number) as blocking_errors,
    sum({_attr('num_cancelled')}:number) as cancelled,
    sum({_attr('num_non_blocking_error')}:number) as non_blocking_errors,
    avg({_attr('total_duration_ms')}:number) as avg_duration_ms"""


def q_cowork_plugins() -> str:
    return f"""source logs
| filter {APP} && {_event('plugin_loaded')}
| groupby {_key('plugin.name')} as plugin_name,
    {_key('plugin.scope')} as plugin_scope,
    {_key('enabled_via')} as enabled_via,
    {_key('marketplace.name')} as marketplace_name,
    {_key('has_hooks')} as has_hooks,
    {_key('has_mcp')} as has_mcp
  aggregate count() as loads,
    distinct_count({_attr('user.email')}) as users,
    max({_attr('skill_path_count')}:number) as skill_path_count"""


def q_cowork_mcp_connections() -> str:
    """MCP connection health."""
    return f"""source logs
| filter {APP} && {_event('mcp_server_connection')}
| groupby {_key('server_name')} as server_name,
    {_key('status')} as status
  aggregate count() as events,
    avg({_attr('duration_ms')}:number) as avg_ms"""


def q_cowork_mcp_tool_cost() -> str:
    """Per-MCP-tool cost. Has no CLI equivalent -- the CLI's MCP table tracks
    connection health only."""
    return f"""source logs
| filter {APP} && {_event('api_request')}
| groupby {_key('mcp_server.name')} as server_name,
    {_key('mcp_tool.name')} as tool_name
  aggregate count() as calls,
    sum({_attr('cost_usd')}:number) as cost_usd,
    sum({_attr('input_tokens')}:number) as input_tokens,
    sum({_attr('output_tokens')}:number) as output_tokens"""


def q_cowork_user_tool_results() -> str:
    """Per-user tool outcomes (the per-user cut of q_cowork_tool_results)."""
    return f"""source logs
| filter {APP} && {_event('tool_result')}
| groupby {EMAIL},
    {_key('tool_name')} as tool_name,
    {_key('success')} as success
  aggregate count() as results"""


def q_cowork_user_tool_decisions() -> str:
    """Per-user tool decisions (the per-user cut of q_cowork_tool_decisions)."""
    return f"""source logs
| filter {APP} && {_event('tool_decision')}
| groupby {EMAIL},
    {_key('tool_name')} as tool_name,
    {_key('decision')} as decision
  aggregate count() as decisions"""


def q_cowork_user_hooks() -> str:
    """Per-user hook executions. managed_only is a groupby key, never aggregated."""
    return f"""source logs
| filter {APP} && {_event('hook_execution_complete')}
| groupby {EMAIL},
    {_key('hook_name')} as hook_name,
    {_key('managed_only')} as managed_only
  aggregate count() as executions,
    sum({_attr('num_blocking')}:number) as blocking_errors"""


def q_cowork_mcp_user_connections() -> str:
    """Per-user MCP connection events. The server is `server_name` on this
    event, not `mcp_server.name` (see q_cowork_mcp_connections). Third-party
    servers are redacted to a null server_name; plugin_id_hash is their stable id."""
    return f"""source logs
| filter {APP} && {_event('mcp_server_connection')}
| groupby {EMAIL},
    {_key('server_name')} as server_name,
    {_key('plugin_id_hash')} as plugin_id_hash,
    {_key('status')} as status
  aggregate count() as events"""
