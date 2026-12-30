"""Row shaping for Claude Desktop (Cowork) rollups.

Pure functions: Coralogix result rows in, table-shaped dicts out. No DB, no
network, so every branch is unit-testable.

Numeric coercion helpers are imported from `aggregate` rather than duplicated --
they already handle Coralogix's None-for-absent-sums and non-finite floats.
"""

import datetime as dt

from app.rollup.aggregate import Row, _clamp, _email, _int, _num


def _bump(mix: dict[str, int], key: object, n: int) -> None:
    """Accumulate a {label: count} histogram, ignoring blank labels."""
    label = _clamp(str(key or "").strip(), 256)
    if not label:
        return
    mix[label] = mix.get(label, 0) + n


def build_cowork_user_daily(
    day: dt.date,
    api_rows: list[Row],
    tool_rows: list[Row],
    error_rows: list[Row],
) -> list[Row]:
    """One row per (date, user_email).

    `q_cowork_api_by_user` groups by (email, effort, speed) so the effort/speed
    histograms can be built without extra queries; this collapses those
    partitions back to one row per user.

    `session_ids_seen` sums each partition's distinct count, so it can exceed
    the true daily distinct count. That is the documented approximation the
    column name warns about -- Cowork emits no session lifecycle events, so
    there is nothing exact to read.
    """
    merged: dict[str, Row] = {}

    def slot(email: str) -> Row:
        return merged.setdefault(
            email,
            {
                "date": day, "user_email": email,
                "session_ids_seen": 0, "prompts": 0, "requests": 0,
                "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0,
                "cache_read_tokens": 0, "cache_creation_tokens": 0,
                "tool_calls": 0, "api_errors": 0,
                "models_used": {}, "effort_mix": {}, "speed_mix": {},
            },
        )

    for r in api_rows:
        email = _email(r)
        if not email:
            continue
        m = slot(email)
        requests = _int(r.get("requests"))
        m["requests"] += requests
        m["cost_usd"] += _num(r.get("cost_usd"))
        for k in (
            "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_creation_tokens",
        ):
            m[k] += _int(r.get(k))
        m["session_ids_seen"] += _int(r.get("session_ids_seen"))
        m["prompts"] += _int(r.get("prompts"))
        _bump(m["effort_mix"], r.get("effort"), requests)
        _bump(m["speed_mix"], r.get("speed"), requests)

    for r in tool_rows:
        email = _email(r)
        if not email:
            continue
        slot(email)["tool_calls"] += _int(r.get("results"))

    for r in error_rows:
        email = _email(r)
        if not email:
            continue
        slot(email)["api_errors"] += _int(r.get("api_errors"))

    return list(merged.values())


_TRUTHY = {"true", "1", "yes", "t"}


def _is_true(v: object) -> bool:
    """DataPrime returns booleans as strings; accept both."""
    if isinstance(v, bool):
        return v
    return str(v or "").strip().lower() in _TRUTHY


