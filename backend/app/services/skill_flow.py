"""The "How this skill operates" graph — a skill's model/tool/MCP/repo fan-out."""

import datetime as dt
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor

from app.cache import TTLCache
from app.coralogix import queries as q
from app.coralogix.client import DataPrimeClient

_MAX_CONCURRENT_QUERIES = 6

MAX_SAMPLED_TURNS = 100
# The turn list, then two queries per TURN_BATCH turns: at most 7 per card.
MAX_QUERIES_PER_CARD = 1 + 2 * -(-MAX_SAMPLED_TURNS // q.TURN_BATCH)

log = logging.getLogger(__name__)

LAYERS = ("skill", "model", "tool", "mcp", "repo")

TOP_N = 8

_UNKNOWN_REPO = "unknown"


def _as_int(value: object) -> int:
    """DataPrime returns aggregates as strings; a bad value counts as zero
    rather than crashing the whole card."""
    try:
        return int(float(str(value)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _top_n(counts: dict[str, int], layer: str) -> list[dict]:
    """Highest-value nodes for one layer, with an explicit overflow node."""
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    kept, dropped = ordered[:TOP_N], ordered[TOP_N:]
    nodes = [
        {"id": f"{layer}:{label}", "layer": layer, "label": label, "value": value}
        for label, value in kept
    ]
    if dropped:
        nodes.append(
            {
                "id": f"{layer}:+more",
                "layer": layer,
                "label": f"+{len(dropped)} more",
                "value": sum(value for _, value in dropped),
            }
        )
    return nodes


def skill_flow(
    client: DataPrimeClient,
    live_cache: TTLCache,
    ttl: int,
    skill_name: str,
    since: dt.date,
    until: dt.date,
    limit: int = 50_000,
) -> dict | None:
    """Returns the flow graph, or None when the skill has no turns in range.

    Raises ValueError on an unusable skill name, AND on any turn id from
    telemetry that isn't UUID-shaped (see `q.safe_prompt_id`) — the tool/model
    queries are now scoped server-side to the skill's own turn ids, batched
    through `q.q_turn_tools`/`q.q_turn_models`, so one malformed
    claude.prompt.id value fails the whole card rather than being silently
    dropped. Also raises CoralogixError when Coralogix is down. The
    CoralogixError is deliberately NOT caught here: the try/except belongs to
    the route, OUTSIDE the cached producer, so an outage never pins a
    fabricated empty graph for the whole TTL.
    """
    q.safe_skill_name(skill_name)

    start = dt.datetime.combine(since, dt.time.min)
    end = dt.datetime.combine(until, dt.time.max)

    def fetch() -> dict | None:
        # Room for the whole card up front: a refused card sends nothing.
        with client.reserve(MAX_QUERIES_PER_CARD) as reservation:
            def run(query: str) -> list[dict]:
                return client.query(
                    query,
                    start,
                    end,
                    tier="TIER_ARCHIVE",
                    limit=limit,
                    reservation=reservation,
                )

            turn_rows = run(q.q_skill_turns_for(skill_name))
            turn_ids = {
                str(row.get("prompt_id"))
                for row in turn_rows
                if row.get("prompt_id") not in (None, "")
            }
            if not turn_ids:
                return None

            # Hash order: a sample that is stable between requests and unrelated to time.
            sampled = sorted(
                map(q.safe_prompt_id, turn_ids),
                key=lambda turn: hashlib.sha256(turn.encode()).digest(),
            )[:MAX_SAMPLED_TURNS]
            batches = [
                sampled[i : i + q.TURN_BATCH] for i in range(0, len(sampled), q.TURN_BATCH)
            ]

            with ThreadPoolExecutor(max_workers=_MAX_CONCURRENT_QUERIES) as pool:
                tool_futures = [pool.submit(run, q.q_turn_tools(batch)) for batch in batches]
                model_futures = [pool.submit(run, q.q_turn_models(batch)) for batch in batches]

                tool_batches = [future.result() for future in tool_futures]
                model_batches = [future.result() for future in model_futures]

        tool_rows: list[dict] = [row for batch_rows in tool_batches for row in batch_rows]
        model_rows: list[dict] = [row for batch_rows in model_batches for row in batch_rows]
        batch_saturated = any(
            len(batch_rows) >= limit for batch_rows in (*tool_batches, *model_batches)
        )

        saturated = len(turn_rows) >= limit or batch_saturated
        truncated = saturated or len(sampled) < len(turn_ids)
        if saturated:
            log.warning(
                "skill_flow hit the row limit for %s (limit=%d) — graph is partial",
                skill_name,
                limit,
            )

        tools: dict[str, int] = {}
        mcps: dict[str, int] = {}
        repo_turns: dict[str, set[str]] = {}
        model_turns: dict[str, set[str]] = {}

        for row in tool_rows:
            turn = str(row.get("prompt_id"))
            if turn not in turn_ids:
                continue
            calls = _as_int(row.get("calls"))
            server = (row.get("mcp_server_name") or "").strip()
            tool = (row.get("tool_name") or "").strip()
            if server:
                mcps[server] = mcps.get(server, 0) + calls
            elif tool:
                tools[tool] = tools.get(tool, 0) + calls
            repo = (row.get("repo") or "").strip() or _UNKNOWN_REPO
            repo_turns.setdefault(repo, set()).add(turn)

        for row in model_rows:
            turn = str(row.get("prompt_id"))
            if turn not in turn_ids:
                continue
            model = (row.get("model") or "").strip()
            if model:
                model_turns.setdefault(model, set()).add(turn)

        repos = {name: len(turns) for name, turns in repo_turns.items()}
        models = {name: len(turns) for name, turns in model_turns.items()}

        skill_node = {
            "id": f"skill:{skill_name}",
            "layer": "skill",
            "label": skill_name,
            "value": len(turn_ids),
        }
        nodes = [skill_node]
        for layer, counts in (
            ("model", models),
            ("tool", tools),
            ("mcp", mcps),
            ("repo", repos),
        ):
            nodes.extend(_top_n(counts, layer))

        edges = [
            {"source": skill_node["id"], "target": node["id"], "value": node["value"]}
            for node in nodes
            if node["id"] != skill_node["id"]
        ]

        return {
            "skill_name": skill_name,
            "nodes": nodes,
            "edges": edges,
            "turns": len(turn_ids),
            "approximate": True,
            "truncated": truncated,
        }

    return live_cache.get_or_set(
        ("skill_flow", skill_name, since.isoformat(), until.isoformat(), limit),
        ttl,
        fetch,
    )
