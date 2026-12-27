"""Pure rules for the security posture board.

No database access: callers fetch the counts, these functions only compute.
"""

import datetime as dt
from dataclasses import dataclass
from typing import Any

from app.services.command_family import WATCHLIST

SENSITIVE: frozenset[str] = frozenset(WATCHLIST) - {"git", "gh"}
CRED: frozenset[str] = frozenset({"security", "op", "vault", "base64", "openssl"})
NET: frozenset[str] = frozenset({"curl", "wget", "nc", "scp", "rsync", "ssh"})

SPIKE_FACTOR = 5.0
SPIKE_MIN_CALLS = 50
SPIKE_ALLOW_ZERO_BASELINE = False
ESTABLISHED_MIN_DAYS = 10
WEEK_DAYS = 7
BASELINE_DAYS = 56
LOOKBACK_DAYS = 30
MIN_BASELINE_DAYS = 28
TEAM_MIN_MEMBERS = 5
CATCH_ALL_SHARE = 0.5
HEATMAP_TEAMS = 8
HEATMAP_FAMILIES = 9
DEACTIVATION_GRACE_DAYS = 2
MCP_MIN_HISTORY_DAYS = 56
RARE_SERVER_MAX_USERS = 2

Finding = dict[str, Any]
Calls = dict[tuple[str, str], int]  # (email, family) -> call count
Teams = dict[str, set[str]]  # team name -> active member emails


@dataclass(frozen=True)
class Window:
    week_start: dt.date
    week_end: dt.date
    baseline_start: dt.date
    baseline_end: dt.date
    lookback_start: dt.date
    baseline_ok: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "week_start": self.week_start.isoformat(),
            "week_end": self.week_end.isoformat(),
            "baseline_start": self.baseline_start.isoformat(),
            "baseline_end": self.baseline_end.isoformat(),
            "lookback_start": self.lookback_start.isoformat(),
            "baseline_ok": self.baseline_ok,
        }


def board_window(until: dt.date, earliest: dt.date | None, latest: dt.date | None) -> Window | None:
    if latest is None or earliest is None or until < earliest:
        return None
    end = min(until, latest)
    week_start = end - dt.timedelta(days=WEEK_DAYS - 1)
    baseline_end = week_start - dt.timedelta(days=1)
    return Window(
        week_start=week_start,
        week_end=end,
        baseline_start=baseline_end - dt.timedelta(days=BASELINE_DAYS - 1),
        baseline_end=baseline_end,
        lookback_start=end - dt.timedelta(days=LOOKBACK_DAYS - 1),
        baseline_ok=earliest <= week_start - dt.timedelta(days=MIN_BASELINE_DAYS),
    )


def make_finding(
    *,
    rule: str,
    area: str,
    severity: str,
    title: str,
    detail: str,
    evidence: dict[str, Any],
    entity_type: str,
    entity_key: str,
    week_end: dt.date,
    id_key: str | None = None,
) -> Finding:
    return {
        "id": f"{rule}:{id_key or entity_key}:{week_end.isoformat()}",
        "rule": rule,
        "area": area,
        "severity": severity,
        "title": title,
        "detail": detail,
        "evidence": evidence,
        "entity_type": entity_type,
        "entity_key": entity_key,
    }


def command_spike(
    week: Calls, base: Calls, established: set[str], week_end: dt.date
) -> list[Finding]:
    baseline_weeks = BASELINE_DAYS / WEEK_DAYS
    out: list[Finding] = []
    for (email, family), calls in sorted(week.items()):
        if family not in SENSITIVE or calls < SPIKE_MIN_CALLS:
            continue
        base_calls = base.get((email, family), 0)
        if base_calls > 0:
            mean = base_calls / baseline_weeks
            if calls < SPIKE_FACTOR * mean:
                continue
            ratio: float | None = round(calls / mean, 1)
            new = False
            detail = (
                f"{email} ran {family} {calls} times this week against a weekly mean of "
                f"{round(mean, 1)} over the baseline, {ratio} times higher."
            )
        elif SPIKE_ALLOW_ZERO_BASELINE and email in established:
            mean = 0.0
            ratio = None
            new = True
            detail = (
                f"{email} ran {family} {calls} times this week "
                "with no calls in the baseline (weekly mean 0)."
            )
        else:
            continue
        out.append(
            make_finding(
                rule="command_spike",
                area="commands",
                severity="medium",
                title="Sudden jump",
                detail=detail,
                evidence={
                    "family": family,
                    "week_calls": calls,
                    "baseline_weekly_mean": round(mean, 1),
                    "ratio": ratio,
                    "new": new,
                },
                entity_type="user",
                entity_key=email,
                week_end=week_end,
                id_key=f"{email}|{family}",
            )
        )
    return out