def build_cowork_model_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, model)."""
    merged: dict[str, Row] = {}
    for r in rows:
        model = _clamp(str(r.get("model") or "").strip(), 128)
        if not model:
            continue
        m = merged.setdefault(
            model,
            {
                "date": day, "model": model, "requests": 0, "cost_usd": 0.0,
                "input_tokens": 0, "output_tokens": 0,
                "cache_read_tokens": 0, "cache_creation_tokens": 0,
            },
        )
        m["requests"] += _int(r.get("requests"))
        m["cost_usd"] += _num(r.get("cost_usd"))
        for k in (
            "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_creation_tokens",
        ):
            m[k] += _int(r.get(k))
    return list(merged.values())


def build_cowork_tool_daily(
    day: dt.date, result_rows: list[Row], decision_rows: list[Row]
) -> list[Row]:
    """One row per (date, tool_name), merging tool_result and tool_decision.

    avg_duration_ms is weighted by each partition's result count: DataPrime
    returns a per-partition average, so averaging the averages would
    over-weight a rare-but-slow partition.
    """
    merged: dict[str, Row] = {}

    def slot(tool: str) -> Row:
        return merged.setdefault(
            tool,
            {
                "date": day, "tool_name": tool,
                "decisions": 0, "accepted": 0, "rejected": 0,
                "results": 0, "successes": 0, "failures": 0,
                "avg_duration_ms": 0.0, "_dur_weighted": 0.0,
            },
        )

    for r in result_rows:
        tool = _clamp(str(r.get("tool_name") or "").strip(), 256)
        if not tool:
            continue
        m = slot(tool)
        n = _int(r.get("results"))
        m["results"] += n
        if _is_true(r.get("success")):
            m["successes"] += n
        else:
            m["failures"] += n
        m["_dur_weighted"] += _num(r.get("avg_duration_ms")) * n

    for r in decision_rows:
        tool = _clamp(str(r.get("tool_name") or "").strip(), 256)
        if not tool:
            continue
        m = slot(tool)
        n = _int(r.get("decisions"))
        m["decisions"] += n
        decision = str(r.get("decision") or "").strip().lower()
        if decision.startswith("accept"):
            m["accepted"] += n
        elif decision.startswith("reject"):
            m["rejected"] += n

    out: list[Row] = []
    for m in merged.values():
        weighted = m.pop("_dur_weighted")
        m["avg_duration_ms"] = round(weighted / m["results"], 2) if m["results"] else 0.0
        out.append(m)
    return out


def build_cowork_hook_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, hook_name).

    hook_event and managed_only are display fields resolved from the first
    non-empty value seen for the hook; the unique key is (date, hook_name)
    alone, so a hook that somehow reported both managed and unmanaged in one
    day still yields one row.
    """
    merged: dict[str, Row] = {}
    for r in rows:
        name = _clamp(str(r.get("hook_name") or "").strip(), 512)
        if not name:
            continue
        m = merged.setdefault(
            name,
            {
                "date": day, "hook_name": name, "hook_event": "",
                "managed_only": False, "executions": 0, "successes": 0,
                "blocking_errors": 0, "cancelled": 0, "non_blocking_errors": 0,
                "avg_duration_ms": 0.0, "_dur_weighted": 0.0,
            },
        )
        n = _int(r.get("executions"))
        m["executions"] += n
        m["successes"] += _int(r.get("successes"))
        m["blocking_errors"] += _int(r.get("blocking_errors"))
        m["cancelled"] += _int(r.get("cancelled"))
        m["non_blocking_errors"] += _int(r.get("non_blocking_errors"))
        m["_dur_weighted"] += _num(r.get("avg_duration_ms")) * n
        if not m["hook_event"]:
            m["hook_event"] = _clamp(str(r.get("hook_event") or "").strip(), 64)
        if _is_true(r.get("managed_only")):
            m["managed_only"] = True

    out = []
    for m in merged.values():
        weighted = m.pop("_dur_weighted")
        m["avg_duration_ms"] = (
            round(weighted / m["executions"], 2) if m["executions"] else 0.0
        )
        out.append(m)
    return out


def build_cowork_plugin_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, plugin_name)."""
    merged: dict[str, Row] = {}
    for r in rows:
        name = _clamp(str(r.get("plugin_name") or "").strip(), 256)
        if not name:
            continue
        m = merged.setdefault(
            name,
            {
                "date": day, "plugin_name": name, "plugin_scope": "",
                "enabled_via": "", "marketplace_name": "", "loads": 0,
                "users": 0, "has_hooks": False, "has_mcp": False,
                "skill_path_count": 0,
            },
        )
        m["loads"] += _int(r.get("loads"))
        m["users"] = max(m["users"], _int(r.get("users")))
        m["skill_path_count"] = max(
            m["skill_path_count"], _int(r.get("skill_path_count"))
        )
        for field, limit in (
            ("plugin_scope", 64), ("enabled_via", 64), ("marketplace_name", 128)
        ):
            if not m[field]:
                m[field] = _clamp(str(r.get(field) or "").strip(), limit)
        if _is_true(r.get("has_hooks")):
            m["has_hooks"] = True
        if _is_true(r.get("has_mcp")):
            m["has_mcp"] = True
    return list(merged.values())


def build_cowork_mcp_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, server_name).

    Mirrors the CLI's build_mcp_daily decision to key on server alone: a failed
    connection often carries no transport/duration, so keying on those scatters
    a server's failures into a phantom row whose failure_rate is meaningless.
    """
    merged: dict[str, Row] = {}
    for r in rows:
        server = _clamp(str(r.get("server_name") or "").strip(), 256)
        if not server:
            continue
        m = merged.setdefault(
            server,
            {
                "date": day, "server_name": server, "connections": 0,
                "failures": 0, "disconnects": 0, "avg_ms": 0.0, "_conn_weighted": 0.0,
            },
        )
        n = _int(r.get("events"))
        status = str(r.get("status") or "").strip().lower()
        if status == "connected":
            m["connections"] += n
            m["_conn_weighted"] += _num(r.get("avg_ms")) * n
        elif status == "failed":
            m["failures"] += n
        elif status == "disconnected":
            m["disconnects"] += n

    out = []
    for m in merged.values():
        weighted = m.pop("_conn_weighted")
        m["avg_ms"] = round(weighted / m["connections"], 2) if m["connections"] else 0.0
        out.append(m)
    return out


