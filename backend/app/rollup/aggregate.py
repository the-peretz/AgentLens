import datetime as dt
import math
import re
from collections import defaultdict
from typing import Any

from app.services.command_family import command_family, prod_hint

Row = dict[str, Any]
LIMIT_WINDOW_MINUTES = 300


def _num(v: Any) -> float:
    if v is None or v == "":
        return 0.0
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(f):
        return 0.0
    return f


def _int(v: Any) -> int:
    return int(_num(v))


_SKILL_NAME_MAX = 200
_TOOL_NAME_MAX = 256
_EMAIL_MAX = 320
# Column widths for client-supplied text.
_ORG_EMAIL_MAX = 255
_ORG_ID_MAX = 36
_SESSION_ID_MAX = 100
_MODEL_MAX = 100
_REPO_MAX = 300
_SERVER_NAME_MAX = 200


def _clamp(value: str, limit: int) -> str:
    """Fit text into a column.

    PostgreSQL rejects over-long values, NUL and lone surrogates, and one such
    value would fail the whole day's job.
    """
    return value.replace("\x00", "").encode("utf-8", "ignore").decode()[:limit]


def _email(row: Row) -> str:
    return _clamp(str(row.get("user_email") or "").strip().lower(), _EMAIL_MAX)


_NANOS_EPOCH_RE = re.compile(r"^\d{19}$")


def _parse_ts(value: Any) -> dt.datetime | None:
    if not value:
        return None
    text = str(value)
    if _NANOS_EPOCH_RE.match(text):
        try:
            return dt.datetime.fromtimestamp(int(text) / 1_000_000_000, tz=dt.UTC).replace(
                tzinfo=None
            )
        except (ValueError, OverflowError, OSError):
            return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    head, sep, tail = text.partition(".")
    if sep:
        frac = tail
        offset = ""
        for i, ch in enumerate(tail):
            if ch in "+-":
                frac, offset = tail[:i], tail[i:]
                break
        text = f"{head}.{frac[:6]}{offset}"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(dt.UTC).replace(tzinfo=None)
    return parsed


def _index_by_email(rows: list[Row]) -> dict[str, Row]:
    """Numeric columns by address, adding up the spellings of one address."""
    out: dict[str, Row] = {}
    for r in rows:
        email = _email(r)
        if not email:
            continue
        totals = out.setdefault(email, {})
        for field, value in r.items():
            if field != "user_email":
                totals[field] = totals.get(field, 0.0) + _num(value)
    return out


def _org_id(row: Row) -> str:
    return _clamp(str(row.get("org_id") or "").strip(), _ORG_ID_MAX)


def classify_limit(message: str | None) -> str | None:
    if not message:
        return None
    normalized = message.strip().lower()
    if normalized.startswith("no account can serve"):
        return None
    if "rate limit" in normalized:
        return "rate_limit"
    if "spend limit" in normalized:
        return "spend_limit"
    if "usage credits" in normalized:
        return "credits"
    return None


def build_org_usage_daily(
    day: dt.date, cli_rows: list[Row], desktop_rows: list[Row], error_rows: list[Row]
) -> list[Row]:
    values: dict[tuple[str, str], dict[str, Any]] = {}
    for rows, is_cli in ((cli_rows, True), (desktop_rows, False)):
        for row in rows:
            email = _clamp(_email(row), _ORG_EMAIL_MAX)
            org_id = _org_id(row)
            if not email or not org_id:
                continue
            key = (email, org_id)
            target = values.setdefault(
                key,
                {
                    "requests": 0,
                    "cli_requests": 0,
                    "cost_usd": 0.0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cache_read_tokens": 0,
                    "cache_creation_tokens": 0,
                    "sessions": 0,
                    "first_ts": None,
                    "last_ts": None,
                },
            )
            requests = _int(row.get("requests"))
            target["requests"] += requests
            if is_cli:
                target["cli_requests"] += requests
            target["cost_usd"] += _num(row.get("cost_usd"))
            for column in (
                "input_tokens",
                "output_tokens",
                "cache_read_tokens",
                "cache_creation_tokens",
                "sessions",
            ):
                target[column] += _int(row.get(column))
            first_ts, last_ts = _parse_ts(row.get("first_ts")), _parse_ts(row.get("last_ts"))
            if first_ts is not None and (
                target["first_ts"] is None or first_ts < target["first_ts"]
            ):
                target["first_ts"] = first_ts
            if last_ts is not None and (target["last_ts"] is None or last_ts > target["last_ts"]):
                target["last_ts"] = last_ts
    errors: dict[tuple[str, str], int] = defaultdict(int)
    for row in error_rows:
        email, org_id = _clamp(_email(row), _ORG_EMAIL_MAX), _org_id(row)
        if email and org_id:
            errors[(email, org_id)] += 1
    return [
        {
            "date": day,
            "user_email": email,
            "org_id": org_id,
            **{
                **metrics,
                "first_ts": metrics["first_ts"] or dt.datetime.combine(day, dt.time.min),
                "last_ts": metrics["last_ts"] or dt.datetime.combine(day, dt.time.max),
            },
            "limit_errors": errors[(email, org_id)],
        }
        for (email, org_id), metrics in sorted(values.items())
    ]