def credential_tool_first_use(
    week: Calls, base: Calls, established: set[str], week_end: dt.date
) -> list[Finding]:
    out: list[Finding] = []
    for (email, family), calls in sorted(week.items()):
        if family not in CRED or email not in established or calls < 1:
            continue
        if base.get((email, family), 0) > 0:
            continue
        out.append(
            make_finding(
                rule="credential_tool_first_use",
                area="commands",
                severity="medium",
                title="First credential-tool use",
                detail=f"{email} ran {family} {calls} times this week and never in the baseline.",
                evidence={"family": family, "week_calls": calls},
                entity_type="user",
                entity_key=email,
                week_end=week_end,
                id_key=f"{email}|{family}",
            )
        )
    return out


def credential_plus_network(
    week_daily: dict[tuple[str, dt.date], set[str]], week_end: dt.date
) -> list[Finding]:
    per_user: dict[str, dict[str, set[Any]]] = {}
    for (email, day), families in week_daily.items():
        cred = families & CRED
        net = families & NET
        if not cred or not net:
            continue
        acc = per_user.setdefault(email, {"days": set(), "cred": set(), "net": set()})
        acc["days"].add(day)
        acc["cred"] |= cred
        acc["net"] |= net
    out: list[Finding] = []
    for email in sorted(per_user):
        acc = per_user[email]
        days = sorted(d.isoformat() for d in acc["days"])
        cred_f, net_f = sorted(acc["cred"]), sorted(acc["net"])
        out.append(
            make_finding(
                rule="credential_plus_network",
                area="commands",
                severity="medium",
                title="Credential + network, same day",
                detail=(
                    f"{email} used credential tools ({', '.join(cred_f)}) and network tools "
                    f"({', '.join(net_f)}) on the same day, on {len(days)} day(s) this week."
                ),
                evidence={"days": days, "cred_families": cred_f, "net_families": net_f},
                entity_type="user",
                entity_key=email,
                week_end=week_end,
            )
        )
    return out


def split_teams(groups: Teams, active_total: int) -> Teams:
    """Drop catch-all groups (e.g. "everyone"): they say nothing about peers."""
    return {
        name: members
        for name, members in groups.items()
        if len(members) < CATCH_ALL_SHARE * active_total
    }


def team_outlier(week: Calls, base: Calls, teams: Teams, week_end: dt.date) -> list[Finding]:
    hits: dict[tuple[str, str], tuple[int, set[str]]] = {}
    for name, members in teams.items():
        if len(members) < TEAM_MIN_MEMBERS:
            continue
        for family in SENSITIVE:
            users = [m for m in members if week.get((m, family), 0) > 0]
            if len(users) != 1:
                continue
            if any(base.get((m, family), 0) > 0 for m in members):
                continue
            email = users[0]
            _, names = hits.setdefault((email, family), (week[(email, family)], set()))
            names.add(name)
    out: list[Finding] = []
    for (email, family), (calls, names) in sorted(hits.items()):
        out.append(
            make_finding(
                rule="team_outlier",
                area="commands",
                severity="low",
                title="Odd one out",
                detail=(
                    f"{email} is the only person in {', '.join(sorted(names))} who ran {family} "
                    f"this week ({calls} calls), and nobody on the team ran it in the baseline."
                ),
                evidence={"family": family, "week_calls": calls, "teams": sorted(names)},
                entity_type="user",
                entity_key=email,
                week_end=week_end,
                id_key=f"{email}|{family}",
            )
        )
    return out