def build_cowork_mcp_tool_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, server_name, tool_name).

    Most api_request events are not MCP calls and carry neither key; those rows
    are dropped rather than collapsed into a blank-named bucket that would look
    like a real server.
    """
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        server = _clamp(str(r.get("server_name") or "").strip(), 256)
        tool = _clamp(str(r.get("tool_name") or "").strip(), 256)
        if not server or not tool:
            continue
        m = merged.setdefault(
            (server, tool),
            {
                "date": day, "server_name": server, "tool_name": tool,
                "calls": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0,
            },
        )
        m["calls"] += _int(r.get("calls"))
        m["cost_usd"] += _num(r.get("cost_usd"))
        m["input_tokens"] += _int(r.get("input_tokens"))
        m["output_tokens"] += _int(r.get("output_tokens"))
    return list(merged.values())


def build_cowork_user_tool_daily(
    day: dt.date, result_rows: list[Row], decision_rows: list[Row]
) -> list[Row]:
    """One row per (date, user_email, tool_name), merging results and decisions."""
    merged: dict[tuple[str, str], Row] = {}

    def slot(email: str, tool: str) -> Row:
        return merged.setdefault(
            (email, tool),
            {
                "date": day, "user_email": email, "tool_name": tool,
                "results": 0, "failures": 0, "accepted": 0, "rejected": 0,
            },
        )

    for r in result_rows:
        email = _email(r)
        tool = _clamp(str(r.get("tool_name") or "").strip(), 256)
        if not email or not tool:
            continue
        m = slot(email, tool)
        n = _int(r.get("results"))
        m["results"] += n
        if not _is_true(r.get("success")):
            m["failures"] += n

    for r in decision_rows:
        email = _email(r)
        tool = _clamp(str(r.get("tool_name") or "").strip(), 256)
        if not email or not tool:
            continue
        m = slot(email, tool)
        n = _int(r.get("decisions"))
        decision = str(r.get("decision") or "").strip().lower()
        if decision.startswith("accept"):
            m["accepted"] += n
        elif decision.startswith("reject"):
            m["rejected"] += n
    return list(merged.values())


def build_cowork_user_hook_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, user_email, hook_name, managed_only).

    managed_only is part of the key: a hook reported as both managed and
    unmanaged yields two rows rather than a collapsed flag.
    """
    merged: dict[tuple[str, str, bool], Row] = {}
    for r in rows:
        email = _email(r)
        name = _clamp(str(r.get("hook_name") or "").strip(), 512)
        if not email or not name:
            continue
        managed = _is_true(r.get("managed_only"))
        m = merged.setdefault(
            (email, name, managed),
            {
                "date": day, "user_email": email, "hook_name": name,
                "managed_only": managed, "executions": 0, "blocking_errors": 0,
            },
        )
        m["executions"] += _int(r.get("executions"))
        m["blocking_errors"] += _int(r.get("blocking_errors"))
    return list(merged.values())


def build_cowork_user_mcp_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, user_email, server_name); `disconnected` is dropped.

    Third-party servers are redacted upstream (null `server_name`) but keep a
    stable `plugin_id_hash`; those are keyed `third-party:<hash>`.
    """
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        email = _email(r)
        server = _clamp(str(r.get("server_name") or "").strip(), 256)
        if not server:
            plugin_hash = str(r.get("plugin_id_hash") or "").strip()
            if plugin_hash:
                server = f"third-party:{plugin_hash}"
        server = _clamp(server, 256)
        if not email or not server:
            continue
        m = merged.setdefault(
            (email, server),
            {
                "date": day, "user_email": email, "server_name": server,
                "connections": 0, "failures": 0,
            },
        )
        n = _int(r.get("events"))
        status = str(r.get("status") or "").strip().lower()
        if status == "connected":
            m["connections"] += n
        elif status == "failed":
            m["failures"] += n
    return list(merged.values())