def detect_org_switches(
    day: dt.date,
    session_rows: list[Row],
    error_rows: list[Row],
    window_minutes: int = LIMIT_WINDOW_MINUTES,
) -> list[Row]:
    segments: dict[str, list[tuple[dt.datetime, dt.datetime, str, Row]]] = defaultdict(list)
    for row in session_rows:
        email, org_id = _clamp(_email(row), _ORG_EMAIL_MAX), _org_id(row)
        start_ts, end_ts = _parse_ts(row.get("start_ts")), _parse_ts(row.get("end_ts"))
        if email and org_id and start_ts is not None and end_ts is not None:
            segments[email].append((start_ts, end_ts, org_id, row))
    errors: dict[tuple[str, str], list[tuple[dt.datetime, str | None]]] = defaultdict(list)
    for row in error_rows:
        email, org_id, ts = (
            _clamp(_email(row), _ORG_EMAIL_MAX),
            _clamp(str(row.get("org_id") or "").strip(), _ORG_ID_MAX),
            _parse_ts(row.get("ts")),
        )
        if email and org_id and ts is not None:
            errors[(email, org_id)].append((ts, row.get("message")))
    out: list[Row] = []
    window = dt.timedelta(minutes=window_minutes)
    for email, user_segments in segments.items():
        user_segments.sort(
            key=lambda item: (
                item[0], item[1], item[2], str(item[3].get("session_id") or "")
            )
        )
        for index, (start_ts, _end_ts, org_id, _row) in enumerate(user_segments):
            if start_ts.date() != day:
                continue
            if any(
                other_index != index
                and other_org == org_id
                and other_start < start_ts < other_end
                for other_index, (other_start, other_end, other_org, _) in enumerate(user_segments)
            ):
                continue
            matched = [
                (ts, error_org, message)
                for (error_email, error_org), org_errors in errors.items()
                if error_email == email and error_org != org_id
                for ts, message in org_errors
                if start_ts - window <= ts <= start_ts
            ]
            latest = max(matched, key=lambda item: item[0]) if matched else None
            if latest is not None:
                if any(
                    other_index != index
                    and other_org == org_id
                    and latest[0] <= other_start < start_ts
                    for other_index, (other_start, _, other_org, _) in enumerate(user_segments)
                ):
                    continue
                from_org, message = latest[1], latest[2]
            else:
                if any(
                    other_org != org_id and other_start < start_ts < other_end
                    for other_start, other_end, other_org, _ in user_segments
                ):
                    continue
                previous = [
                    item
                    for candidate_index, item in enumerate(user_segments)
                    if candidate_index != index and item[1] <= start_ts
                ]
                if not previous:
                    continue
                prev = max(
                    previous,
                    key=lambda item: (
                        item[1], item[0], item[2], str(item[3].get("session_id") or "")
                    ),
                )
                if prev[2] == org_id:
                    continue
                from_org, message = prev[2], None
            out.append(
                {
                    "date": day,
                    "user_email": email,
                    "ts": start_ts,
                    "from_org": from_org,
                    "to_org": org_id,
                    "limit_driven": latest is not None,
                    "limit_kind": classify_limit(message) if latest else None,
                }
            )
    return sorted(out, key=lambda row: (row["user_email"], row["ts"]))


def merge_user_daily(
    day: dt.date,
    api_rows: list[Row],
    session_rows: list[Row],
    prompt_rows: list[Row],
    tool_rows: list[Row],
    subagent_rows: list[Row],
    error_rows: list[Row],
    model_rows: list[Row],
) -> list[Row]:
    api = _index_by_email(api_rows)
    sessions = _index_by_email(session_rows)
    prompts = _index_by_email(prompt_rows)
    tools = _index_by_email(tool_rows)
    subagents = _index_by_email(subagent_rows)
    errors = _index_by_email(error_rows)
    models: dict[str, dict[str, int]] = defaultdict(dict)
    for r in model_rows:
        email = _email(r)
        model = _clamp(str(r.get("model") or ""), _MODEL_MAX)
        if email and model:
            models[email][model] = models[email].get(model, 0) + _int(r.get("requests"))

    emails = set(api) | set(sessions) | set(prompts) | set(tools) | set(subagents) | set(errors)
    out: list[Row] = []
    for email in sorted(emails):
        a = api.get(email, {})
        out.append(
            {
                "date": day,
                "user_email": email,
                "sessions": _int(sessions.get(email, {}).get("sessions")),
                "prompts": _int(prompts.get(email, {}).get("prompts")),
                "cost_usd": _num(a.get("cost_usd")),
                "input_tokens": _int(a.get("input_tokens")),
                "output_tokens": _int(a.get("output_tokens")),
                "cache_read_tokens": _int(a.get("cache_read_tokens")),
                "cache_creation_tokens": _int(a.get("cache_creation_tokens")),
                "tool_calls": _int(tools.get(email, {}).get("tool_calls")),
                "subagents": _int(subagents.get(email, {}).get("subagents")),
                "api_errors": _int(errors.get(email, {}).get("api_errors")),
                "models_used": models.get(email, {}),
            }
        )
    return out