def outlier_cells(findings: list[Finding]) -> set[tuple[str, str]]:
    return {
        (team, f["evidence"]["family"])
        for f in findings
        if f["rule"] == "team_outlier"
        for team in f["evidence"]["teams"]
    }


def heatmap(
    week: Calls, teams: Teams, active_emails: set[str], outliers: set[tuple[str, str]]
) -> dict[str, Any]:
    fleet: dict[str, int] = {}
    for (_, family), calls in week.items():
        if family in SENSITIVE and calls > 0:
            fleet[family] = fleet.get(family, 0) + calls
    ranked = sorted(fleet, key=lambda f: (-fleet[f], f))
    families = ranked[:HEATMAP_FAMILIES]
    if "security" in fleet and "security" not in families:
        families[-1] = "security"

    def team_total(members: set[str]) -> int:
        return sum(c for (e, f), c in week.items() if e in members and f in SENSITIVE)

    def row(team: str | None, members: set[str], size: int) -> dict[str, Any]:
        cells = []
        for family in families:
            per_user = [week.get((m, family), 0) for m in members]
            cells.append(
                {
                    "family": family,
                    "calls": sum(per_user),
                    "users": sum(1 for c in per_user if c > 0),
                    "outlier": team is not None and (team, family) in outliers,
                }
            )
        return {"team": team, "members": size, "cells": cells}

    named = sorted(teams, key=lambda t: (-team_total(teams[t]), t))[:HEATMAP_TEAMS]
    rows = [row(t, teams[t], len(teams[t])) for t in named]
    in_team = set().union(*teams.values()) if teams else set()
    loose = active_emails - in_team
    rows.append(row(None, loose, len(loose)))
    return {"families": families, "rows": rows}


def csv_set(value: str) -> frozenset[str]:
    return frozenset(p for p in (part.strip().lower() for part in value.split(",")) if p)


@dataclass(frozen=True)
class AccountActivity:
    org_requests: dict[str, int]
    days: frozenset[dt.date]


def external_account(
    active: dict[str, AccountActivity],
    known_orgs: set[str],
    directory_emails: set[str],
    internal_domains: frozenset[str],
    org_list_updated_at: str | None,
    week_end: dt.date,
    *,
    allowed_emails: frozenset[str] = frozenset(),
) -> list[Finding]:
    known = {o.strip().lower() for o in known_orgs}
    directory = {e.strip().lower() for e in directory_emails}
    allowed = {e.strip().lower() for e in allowed_emails}
    merged: dict[str, tuple[dict[str, int], set[dt.date]]] = {}
    for raw, activity in active.items():
        email = raw.strip().lower()
        orgs, days = merged.setdefault(email, ({}, set()))
        for org, n in activity.org_requests.items():
            key = org.strip().lower()
            orgs[key] = orgs.get(key, 0) + n
        days |= activity.days
    out: list[Finding] = []
    for email in sorted(merged):
        if email in allowed:
            continue
        orgs, days = merged[email]
        domain = email.rpartition("@")[2]
        conditions: list[str] = []
        if domain not in internal_domains:
            conditions.append("external_domain")
        unknown = sorted(o for o in orgs if o not in known) if known else []
        if unknown:
            conditions.append("unknown_org")
        if email not in directory:
            conditions.append("no_directory_record")
        if not conditions:
            continue
        seen = sorted(days)
        out.append(
            make_finding(
                rule="external_account",
                area="identity",
                severity="high" if conditions[0] != "no_directory_record" else "medium",
                title="External account",
                detail=(
                    f"{email} was active in the last 30 days and matches: {', '.join(conditions)}."
                ),
                evidence={
                    "domain": domain,
                    "conditions": conditions,
                    "org_ids": [o[:8] for o in unknown],
                    "requests": sum(orgs.values()),
                    "days_active": len(seen),
                    "first_seen": seen[0].isoformat() if seen else None,
                    "last_seen": seen[-1].isoformat() if seen else None,
                    "org_list_updated_at": org_list_updated_at,
                },
                entity_type="user",
                entity_key=email,
                week_end=week_end,
            )
        )
    return out


