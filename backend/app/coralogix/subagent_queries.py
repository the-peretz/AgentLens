"""DataPrime queries behind the `subagents` rollup job."""

from collections.abc import Sequence

from app.coralogix.queries import APP, EMAIL, SESSION, safe_session_id

SESSION_BATCH = 40

_SUBAGENT_ID = "$d.tags['claude.subagent.id'] as subagent_id"
_SUBAGENT_TYPE = "$d.tags['claude.subagent.type'] as subagent_type"


def q_subagent_starts() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'subagent.start'
| choose {SESSION} as session_id,
    {EMAIL},
    $d.process.tags['claude.repo.name'] as repo,
    {_SUBAGENT_ID},
    {_SUBAGENT_TYPE},
    $m.timestamp as ts"""


def q_subagent_stops() -> str:
    return f"""source spans
| filter {APP} && $l.operationName == 'subagent.stop'
| choose {SESSION} as session_id,
    {EMAIL},
    {_SUBAGENT_ID},
    {_SUBAGENT_TYPE},
    $m.timestamp as ts"""


def q_subagent_requests(session_ids: Sequence[str]) -> str:
    """api.request spans of one batch of sessions that launched subagents.

    Scoped server-side to the sessions (a fleet-wide fetch would be hundreds
    of thousands of rows and silently sample, see skill_flow). The chain MUST
    stay parenthesised: `A && B || C` would re-match fleet-wide rows.
    """
    if not session_ids:
        raise ValueError("session_ids must not be empty")
    if len(session_ids) > SESSION_BATCH:
        raise ValueError(
            f"session batch of {len(session_ids)} exceeds SESSION_BATCH={SESSION_BATCH}"
        )
    chain = " || ".join(f"{SESSION} == '{safe_session_id(s)}'" for s in session_ids)
    return f"""source spans
| filter {APP} && $l.operationName == 'api.request' && ({chain})
| choose {SESSION} as session_id,
    {EMAIL},
    $d.tags['claude.model'] as model,
    $d.tags['claude.api.cost_usd'] as cost_usd,
    $d.tags['claude.api.input_tokens'] as input_tokens,
    $d.tags['claude.api.output_tokens'] as output_tokens,
    {_SUBAGENT_ID},
    $m.timestamp as ts"""