def build_model_daily(day: dt.date, model_rows: list[Row]) -> list[Row]:
    merged: dict[str, Row] = {}
    for r in model_rows:
        model = _clamp(str(r.get("model") or ""), _MODEL_MAX)
        if not model:
            continue
        m = merged.setdefault(
            model,
            {"date": day, "model": model, "requests": 0, "cost_usd": 0.0,
             "input_tokens": 0, "output_tokens": 0,
             "cache_read_tokens": 0, "cache_creation_tokens": 0},
        )
        m["requests"] += _int(r.get("requests"))
        m["cost_usd"] += _num(r.get("cost_usd"))
        for field in ("input_tokens", "output_tokens", "cache_read_tokens",
                      "cache_creation_tokens"):
            m[field] += _int(r.get(field))
    return list(merged.values())


def build_skill_daily(day: dt.date, invoke_rows: list[Row], result_rows: list[Row]) -> list[Row]:
    out: list[Row] = []
    invoke_merged: dict[tuple, Row] = {}
    for r in invoke_rows:
        if not (_email(r) and r.get("skill_name")):
            continue
        key = (_email(r), _clamp(str(r["skill_name"]), _SKILL_NAME_MAX))
        m = invoke_merged.setdefault(
            key,
            {
                "date": day,
                "skill_name": key[1],
                "plugin": _clamp(str(r.get("plugin") or ""), _SKILL_NAME_MAX),
                "user_email": key[0],
                "source": "slash_command",
                "invocations": 0,
                "successes": 0,
                "avg_duration_ms": 0.0,
            },
        )
        n = _int(r.get("invocations"))
        m["invocations"] += n
        m["successes"] += n  # hook pipeline has no success signal
        if not m["plugin"] and r.get("plugin"):
            m["plugin"] = _clamp(str(r["plugin"]), _SKILL_NAME_MAX)
    out.extend(invoke_merged.values())

    merged: dict[tuple, Row] = {}
    for r in result_rows:
        if not (_email(r) and r.get("skill_name")):
            continue
        key = (_email(r), _clamp(str(r["skill_name"]), _SKILL_NAME_MAX))
        m = merged.setdefault(
            key,
            {
                "date": day,
                "skill_name": key[1],
                "plugin": _clamp(str(r.get("plugin") or ""), _SKILL_NAME_MAX),
                "user_email": key[0],
                "source": "tool_invocation",
                "invocations": 0,
                "successes": 0,
                "_dur_weighted": 0.0,
            },
        )
        n = _int(r.get("invocations"))
        m["invocations"] += n
        if str(r.get("success") or "").strip().lower() in {"true", "1"}:
            m["successes"] += n
        m["_dur_weighted"] += _num(r.get("avg_duration_ms")) * n
        if not m["plugin"] and r.get("plugin"):
            m["plugin"] = _clamp(str(r["plugin"]), _SKILL_NAME_MAX)
    for m in merged.values():
        n = m["invocations"] or 1
        m["avg_duration_ms"] = m.pop("_dur_weighted") / n
        out.append(m)
    return out