def active_after_deactivation(
    deactivated: dict[str, dt.datetime | None],
    activity_days: dict[str, set[dt.date]],
    window: Window,
) -> list[Finding]:
    out: list[Finding] = []
    for email in sorted(deactivated):
        when = deactivated[email]
        if when is None:
            continue
        cutoff = when.date() + dt.timedelta(days=DEACTIVATION_GRACE_DAYS)
        after = sorted(
            d
            for d in activity_days.get(email, set())
            if d > cutoff and window.lookback_start <= d <= window.week_end
        )
        if not after:
            continue
        out.append(
            make_finding(
                rule="active_after_deactivation",
                area="identity",
                severity="high",
                title="Active after deactivation",
                detail=(
                    f"{email} was deactivated on {when.date().isoformat()} but was active on "
                    f"{len(after)} day(s) after the {DEACTIVATION_GRACE_DAYS}-day grace period."
                ),
                evidence={
                    "deactivated_at": when.isoformat(),
                    "first_after": after[0].isoformat(),
                    "last_after": after[-1].isoformat(),
                },
                entity_type="user",
                entity_key=email,
                week_end=window.week_end,
            )
        )
    return out


def mcp_history_ok(earliest: dt.date | None, window: Window) -> bool:
    return earliest is not None and earliest <= window.week_start - dt.timedelta(
        days=MCP_MIN_HISTORY_DAYS
    )


def new_mcp_servers(
    first_seen: dict[str, dt.date],
    sources: dict[str, str],
    week_users: dict[str, int],
    earliest: dt.date | None,
    window: Window,
) -> list[Finding]:
    if not mcp_history_ok(earliest, window):
        return []
    out: list[Finding] = []
    for name in sorted(first_seen):
        seen = first_seen[name]
        if not window.week_start <= seen <= window.week_end:
            continue
        users = week_users.get(name, 0)
        source = sources.get(name, "cli")
        out.append(
            make_finding(
                rule="new_mcp_server",
                area="mcp",
                severity="low",
                title="New MCP server",
                detail=(
                    f"MCP server {name} was first seen on {seen.isoformat()} "
                    f"({users} user(s) this week, via {source})."
                ),
                evidence={"first_seen": seen.isoformat(), "users": users, "source": source},
                entity_type="server",
                entity_key=name,
                week_end=window.week_end,
            )
        )
    return out


def external_code(
    repo_people: dict[str, set[str]],
    pr_repos: list[tuple[str, str]],
    internal_owners: frozenset[str],
) -> dict[str, Any]:
    internal = {o.strip().lower() for o in internal_owners}

    def split(repo: str) -> tuple[str, str] | None:
        name = repo.strip()
        owner, slash, rest = name.partition("/")
        owner = owner.strip().lower()
        return (owner, f"{owner}/{rest}") if slash and owner else None

    repos: dict[str, set[str]] = {}
    prs: dict[str, int] = {}
    people: dict[str, set[str]] = {}
    unknown: set[str] = set()
    for repo, emails in repo_people.items():
        parts = split(repo)
        if parts is None:
            unknown.add(repo.strip())
            continue
        owner, key = parts
        if owner in internal:
            continue
        repos.setdefault(owner, set()).add(key)
        people.setdefault(owner, set()).update(e.strip().lower() for e in emails)
    for repo, email in pr_repos:
        parts = split(repo)
        if parts is None:
            continue
        owner, key = parts
        if owner in internal:
            continue
        repos.setdefault(owner, set()).add(key)
        prs[owner] = prs.get(owner, 0) + 1
        people.setdefault(owner, set()).add(email.strip().lower())
    owners = [
        {
            "owner": o,
            "repos": len(repos[o]),
            "prs": prs.get(o, 0),
            "people": len(people[o]),
        }
        for o in sorted(repos, key=lambda o: (-len(repos[o]), o))
    ]
    return {
        "repos": sum(len(v) for v in repos.values()),
        "prs": sum(prs.values()),
        "owners": owners,
        "unknown_owner_repos": len(unknown),
    }
