"""Computed findings: the stateless rules engine behind /api/findings.

Every request recomputes findings from the rollup tables for the requested
window — nothing is persisted. Each rule compares the selected window
against an EQUAL-LENGTH previous window (the Slack digest convention; see
integrations/slack/digest.py for why the windows must be the same length).
Rules return [] on empty data and never raise for missing rows.

RULES is the registry: four category functions, each
(db, since, until) -> list[finding dict]. Tasks appending a rule add its
thresholds as module-level constants below — v1 has no threshold config.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    DailyCoworkHookStats,
    DailyCoworkMcpStats,
    DailyCoworkMcpToolStats,
    DailyCoworkUserStats,
    DailyImpactStats,
    DailySkillStats,
    DailyToolStats,
    DailyUserStats,
    SessionSummary,
)
from app.services.analytics import mcp_health
from app.services.model_names import OUTDATED_VERSIONS, normalize_model
from app.services.multi_seat import multi_seat_report
from app.services.seats import seat_adoption
from app.services.skills_agg import skill_rows

Finding = dict[str, Any]
RuleFn = Callable[[Session, dt.date, dt.date], list[Finding]]

COST_FINDING_RULES: frozenset[str] = frozenset({
    "user_cost_spike", "expensive_session", "poor_cache_ratio",
    "desktop_mcp_tool_anomaly", "second_seat_removable",
})


def withhold_cost_findings(payload: dict) -> dict:
    """Remove cost-bearing findings and rebuild the severity summary."""
    kept = [f for f in payload["findings"] if f["rule"] not in COST_FINDING_RULES]
    summary = {"high": 0, "medium": 0, "low": 0}
    for finding in kept:
        summary[finding["severity"]] += 1
    return {"findings": kept, "summary": summary}

UNUSED_SKILL_MIN_PRIOR = 5
DECLINING_SKILL_MIN_PRIOR = 10
DECLINING_SKILL_DROP = 0.7            # fires at >= 70% drop
FAILING_SKILL_MIN_INVOCATIONS = 5
FAILING_SKILL_RATE = 0.5              # success rate below this fires
SLOW_SKILL_MIN_INVOCATIONS = 5
SLOW_SKILL_FACTOR = 2.0

MCP_FAILURE_RATE = 0.2
MCP_MIN_ATTEMPTS = 10
MCP_DISCONNECT_RATE = 0.3
MCP_MIN_CONNECTIONS = 10
MCP_SLOW_CONNECT_MS = 5000.0
MCP_TOOL_FAILURE_RATE = 0.2
MCP_TOOL_MIN_EVALUATED = 10
DESKTOP_MCP_TOOL_MIN_PRIOR_CALLS = 10
DESKTOP_MCP_TOOL_COST_FACTOR = 3.0
DESKTOP_MCP_TOOL_COST_FLOOR_USD = 5.0

COST_SPIKE_FACTOR = 2.0
COST_SPIKE_FLOOR_USD = 50.0
COST_SPIKE_HIGH_FACTOR = 3.0
COST_SPIKE_HIGH_FLOOR_USD = 150.0
COST_BASELINE_MIN_USD = 1.0
CACHE_RATIO_MIN = 0.3
CACHE_MIN_COST_USD = 20.0
EXPENSIVE_SESSION_USD = 50.0
EXPENSIVE_SESSION_CAP = 10

IDLE_SAMPLE_CAP = 25
ERROR_SPIKE_FACTOR = 3.0
ERROR_SPIKE_MIN = 10
FLEET_ERROR_SPIKE_MIN = 50
EDIT_REJECT_RATE = 0.5
EDIT_MIN_DECISIONS = 20
HOOK_BLOCKING_RATE = 0.1
HOOK_MIN_EXECUTIONS = 10

OUTDATED_MODEL_MIN_REQUESTS = 100     # below this, the percentage is noise
OUTDATED_MODEL_HIGH_SHARE = 0.75      # > this share of requests -> high
OUTDATED_MODEL_MEDIUM_SHARE = 0.25    # >= this share -> medium, else low

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _prev_window(since: dt.date, until: dt.date) -> tuple[dt.date, dt.date]:
    """Window before [since, until] with as many dates as it has completed days.

    Today has no rollup yet, so a window ending today is compared as if it ended
    yesterday.
    """
    yesterday = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)
    length = max((min(until, yesterday) - since).days, 0)
    prev_until = since - dt.timedelta(days=1)
    return prev_until - dt.timedelta(days=length), prev_until


def _finding(
    *,
    rule: str,
    category: str,
    severity: str,
    title: str,
    detail: str,
    evidence: dict[str, Any],
    entity_type: str,
    entity_key: str,
) -> Finding:
    suffix = f":{entity_key}" if entity_key else ""
    return {
        "id": f"{rule}{suffix}",
        "rule": rule,
        "category": category,
        "severity": severity,
        "title": title,
        "detail": detail,
        "evidence": evidence,
        "entity": {"type": entity_type, "key": entity_key},
    }


def _skill_window(db: Session, since: dt.date, until: dt.date) -> dict[str, dict]:
    return {
        r["skill_name"]: r
        for r in skill_rows(
            db, DailySkillStats.date >= since, DailySkillStats.date <= until
        )
    }


def skills_findings(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    cur = _skill_window(db, since, until)
    prev = _skill_window(db, *_prev_window(since, until))
    out: list[Finding] = []
    for name, p in prev.items():
        cur_inv = int(cur.get(name, {}).get("invocations", 0))
        prev_inv = int(p["invocations"])
        if prev_inv >= UNUSED_SKILL_MIN_PRIOR and cur_inv == 0:
            out.append(_finding(
                rule="unused_skill", category="skills", severity="medium",
                title=f"Skill '{name}' went unused",
                detail=(f"{prev_inv} invocations in the previous window, "
                        "none in the selected one."),
                evidence={"prev_invocations": prev_inv, "invocations": 0},
                entity_type="skill", entity_key=name,
            ))
        elif (prev_inv >= DECLINING_SKILL_MIN_PRIOR and cur_inv > 0
              and cur_inv <= prev_inv * (1 - DECLINING_SKILL_DROP)):
            out.append(_finding(
                rule="declining_skill", category="skills", severity="low",
                title=f"Skill '{name}' usage dropped sharply",
                detail=f"{prev_inv} invocations before, {cur_inv} now.",
                evidence={"prev_invocations": prev_inv, "invocations": cur_inv},
                entity_type="skill", entity_key=name,
            ))
    for name, c in cur.items():
        inv = int(c["invocations"])
        if ("tool_invocation" in c["sources"]
                and inv >= FAILING_SKILL_MIN_INVOCATIONS
                and float(c["success_rate"]) < FAILING_SKILL_RATE):
            failed = inv - int(c["successes"])
            out.append(_finding(
                rule="failing_skill", category="skills", severity="high",
                title=f"Skill '{name}' failing {failed / inv:.0%} of invocations",
                detail=f"{failed} of {inv} invocations failed in the selected window.",
                evidence={"invocations": inv, "successes": int(c["successes"]),
                          "success_rate": float(c["success_rate"])},
                entity_type="skill", entity_key=name,
            ))
        prev_row = prev.get(name)
        if (prev_row is not None and inv >= SLOW_SKILL_MIN_INVOCATIONS
                and int(prev_row["invocations"]) >= SLOW_SKILL_MIN_INVOCATIONS
                and float(prev_row["avg_duration_ms"]) > 0
                and float(c["avg_duration_ms"])
                > SLOW_SKILL_FACTOR * float(prev_row["avg_duration_ms"])):
            out.append(_finding(
                rule="slow_skill", category="skills", severity="low",
                title=f"Skill '{name}' slowed down",
                detail=(f"Average duration {float(c['avg_duration_ms']):.0f} ms vs "
                        f"{float(prev_row['avg_duration_ms']):.0f} ms previously."),
                evidence={"avg_duration_ms": float(c["avg_duration_ms"]),
                          "prev_avg_duration_ms": float(prev_row["avg_duration_ms"]),
                          "invocations": inv},
                entity_type="skill", entity_key=name,
            ))
    return out


def _desktop_mcp_servers(db: Session, since: dt.date, until: dt.date) -> list[dict]:
    """Desktop mirror of analytics.mcp_health's per-server summary."""
    rows = db.execute(
        select(
            DailyCoworkMcpStats.server_name,
            func.sum(DailyCoworkMcpStats.connections),
            func.sum(DailyCoworkMcpStats.failures),
            func.sum(DailyCoworkMcpStats.disconnects),
            func.sum(DailyCoworkMcpStats.avg_ms * DailyCoworkMcpStats.connections),
        )
        .where(DailyCoworkMcpStats.date >= since, DailyCoworkMcpStats.date <= until)
        .group_by(DailyCoworkMcpStats.server_name)
    ).all()
    out: list[dict] = []
    for name, conns, fails, disc, weighted in rows:
        conns_i, fails_i = int(conns or 0), int(fails or 0)
        total = conns_i + fails_i
        out.append({
            "server_name": str(name),
            "connections": conns_i,
            "failures": fails_i,
            "disconnects": int(disc or 0),
            "failure_rate": round(fails_i / total, 4) if total else 0.0,
            "avg_connect_ms": float(weighted or 0.0) / conns_i if conns_i else 0.0,
        })
    return out