def build_skill_token_daily(
    day: dt.date, turn_rows: list[Row], api_rows: list[Row]
) -> list[Row]:
    """Turn-attributed API spend per (skill, user) — APPROXIMATE by design.

    Each skill is credited the FULL totals of every (session, prompt) turn
    it appeared in; a turn that ran two skills credits both. The DataPrime
    groupby already collapses duplicate skill.result spans of one skill in
    one turn into a single row, so no extra dedup is needed here.
    """
    api: dict[tuple[str, str], Row] = {}
    for r in api_rows:
        sid = str(r.get("session_id") or "")
        pid = str(r.get("prompt_id") or "")
        if sid and pid:
            api[(sid, pid)] = r
    merged: dict[tuple[str, str], Row] = {}
    for r in turn_rows:
        email = _email(r)
        skill = _clamp(str(r.get("skill_name") or ""), _SKILL_NAME_MAX)
        sid = str(r.get("session_id") or "")
        pid = str(r.get("prompt_id") or "")
        if not (email and skill and sid and pid):
            continue
        m = merged.setdefault(
            (email, skill),
            {"date": day, "skill_name": skill, "user_email": email,
             "turns": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
        )
        a = api.get((sid, pid), {})
        m["turns"] += 1
        m["input_tokens"] += _int(a.get("input_tokens"))
        m["output_tokens"] += _int(a.get("output_tokens"))
        m["cost_usd"] += _num(a.get("cost_usd"))
    return list(merged.values())


def build_repo_daily(day: dt.date, repo_rows: list[Row], file_op_rows: list[Row]) -> list[Row]:
    READ_TOOLS = {"Read", "Glob", "Grep", "LS"}
    EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
    merged: dict[tuple, Row] = {}
    branch_counts: dict[tuple, dict[str, int]] = defaultdict(dict)
    for r in repo_rows:
        email, repo = _email(r), _clamp(str(r.get("repo") or ""), _REPO_MAX)
        if not (email and repo):
            continue
        key = (email, repo)
        m = merged.setdefault(
            key,
            {"date": day, "repo": repo, "user_email": email, "sessions": 0,
             "reads": 0, "edits": 0, "top_branch": ""},
        )
        n = _int(r.get("sessions"))
        m["sessions"] += n
        branch = _clamp(str(r.get("branch") or ""), _REPO_MAX)
        if branch:
            branch_counts[key][branch] = branch_counts[key].get(branch, 0) + n
    for r in file_op_rows:
        email, repo = _email(r), _clamp(str(r.get("repo") or ""), _REPO_MAX)
        if not (email and repo):
            continue
        key = (email, repo)
        m = merged.setdefault(
            key,
            {"date": day, "repo": repo, "user_email": email, "sessions": 0,
             "reads": 0, "edits": 0, "top_branch": ""},
        )
        tool = str(r.get("tool") or "")
        if tool in READ_TOOLS:
            m["reads"] += _int(r.get("ops"))
        elif tool in EDIT_TOOLS:
            m["edits"] += _int(r.get("ops"))
    for key, m in merged.items():
        if branch_counts.get(key):
            m["top_branch"] = max(branch_counts[key].items(), key=lambda kv: kv[1])[0]
    return list(merged.values())


def build_context_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        path = _clamp(str(r.get("file_path") or ""), 500)
        if not path:
            continue
        memory_type = _clamp(str(r.get("memory_type") or ""), 40)
        m = merged.setdefault(
            (path, memory_type),
            {"date": day, "file_path": path, "memory_type": memory_type, "sessions_loaded": 0},
        )
        m["sessions_loaded"] += _int(r.get("sessions_loaded"))
    return list(merged.values())


_IMPACT_MAP: dict[tuple[str, str], str] = {
    ("claude_code.lines_of_code.count", "added"): "loc_added",
    ("claude_code.lines_of_code.count", "removed"): "loc_removed",
    ("claude_code.commit.count", ""): "commits",
    ("claude_code.pull_request.count", ""): "prs",
    ("claude_code.active_time.total", "user"): "active_user_seconds",
    ("claude_code.active_time.total", "cli"): "active_cli_seconds",
    ("claude_code.code_edit_tool.decision", "accept"): "edit_accepts",
    ("claude_code.code_edit_tool.decision", "reject"): "edit_rejects",
    ("claude_code.session.count", "fresh"): "sessions_fresh",
    ("claude_code.session.count", "resume"): "sessions_resume",
    ("claude_code.session.count", "continue"): "sessions_continue",
}


def build_impact_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    merged: dict[str, Row] = {}
    for r in rows:
        email = _email(r)
        col = _IMPACT_MAP.get((str(r.get("metric") or ""), str(r.get("metric_type") or "")))
        if not (email and col):
            continue
        m = merged.setdefault(
            email,
            {"date": day, "user_email": email, "loc_added": 0, "loc_removed": 0, "commits": 0,
             "prs": 0, "active_user_seconds": 0, "active_cli_seconds": 0, "edit_accepts": 0,
             "edit_rejects": 0, "sessions_fresh": 0, "sessions_resume": 0, "sessions_continue": 0},
        )
        m[col] += _int(r.get("total"))
    return list(merged.values())


_REPO_IMPACT_MAP: dict[tuple[str, str], str] = {
    ("claude_code.lines_of_code.count", "added"): "loc_added",
    ("claude_code.lines_of_code.count", "removed"): "loc_removed",
    ("claude_code.commit.count", ""): "commits",
    ("claude_code.pull_request.count", ""): "prs_created",
}


def build_repo_impact_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        email, repo = _email(r), _clamp(str(r.get("repo") or ""), _REPO_MAX)
        col = _REPO_IMPACT_MAP.get(
            (str(r.get("metric") or ""), str(r.get("metric_type") or ""))
        )
        if not (email and repo and col):
            continue
        m = merged.setdefault(
            (email, repo),
            {"date": day, "repo": repo, "user_email": email,
             "loc_added": 0, "loc_removed": 0, "commits": 0, "prs_created": 0},
        )
        m[col] += _int(r.get("total"))
    return list(merged.values())


def build_mcp_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, server_name) — deliberately NOT per transport.

    A *failed* mcp.connection span usually carries no `claude.mcp.transport_type`
    tag (there was no negotiated transport to report), so keying rows by
    (server, transport) scattered a server's failures into a phantom
    transport="" row, separate from the transport="stdio" row holding its
    successful connections. The failure_rate of each row was then meaningless:
    0.0 for the real row and 1.0 for the phantom, and neither equals the
    server's actual failure rate.

    `transport` survives as a *display* column, resolved to the server's most
    frequent non-empty transport for the day (or "" if none was ever reported).
    This still satisfies the daily_mcp_stats unique constraint
    (date, server_name, transport) — one row per server per day is trivially
    unique on the wider key — so no migration is needed.
    """
    merged: dict[str, Row] = {}
    transport_events: dict[str, dict[str, int]] = defaultdict(dict)
    for r in rows:
        server = _clamp(str(r.get("server_name") or ""), _SERVER_NAME_MAX)
        if not server:
            continue
        m = merged.setdefault(
            server,
            {"date": day, "server_name": server, "transport": "", "connections": 0,
             "failures": 0, "disconnects": 0, "avg_connect_ms": 0.0, "_conn_weighted": 0.0},
        )
        n = _int(r.get("events"))
        status = str(r.get("status") or "")
        if status == "connected":
            m["connections"] += n
            m["_conn_weighted"] += _num(r.get("avg_ms")) * n
        elif status == "failed":
            m["failures"] += n
        elif status == "disconnected":
            m["disconnects"] += n
        transport = _clamp(str(r.get("transport") or ""), 40)
        if transport:
            t = transport_events[server]
            t[transport] = t.get(transport, 0) + n
    for server, m in merged.items():
        n = m["connections"] or 1
        m["avg_connect_ms"] = m.pop("_conn_weighted") / n
        if transport_events.get(server):
            m["transport"] = max(transport_events[server].items(), key=lambda kv: kv[1])[0]
    return list(merged.values())


def build_mcp_user_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (date, server_name, user_email), mapping status the same
    way `build_mcp_daily` does: connected -> connections, failed -> failures.
    disconnected is dropped here — the per-user detail page only needs
    connections/failures, unlike the server-level DailyMcpStats row.
    """
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        server = _clamp(str(r.get("server_name") or ""), _SERVER_NAME_MAX)
        email = _email(r)
        if not (server and email):
            continue
        m = merged.setdefault(
            (server, email),
            {"date": day, "server_name": server, "user_email": email,
             "connections": 0, "failures": 0},
        )
        n = _int(r.get("events"))
        status = str(r.get("status") or "")
        if status == "connected":
            m["connections"] += n
        elif status == "failed":
            m["failures"] += n
    return list(merged.values())


def _tool_identity(r: Row) -> tuple[str, str] | None:
    """(tool_name, mcp_server_name) for a tool.result group, or None if unnamed.

    MCP rows (tool_name == 'mcp_tool') are re-keyed to the real
    (claude.mcp.tool_name, claude.mcp.server_name); built-ins keep server "".
    """
    raw_tool = str(r.get("tool_name") or "")
    if not raw_tool:
        return None
    if raw_tool == "mcp_tool":
        tool = _clamp(str(r.get("mcp_tool_name") or "") or raw_tool, _TOOL_NAME_MAX)
        server = _clamp(str(r.get("mcp_server_name") or ""), _TOOL_NAME_MAX)
        return tool, server
    return _clamp(raw_tool, _TOOL_NAME_MAX), ""


def build_tool_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (tool_name, mcp_server_name) from tool.result groupings.

    MCP rows (tool_name == 'mcp_tool') are re-keyed to the real
    (claude.mcp.tool_name, claude.mcp.server_name); built-in tools keep
    mcp_server_name="". A success value that is neither true nor false
    counts toward `calls` only — rate denominators are successes+failures.
    """
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        ident = _tool_identity(r)
        if ident is None:
            continue
        tool, server = ident
        m = merged.setdefault(
            (tool, server),
            {"date": day, "tool_name": tool, "mcp_server_name": server,
             "calls": 0, "successes": 0, "failures": 0, "accepts": 0,
             "rejects": 0, "_dur_weighted": 0.0},
        )
        n = _int(r.get("calls"))
        m["calls"] += n
        success = str(r.get("success") or "").strip().lower()
        if success in {"true", "1"}:
            m["successes"] += n
        elif success in {"false", "0"}:
            m["failures"] += n
        decision = str(r.get("decision") or "").strip().lower()
        if decision.startswith("accept"):
            m["accepts"] += n
        elif decision.startswith("reject"):
            m["rejects"] += n
        m["_dur_weighted"] += _num(r.get("avg_duration_ms")) * n
    for m in merged.values():
        n = m["calls"] or 1
        m["avg_duration_ms"] = m.pop("_dur_weighted") / n
    return list(merged.values())


def build_user_tool_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (user_email, tool_name, mcp_server_name) from tool.result."""
    merged: dict[tuple[str, str, str], Row] = {}
    for r in rows:
        email = _email(r)
        ident = _tool_identity(r)
        if not email or ident is None:
            continue
        tool, server = ident
        m = merged.setdefault(
            (email, tool, server),
            {"date": day, "user_email": email, "tool_name": tool,
             "mcp_server_name": server, "calls": 0, "failures": 0,
             "accepts": 0, "rejects": 0},
        )
        n = _int(r.get("calls"))
        m["calls"] += n
        if str(r.get("success") or "").strip().lower() in {"false", "0"}:
            m["failures"] += n
        decision = str(r.get("decision") or "").strip().lower()
        if decision.startswith("accept"):
            m["accepts"] += n
        elif decision.startswith("reject"):
            m["rejects"] += n
    return list(merged.values())