def _mcp_tool_failures(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    rows = db.execute(
        select(
            DailyToolStats.mcp_server_name,
            DailyToolStats.tool_name,
            func.sum(DailyToolStats.successes),
            func.sum(DailyToolStats.failures),
            func.sum(DailyToolStats.calls),
        )
        .where(
            DailyToolStats.mcp_server_name != "",
            DailyToolStats.date >= since,
            DailyToolStats.date <= until,
        )
        .group_by(DailyToolStats.mcp_server_name, DailyToolStats.tool_name)
    ).all()
    out: list[Finding] = []
    for server, tool, succ, fails, calls in rows:
        succ_i, fails_i = int(succ or 0), int(fails or 0)
        evaluated = succ_i + fails_i
        if evaluated < MCP_TOOL_MIN_EVALUATED:
            continue
        rate = fails_i / evaluated
        if rate >= MCP_TOOL_FAILURE_RATE:
            out.append(_finding(
                rule="mcp_tool_failures", category="mcp", severity="high",
                title=f"MCP tool '{server}.{tool}' failing {rate:.0%} of calls (CLI)",
                detail=f"{fails_i} of {evaluated} evaluated calls failed.",
                evidence={"server_name": str(server), "tool_name": str(tool),
                          "calls": int(calls or 0), "failures": fails_i,
                          "failure_rate": round(rate, 4)},
                entity_type="mcp_server", entity_key=f"cli:{server}:{tool}",
            ))
    return out


def _cowork_mcp_tool_window(
    db: Session, since: dt.date, until: dt.date
) -> dict[tuple[str, str], tuple[int, float]]:
    return {
        (str(server), str(tool)): (int(calls or 0), float(cost or 0.0))
        for server, tool, calls, cost in db.execute(
            select(
                DailyCoworkMcpToolStats.server_name,
                DailyCoworkMcpToolStats.tool_name,
                func.sum(DailyCoworkMcpToolStats.calls),
                func.sum(DailyCoworkMcpToolStats.cost_usd),
            )
            .where(
                DailyCoworkMcpToolStats.date >= since,
                DailyCoworkMcpToolStats.date <= until,
            )
            .group_by(
                DailyCoworkMcpToolStats.server_name, DailyCoworkMcpToolStats.tool_name
            )
        )
    }


def _desktop_mcp_tool_anomalies(
    db: Session, since: dt.date, until: dt.date
) -> list[Finding]:
    cur = _cowork_mcp_tool_window(db, since, until)
    prev = _cowork_mcp_tool_window(db, *_prev_window(since, until))
    out: list[Finding] = []
    for (server, tool), (prev_calls, prev_cost) in prev.items():
        cur_calls, cur_cost = cur.get((server, tool), (0, 0.0))
        key = f"desktop:{server}:{tool}"
        if prev_calls >= DESKTOP_MCP_TOOL_MIN_PRIOR_CALLS and cur_calls == 0:
            out.append(_finding(
                rule="desktop_mcp_tool_anomaly", category="mcp", severity="low",
                title=f"Desktop MCP tool '{server}.{tool}' went quiet",
                detail=f"{prev_calls} calls in the previous window, none now.",
                evidence={"server_name": server, "tool_name": tool,
                          "prev_calls": prev_calls, "calls": 0},
                entity_type="mcp_server", entity_key=key,
            ))
        elif (prev_cost > 0 and cur_cost >= DESKTOP_MCP_TOOL_COST_FLOOR_USD
              and cur_cost >= DESKTOP_MCP_TOOL_COST_FACTOR * prev_cost):
            out.append(_finding(
                rule="desktop_mcp_tool_anomaly", category="mcp", severity="low",
                title=f"Desktop MCP tool '{server}.{tool}' cost spiked",
                detail=f"${cur_cost:.2f} this window vs ${prev_cost:.2f} before.",
                evidence={"server_name": server, "tool_name": tool,
                          "cost_usd": round(cur_cost, 2),
                          "prev_cost_usd": round(prev_cost, 2), "calls": cur_calls},
                entity_type="mcp_server", entity_key=key,
            ))
    return out


def mcp_findings(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    out: list[Finding] = []
    platforms = (
        ("cli", "CLI", mcp_health(db, since, until)["servers"]),
        ("desktop", "Desktop", _desktop_mcp_servers(db, since, until)),
    )
    for platform, label, servers in platforms:
        for s in servers:
            name = str(s["server_name"])
            conns, fails = int(s["connections"]), int(s["failures"])
            attempts = conns + fails
            key = f"{platform}:{name}"
            if attempts >= MCP_MIN_ATTEMPTS and float(s["failure_rate"]) >= MCP_FAILURE_RATE:
                out.append(_finding(
                    rule="mcp_connection_failures", category="mcp", severity="high",
                    title=(f"MCP server '{name}' failing "
                           f"{float(s['failure_rate']):.0%} of connections ({label})"),
                    detail=f"{fails} failures out of {attempts} connection attempts.",
                    evidence={"platform": platform, "connections": conns,
                              "failures": fails,
                              "failure_rate": float(s["failure_rate"])},
                    entity_type="mcp_server", entity_key=key,
                ))
            if (conns >= MCP_MIN_CONNECTIONS
                    and int(s["disconnects"]) >= MCP_DISCONNECT_RATE * conns):
                out.append(_finding(
                    rule="mcp_disconnect_churn", category="mcp", severity="medium",
                    title=f"MCP server '{name}' disconnecting frequently ({label})",
                    detail=f"{s['disconnects']} disconnects across {conns} connections.",
                    evidence={"platform": platform, "connections": conns,
                              "disconnects": int(s["disconnects"])},
                    entity_type="mcp_server", entity_key=key,
                ))
            if conns >= 1 and float(s["avg_connect_ms"]) > MCP_SLOW_CONNECT_MS:
                out.append(_finding(
                    rule="mcp_slow_connect", category="mcp", severity="low",
                    title=f"MCP server '{name}' slow to connect ({label})",
                    detail=f"Average connect time {float(s['avg_connect_ms']):.0f} ms.",
                    evidence={"platform": platform,
                              "avg_connect_ms": float(s["avg_connect_ms"])},
                    entity_type="mcp_server", entity_key=key,
                ))
    out.extend(_mcp_tool_failures(db, since, until))
    out.extend(_desktop_mcp_tool_anomalies(db, since, until))
    return out


def _user_costs(db: Session, since: dt.date, until: dt.date) -> dict[str, float]:
    """Per-user cost, CLI + Desktop summed (the seats-page convention)."""
    costs: dict[str, float] = {}
    for model in (DailyUserStats, DailyCoworkUserStats):
        rows = db.execute(
            select(model.user_email, func.sum(model.cost_usd))
            .where(model.date >= since, model.date <= until)
            .group_by(model.user_email)
        ).all()
        for email, cost in rows:
            costs[str(email)] = costs.get(str(email), 0.0) + float(cost or 0.0)
    return costs


def cost_findings(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    out: list[Finding] = []
    cur = _user_costs(db, since, until)
    prev = _user_costs(db, *_prev_window(since, until))
    for email, cost in cur.items():
        base = prev.get(email, 0.0)
        if base < COST_BASELINE_MIN_USD:
            continue  # brand-new spender: no baseline, not a spike
        severity: str | None = None
        if cost >= COST_SPIKE_HIGH_FLOOR_USD and cost >= COST_SPIKE_HIGH_FACTOR * base:
            severity = "high"
        elif cost >= COST_SPIKE_FLOOR_USD and cost >= COST_SPIKE_FACTOR * base:
            severity = "medium"
        if severity is not None:
            out.append(_finding(
                rule="user_cost_spike", category="cost", severity=severity,
                title=f"{email} cost {cost / base:.1f}x vs the previous window",
                detail=f"${cost:.2f} this window vs ${base:.2f} before (CLI + Desktop).",
                evidence={"cost_usd": round(cost, 2), "prev_cost_usd": round(base, 2),
                          "factor": round(cost / base, 2)},
                entity_type="user", entity_key=email,
            ))
    rows = db.execute(
        select(
            DailyUserStats.user_email,
            func.sum(DailyUserStats.input_tokens),
            func.sum(DailyUserStats.cache_read_tokens),
            func.sum(DailyUserStats.cost_usd),
        )
        .where(DailyUserStats.date >= since, DailyUserStats.date <= until)
        .group_by(DailyUserStats.user_email)
    ).all()
    for email, inp, cache_read, cost in rows:
        inp_i, cache_i = int(inp or 0), int(cache_read or 0)
        cost_f = float(cost or 0.0)
        denom = inp_i + cache_i
        if (cost_f >= CACHE_MIN_COST_USD and denom > 0
                and cache_i / denom < CACHE_RATIO_MIN):
            out.append(_finding(
                rule="poor_cache_ratio", category="cost", severity="low",
                title=f"{email} has a low prompt-cache hit ratio",
                detail=(f"Cache reads cover {cache_i / denom:.0%} of input tokens "
                        f"across ${cost_f:.2f} of CLI spend."),
                evidence={"cache_read_tokens": cache_i, "input_tokens": inp_i,
                          "cache_ratio": round(cache_i / denom, 4),
                          "cost_usd": round(cost_f, 2)},
                entity_type="user", entity_key=str(email),
            ))
    started_lo = dt.datetime.combine(since, dt.time.min)
    started_hi = dt.datetime.combine(until + dt.timedelta(days=1), dt.time.min)
    sessions = db.execute(
        select(SessionSummary)
        .where(
            SessionSummary.started_at >= started_lo,
            SessionSummary.started_at < started_hi,
            SessionSummary.cost_usd >= EXPENSIVE_SESSION_USD,
        )
        .order_by(SessionSummary.cost_usd.desc(), SessionSummary.session_id)
        .limit(EXPENSIVE_SESSION_CAP)
    ).scalars().all()
    for s in sessions:
        out.append(_finding(
            rule="expensive_session", category="cost", severity="low",
            title=f"Session by {s.user_email or 'unknown'} cost ${s.cost_usd:.2f}",
            detail=f"Repo {s.repo or 'unknown'}, {s.prompts} prompts.",
            evidence={"cost_usd": round(s.cost_usd, 2), "user_email": s.user_email,
                      "repo": s.repo, "prompts": s.prompts},
            entity_type="session", entity_key=s.session_id,
        ))
    return out


def _active_emails(members: list[dict]) -> set[str]:
    """Users with any activity — CLI sessions or Desktop requests."""
    return {
        str(m["email"])
        for m in members
        if int(m["sessions"]) > 0 or int(m["desktop_requests"]) > 0
    }


def adoption_findings(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    out: list[Finding] = []
    p_since, p_until = _prev_window(since, until)

    cur_active = _active_emails(seat_adoption(db, since, until)["members"])
    prev_active = _active_emails(seat_adoption(db, p_since, p_until)["members"])
    idle = sorted(prev_active - cur_active)
    if idle:
        out.append(_finding(
            rule="went_idle", category="adoption", severity="medium",
            title=f"{len(idle)} user{'s' if len(idle) != 1 else ''} went idle",
            detail=("Active in the previous window (CLI or Desktop), "
                    "no activity in this one."),
            evidence={"count": len(idle), "users": idle[:IDLE_SAMPLE_CAP]},
            entity_type="fleet", entity_key="",
        ))

    def _errors(w_since: dt.date, w_until: dt.date) -> dict[str, int]:
        return {
            str(email): int(errors or 0)
            for email, errors in db.execute(
                select(DailyUserStats.user_email, func.sum(DailyUserStats.api_errors))
                .where(DailyUserStats.date >= w_since, DailyUserStats.date <= w_until)
                .group_by(DailyUserStats.user_email)
            )
        }

    cur_err = _errors(since, until)
    prev_err = _errors(p_since, p_until)
    for email, n in sorted(cur_err.items()):
        if n >= ERROR_SPIKE_MIN and n >= ERROR_SPIKE_FACTOR * prev_err.get(email, 0):
            out.append(_finding(
                rule="api_error_spike", category="adoption", severity="medium",
                title=f"{email} hit {n} API errors",
                detail=(f"vs {prev_err.get(email, 0)} in the previous window "
                        "(CLI only — Desktop errors are not collected)."),
                evidence={"api_errors": n, "prev_api_errors": prev_err.get(email, 0)},
                entity_type="user", entity_key=email,
            ))
    fleet_cur, fleet_prev = sum(cur_err.values()), sum(prev_err.values())
    if fleet_cur >= FLEET_ERROR_SPIKE_MIN and fleet_cur >= ERROR_SPIKE_FACTOR * fleet_prev:
        out.append(_finding(
            rule="api_error_spike", category="adoption", severity="medium",
            title=f"Fleet-wide API errors spiked to {fleet_cur}",
            detail=(f"vs {fleet_prev} in the previous window "
                    "(CLI only — Desktop errors are not collected)."),
            evidence={"api_errors": fleet_cur, "prev_api_errors": fleet_prev},
            entity_type="fleet", entity_key="",
        ))

    impact_rows = db.execute(
        select(
            DailyImpactStats.user_email,
            func.sum(DailyImpactStats.edit_accepts),
            func.sum(DailyImpactStats.edit_rejects),
        )
        .where(DailyImpactStats.date >= since, DailyImpactStats.date <= until)
        .group_by(DailyImpactStats.user_email)
    ).all()
    for email, acc, rej in impact_rows:
        acc_i, rej_i = int(acc or 0), int(rej or 0)
        decisions = acc_i + rej_i
        if decisions >= EDIT_MIN_DECISIONS and rej_i > EDIT_REJECT_RATE * decisions:
            out.append(_finding(
                rule="high_edit_reject", category="adoption", severity="low",
                title=f"{email} rejects most suggested edits",
                detail=f"{rej_i} of {decisions} edit decisions were rejections.",
                evidence={"edit_accepts": acc_i, "edit_rejects": rej_i,
                          "reject_rate": round(rej_i / decisions, 4)},
                entity_type="user", entity_key=str(email),
            ))

    hook_rows = db.execute(
        select(
            DailyCoworkHookStats.hook_name,
            func.sum(DailyCoworkHookStats.executions),
            func.sum(DailyCoworkHookStats.blocking_errors),
        )
        .where(DailyCoworkHookStats.date >= since, DailyCoworkHookStats.date <= until)
        .group_by(DailyCoworkHookStats.hook_name)
    ).all()
    for hook, execs, blocking in hook_rows:
        execs_i, blocking_i = int(execs or 0), int(blocking or 0)
        if execs_i >= HOOK_MIN_EXECUTIONS and blocking_i >= HOOK_BLOCKING_RATE * execs_i:
            out.append(_finding(
                rule="hook_blocking_errors", category="adoption", severity="medium",
                title=f"Hook '{hook}' raising blocking errors (Desktop)",
                detail=f"{blocking_i} blocking errors across {execs_i} executions.",
                evidence={"executions": execs_i, "blocking_errors": blocking_i},
                entity_type="hook", entity_key=str(hook),
            ))
    return out


def model_findings(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    """Users leaning on genuinely outdated model versions.

    Severity tracks RELIANCE (share of the user's requests), not presence: a
    single stray call on an old model is not the same problem as living on one.
    `OUTDATED_VERSIONS` is a deny-list, so a model released after it was last
    edited is never reported as outdated.

    One finding per USER, never per (user, version) -- `_finding()` builds its
    id from rule + entity_key, so a multi-version user would otherwise produce
    two findings sharing one id.
    """
    rows = db.execute(
        select(DailyUserStats.user_email, DailyUserStats.models_used)
        .where(DailyUserStats.date >= since, DailyUserStats.date <= until)
    ).all()

    totals: dict[str, int] = defaultdict(int)
    outdated: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for email, models_used in rows:
        for raw, count in (models_used or {}).items():
            _family, version = normalize_model(raw)
            totals[str(email)] += int(count)
            if version in OUTDATED_VERSIONS:
                outdated[str(email)][version] += int(count)

    out: list[Finding] = []
    for email in sorted(outdated):
        total = totals[email]
        if total < OUTDATED_MODEL_MIN_REQUESTS:
            continue
        versions = dict(outdated[email])
        stale = sum(versions.values())
        share = stale / total
        if share > OUTDATED_MODEL_HIGH_SHARE:
            severity = "high"
        elif share >= OUTDATED_MODEL_MEDIUM_SHARE:
            severity = "medium"
        else:
            severity = "low"
        top = max(versions, key=lambda v: versions[v])
        out.append(_finding(
            rule="outdated_model", category="adoption", severity=severity,
            title=f"{email} ran {share:.0%} of requests on {top}",
            detail=(f"{stale:,} of {total:,} requests used an outdated model "
                    f"version. Newer versions are available."),
            evidence={"versions": versions, "outdated_requests": stale,
                      "total_requests": total, "share": round(share, 4)},
            entity_type="user", entity_key=email,
        ))
    return out


def _second_seat_verdict_label(verdict: str, seat: dict[str, Any] | None = None) -> str:
    labels = {
        "remove_never_used": lambda _seat: "never used",
        "remove_idle": lambda value: f"idle since {value['last_used']}",
        "remove_low_use": lambda value: f"at {value['share_pct']:.1f}% of usage",
    }
    if verdict not in labels:
        raise ValueError(f"unknown second-seat verdict: {verdict}")
    return labels[verdict](seat or {})


def multi_seat_findings(db: Session, since: dt.date, until: dt.date) -> list[Finding]:
    settings = get_settings()
    report = multi_seat_report(
        db, until, settings.multi_seat_idle_days, settings.multi_seat_low_share_pct
    )
    seats = [
        {"email": person["email"], **seat}
        for person in report["people"] for seat in person["seats"]
        if (seat["verdict"] or "").startswith("remove_")
    ]
    return [
        _finding(
            rule="second_seat_removable", category="adoption", severity="low",
            title=(
                f"{'New: ' if seat['is_new'] else ''}{seat['email']}: second seat on "
                f"{seat['team_name']} {_second_seat_verdict_label(seat['verdict'], seat)}"
            ),
            detail=seat["reason"],
            evidence={key: value for key, value in seat.items() if key != "email"},
            entity_type="seat", entity_key=f"{seat['email']}:{seat['org_id']}",
        )
        for seat in seats
    ]


RULES: list[RuleFn] = [
    skills_findings, mcp_findings, cost_findings, adoption_findings, multi_seat_findings,
    model_findings
]


def compute_findings(db: Session, since: dt.date, until: dt.date) -> dict:
    findings: list[Finding] = []
    for rule in RULES:
        findings.extend(rule(db, since, until))
    findings.sort(key=lambda f: (_SEVERITY_ORDER[f["severity"]], f["category"], f["id"]))
    summary = {"high": 0, "medium": 0, "low": 0}
    for f in findings:
        summary[f["severity"]] += 1
    return {"findings": findings, "summary": summary}