def build_user_command_daily(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (user_email, command family) from Bash tool summaries.

    The raw summary exists only inside this loop: it is reduced to a closed
    family name and a boolean, and never stored on the output. `sessions` is
    the MAX over the raw rows of a family, a lower bound, since summing
    distinct counts across raw tokens would double-count a session.
    """
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        email = _email(r)
        if not email:
            continue
        summary = r.get("summary")
        family = command_family(summary)
        m = merged.setdefault(
            (email, family),
            {"date": day, "user_email": email, "family": family,
             "calls": 0, "prod_hint_calls": 0, "sessions": 0},
        )
        n = _int(r.get("calls"))
        m["calls"] += n
        if prod_hint(summary):
            m["prod_hint_calls"] += n
        m["sessions"] = max(m["sessions"], _int(r.get("sessions")))
    return list(merged.values())


def _by_sid(rows: list[Row]) -> dict[str, Row]:
    return {_session_id_of(r): r for r in rows if _session_id_of(r)}


def _latest_end_by_sid(rows: list[Row]) -> dict[str, Row]:
    """Like `_by_sid`, but a session with several stop rows keeps the latest.

    A resumed session emits a `session.stop` per turn; which row a plain
    last-wins dict kept depended on query row order.
    """
    out: dict[str, Row] = {}
    for r in rows:
        sid = _session_id_of(r)
        if not sid:
            continue
        new = _parse_ts(r.get("ended_at"))
        kept = _parse_ts(out[sid].get("ended_at")) if sid in out else None
        if sid not in out or (new is not None and (kept is None or new > kept)):
            out[sid] = r
    return out


SESSION_METRIC_FIELDS = (
    "ended_at",
    "cost_usd",
    "input_tokens",
    "output_tokens",
    "prompts",
    "tool_calls",
    "api_errors",
)


def build_session_metrics(
    session_ids: set[str] | None,
    end_rows: list[Row],
    api_rows: list[Row],
    tool_rows: list[Row],
    prompt_rows: list[Row],
    error_rows: list[Row],
) -> dict[str, Row]:
    """Per-session end timestamp + activity totals, keyed by session_id.

    `session_ids=None` means "every session that appears in these rows";
    passing a set restricts the output to those ids (used by the unfinished
    -session sweep, which only wants repairs for sessions it already knows).
    """
    ends = _latest_end_by_sid(end_rows)
    api = _by_sid(api_rows)
    tools = _by_sid(tool_rows)
    prompts = _by_sid(prompt_rows)
    errors = _by_sid(error_rows)
    seen = set(ends) | set(api) | set(tools) | set(prompts) | set(errors)
    if session_ids is not None:
        seen &= session_ids
    out: dict[str, Row] = {}
    for sid in seen:
        a = api.get(sid, {})
        out[sid] = {
            "ended_at": _parse_ts(ends.get(sid, {}).get("ended_at")),
            "cost_usd": _num(a.get("cost_usd")),
            "input_tokens": _int(a.get("input_tokens")),
            "output_tokens": _int(a.get("output_tokens")),
            "prompts": _int(prompts.get(sid, {}).get("prompts")),
            "tool_calls": _int(tools.get(sid, {}).get("tool_calls")),
            "api_errors": _int(errors.get(sid, {}).get("api_errors")),
        }
    return out


def _dominant_models(model_rows: list[Row]) -> dict[str, str]:
    """sid -> the model with the most api.request rows for that session.

    Candidates whose model is empty or "unknown" (case-insensitively) are
    never eligible — that is the literal placeholder session.start emits for
    a default-model session, so it can never be a genuine dominant model.
    Ties broken deterministically by (requests, model) so the winner is
    stable across re-observations and across dict/row ordering.
    """
    best: dict[str, tuple[int, str]] = {}
    for r in model_rows:
        sid = _session_id_of(r)
        model = _clamp(str(r.get("model") or ""), _MODEL_MAX)
        if not sid or not model or model.strip().lower() == "unknown":
            continue
        requests = _int(r.get("requests"))
        candidate = (requests, model)
        if sid not in best or candidate > best[sid]:
            best[sid] = candidate
    return {sid: model for sid, (_requests, model) in best.items()}


def build_session_summaries(
    meta_rows: list[Row],
    end_rows: list[Row],
    api_rows: list[Row],
    tool_rows: list[Row],
    prompt_rows: list[Row],
    error_rows: list[Row],
    *,
    model_rows: list[Row],
) -> list[Row]:
    metrics = build_session_metrics(
        None, end_rows, api_rows, tool_rows, prompt_rows, error_rows
    )
    dominant_models = _dominant_models(model_rows)
    zero: Row = dict.fromkeys(SESSION_METRIC_FIELDS, 0)
    zero["ended_at"] = None
    out: list[Row] = []
    for r in meta_rows:
        sid = _session_id_of(r)
        if not sid:
            continue
        meta_model = _clamp(str(r.get("model") or ""), _MODEL_MAX)
        if meta_model.strip().lower() in {"", "unknown"}:
            model = dominant_models.get(sid, "")
        else:
            model = meta_model
        out.append(
            {
                "session_id": sid,
                "user_email": _email(r),
                "user_name": _clamp(str(r.get("user_name") or ""), 200),
                "repo": _clamp(str(r.get("repo") or ""), _REPO_MAX),
                "branch": _clamp(str(r.get("branch") or ""), _REPO_MAX),
                "model": model,
                "terminal_type": _clamp(str(r.get("terminal_type") or ""), 40),
                "started_at": _parse_ts(r.get("started_at")),
                **metrics.get(sid, zero),
            }
        )
    return out


_DOMINANCE_RATIO = 2.0


def build_model_consistency_daily(day: dt.date, turn_rows: list[Row]) -> list[Row]:
    from app.services.model_names import FAMILIES, normalize_model

    rank = {f: i for i, f in enumerate(FAMILIES)}

    per_session: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    owner: dict[str, str] = {}
    for r in turn_rows:
        sid = str(r.get("session_id") or "")
        email = _email(r)
        if not sid or not email:
            continue
        owner[sid] = email
        family, _version = normalize_model(str(r.get("model") or ""))
        per_session[sid][family] += _int(r.get("prompts"))

    stats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    dominant: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for sid, families in per_session.items():
        total_prompts = sum(families.values())
        if total_prompts <= 0:
            continue  # no user turns -- not a real session for this metric
        email = owner[sid]
        stats[email]["sessions"] += 1
        ranked = sorted(families.items(), key=lambda kv: kv[1], reverse=True)
        top_family, top_prompts = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0
        if runner_up == 0 or top_prompts >= runner_up * _DOMINANCE_RATIO:
            stats[email]["single_model_sessions"] += 1
            dominant[email][top_family] += 1

    out: list[Row] = []
    for email in sorted(stats):
        fams = dominant.get(email, {})
        out.append(
            {
                "date": day,
                "user_email": email,
                "sessions": stats[email]["sessions"],
                "single_model_sessions": stats[email]["single_model_sessions"],
                "dominant_family": (
                    min(fams, key=lambda k: (-fams[k], rank.get(k, len(FAMILIES))))
                    if fams
                    else ""
                ),
            }
        )
    return out


_PR_URL_RE = re.compile(r"^https://github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)$")
_PR_URL_MAX = 500
_PG_INT_MAX = 2**31


def build_pull_requests(rows: list[Row]) -> list[Row]:
    """One row per PR url from `pr.created` spans.

    The hook can fire more than once for a PR (retries, re-runs), so duplicates
    collapse to the earliest sighting. Rows with no github.com pull-request url,
    no session, no parseable timestamp (`created_at` is NOT NULL) or an
    out-of-range number are dropped: span tags are client-supplied, so the url
    is rebuilt in canonical lowercase form and every value is bounded to what
    the columns hold, rather than letting one bad span fail the day's job.
    """
    by_url: dict[str, Row] = {}
    for r in rows:
        raw_url = _clamp(str(r.get("pr_url") or "").strip(), _PR_URL_MAX + 1)
        session_id = str(r.get("session_id") or "").strip()
        created_at = _parse_ts(r.get("created_at"))
        match = _PR_URL_RE.match(raw_url) if len(raw_url) <= _PR_URL_MAX else None
        if match is None or not session_id or created_at is None:
            continue
        owner, name, url_number = match.groups()
        pr_url = f"https://github.com/{owner.lower()}/{name.lower()}/pull/{url_number}"
        raw_number = r.get("number")
        number = _int(raw_number) if raw_number not in (None, "") else int(url_number)
        if not 0 < number < _PG_INT_MAX:
            continue
        row: Row = {
            "pr_url": pr_url,
            "repo": _clamp(str(r.get("repo") or "").strip() or f"{owner}/{name}", 300),
            "number": number,
            "title": _clamp(str(r.get("title") or "").strip(), 300),
            "head_branch": _clamp(str(r.get("head_branch") or "").strip(), 300),
            "base_branch": _clamp(str(r.get("base_branch") or "").strip(), 300),
            "created_at": created_at,
            "session_id": _clamp(session_id, 100),
            "user_email": _clamp(_email(r), 320),
            "github_login": _clamp(str(r.get("github_login") or "").strip(), 100),
            "source": _clamp(str(r.get("source") or "").strip(), 10),
        }
        current = by_url.get(pr_url)
        if current is None or created_at < current["created_at"]:
            if current is not None:
                for field in ("title", "head_branch", "base_branch"):
                    row[field] = row[field] or current[field]
            by_url[pr_url] = row
        else:
            for field in ("title", "head_branch", "base_branch"):
                current[field] = current[field] or row[field]
    return list(by_url.values())


def _session_id_of(r: Row) -> str:
    return _clamp(str(r.get("session_id") or "").strip(), 100)


def build_session_model_usage(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per (session, model) for the spans of `day`, every session kept.

    `rows` come from a [day, day+1) window, so each span lands in exactly one
    day's rows. Rows that collide on the unique (date, session_id, model) key,
    e.g. after clamping, are summed rather than left to fail the insert.
    """
    merged: dict[tuple[str, str], Row] = {}
    for r in rows:
        sid = _session_id_of(r)
        if not sid:
            continue
        model = _clamp(str(r.get("model") or "").strip() or "unknown", 100)
        row = merged.setdefault(
            (sid, model),
            {
                "date": day, "session_id": sid, "model": model,
                "requests": 0, "cost_usd": 0.0,
                "input_tokens": 0, "output_tokens": 0,
                "cache_read_tokens": 0, "cache_creation_tokens": 0,
            },
        )
        row["requests"] += _int(r.get("requests"))
        row["cost_usd"] += _num(r.get("cost_usd"))
        for field in ("input_tokens", "output_tokens", "cache_read_tokens",
                      "cache_creation_tokens"):
            row[field] += _int(r.get(field))
    return list(merged.values())


def build_session_counts(
    day: dt.date, prompt_rows: list[Row], tool_rows: list[Row], error_rows: list[Row]
) -> list[Row]:
    """One row per session: the prompts, tool calls and API errors of `day` alone."""
    merged: dict[str, Row] = {}
    for field, rows in (
        ("prompts", prompt_rows), ("tool_calls", tool_rows), ("api_errors", error_rows)
    ):
        for r in rows:
            sid = _session_id_of(r)
            if not sid:
                continue
            row = merged.setdefault(
                sid,
                {"date": day, "session_id": sid, "prompts": 0, "tool_calls": 0, "api_errors": 0},
            )
            row[field] += _int(r.get(field))
    return list(merged.values())


def build_session_activity(day: dt.date, rows: list[Row]) -> list[Row]:
    """One row per session for `day`: `user` and `cli` active-time seconds, rounded."""
    seconds: dict[str, dict[str, float]] = {}
    for r in rows:
        sid = _session_id_of(r)
        kind = str(r.get("metric_type") or "").strip().lower()
        if not sid or kind not in ("user", "cli"):
            continue
        per_kind = seconds.setdefault(sid, {"user": 0.0, "cli": 0.0})
        per_kind[kind] += _num(r.get("seconds"))
    return [
        {
            "date": day,
            "session_id": sid,
            "active_user_seconds": int(round(v["user"])),
            "active_cli_seconds": int(round(v["cli"])),
        }
        for sid, v in seconds.items()
    ]
