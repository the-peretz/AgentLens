"""Load fictional activity into a migrated, empty demo database with python -m app.demo."""

import datetime as dt
import os
from collections import Counter, defaultdict
from random import Random
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import models as m
from app.db import get_engine
from app.rollup.runner import JOBS

PEOPLE = (
    "Demo Viewer",
    "Mira Vale",
    "Kai Reed",
    "Ellis Birch",
    "Nico Gale",
    "Jo Bell",
    "Ira Snow",
    "Ari Lane",
    "Sky Finch",
    "Noa Moss",
    "Ash Day",
    "Remy West",
)
GROUPS = ("Platform", "Product")
ORG = "Example Studio"
ORG_ID = str(UUID(int=1))
MODELS = ("claude-sonnet-4-6", "claude-opus-4-8", "claude-haiku-4-5")
REPOS = ("example/catalog", "example/checkout", "example/portal", "example/search")
SKILLS = ("review", "write-tests", "release-notes", "profile", "refactor", "explain")
CHANGES = (
    "Handle empty search results",
    "Cache product metadata",
    "Add pagination tests",
    "Simplify filters",
    "Improve keyboard navigation",
    "Refresh preview cards",
)


def demo_today() -> dict:
    """Simulate the live tile independently of the 30 completed UTC days."""
    now = dt.datetime.now(dt.UTC)
    sessions = 1 + now.hour * 2 + now.minute // 30
    return {
        "active_users": min(10, 1 + sessions // 3),
        "sessions": sessions,
        "cost_usd": round(1.72 * sessions, 2),
        "as_of": now.isoformat().replace("+00:00", "Z"),
        "live_unavailable": False,
    }


def _roster(db, now):
    db.add(m.ClaudeOrg(org_uuid=ORG_ID, team_name=ORG, updated_at=now))
    for group in GROUPS:
        db.add(m.ScimGroup(scim_id=group, display_name=group, updated_at=now))
    members = []
    for i, name in enumerate(PEOPLE):
        email = name.split()[0].lower() + "@example.org"
        member = dict(
            email=email,
            name=name,
            role="admin" if i == 0 else "member",
            seat_tier="premium" if i < 5 else "standard",
        )
        members.append(member)
        db.add(m.OrgMember(**member, status="active", org_name=ORG, updated_at=now))
        db.add(
            m.MemberSnapshot(
                **member,
                status="active",
                org_name=ORG,
                upload_id="demo",
                uploaded_at=now - dt.timedelta(days=31),
            )
        )
        db.add(m.ScimUser(scim_id=email, email=email, user_name=email, updated_at=now))
        db.add(m.ScimGroupMember(group_scim_id=GROUPS[i % 2], user_scim_id=email))
    return members


def _usage(requests, price):
    return dict(
        input_tokens=requests * 1450,
        output_tokens=requests * 360,
        cache_read_tokens=requests * 8400,
        cache_creation_tokens=requests * 640,
        cost_usd=round(requests * price, 4),
    )


def _cli(db, day, i, member, rng, models, tools, servers):
    email = member["email"]
    key = dict(date=day, user_email=email)
    count = rng.randint(1, 5 if i < 5 else 3)
    model = rng.choice(MODELS[:2] if i < 5 else MODELS)
    repo = rng.choice(REPOS)
    number = (day.toordinal() % 10000) * 100 + i
    ticket = f"{'WEB' if i % 2 else 'API'}-{number}"
    branch = f"feature/{ticket}-update"
    pr = int(rng.random() < 0.55)
    totals = Counter()
    activity = Counter()
    start = dt.datetime.combine(day, dt.time(8, rng.randrange(60)))
    for j in range(count):
        sid = f"demo-{day}-{i}-{j}"
        started = start + dt.timedelta(hours=2 * j)
        prompts = rng.randint(4, 16)
        ended = started + dt.timedelta(minutes=4 * prompts)
        requests = prompts * 4
        usage = _usage(requests, (0.026, 0.062, 0.009)[MODELS.index(model)])
        models[model].update(requests=requests, **usage)
        errors = int(rng.random() < 0.07)
        totals.update(requests=requests, prompts=prompts, api_errors=errors, **usage)
        active = dict(active_user_seconds=82 * prompts, active_cli_seconds=115 * prompts)
        activity.update(active)
        db.add(
            m.SessionSummary(
                session_id=sid,
                user_email=email,
                user_name=member["name"],
                repo=repo,
                branch=branch,
                model=model,
                terminal_type="vscode" if i % 2 else "iterm2",
                started_at=started,
                ended_at=ended,
                prompts=prompts,
                tool_calls=prompts * 3,
                api_errors=errors,
                cost_usd=usage["cost_usd"],
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
            )
        )
        db.add(
            m.SessionModelUsage(date=day, session_id=sid, model=model, requests=requests, **usage)
        )
        db.add(m.SessionActivity(date=day, session_id=sid, **active))
        if pr and j == count - 1:
            db.add(
                m.ClaudePullRequest(
                    pr_url=f"https://github.com/{repo}/pull/{number}",
                    repo=repo,
                    number=number,
                    title=f"{ticket} {rng.choice(CHANGES)}",
                    head_branch=branch,
                    base_branch="main",
                    created_at=ended,
                    session_id=sid,
                    user_email=email,
                    github_login=f"example-dev-{i}",
                    source="cli",
                )
            )

    requests = totals.pop("requests")
    prompts = totals.pop("prompts")
    errors = totals.pop("api_errors")
    launches = rng.randint(0, count)
    db.add(
        m.DailyUserStats(
            **key,
            sessions=count,
            prompts=prompts,
            tool_calls=prompts * 3,
            subagents=launches,
            api_errors=errors,
            models_used={model: requests},
            **totals,
        )
    )
    db.add(
        m.DailyOrgUsage(
            **key,
            org_id=ORG_ID,
            requests=requests,
            cli_requests=requests,
            sessions=count,
            first_ts=start,
            last_ts=ended,
            **totals,
        )
    )
    db.add(
        m.DailyUserModelConsistency(
            **key, sessions=count, single_model_sessions=count, dominant_family=model.split("-")[1]
        )
    )
    diff = dict(loc_added=prompts * 5, loc_removed=prompts * 2, commits=count)
    db.add(
        m.DailyImpactStats(
            **key,
            **diff,
            **activity,
            prs=pr,
            edit_accepts=prompts,
            sessions_fresh=1,
            sessions_resume=count - 1,
        )
    )
    db.add(m.DailyRepoImpactStats(**key, **diff, repo=repo, prs_created=pr))
    db.add(
        m.DailyRepoStats(
            **key,
            repo=repo,
            top_branch=branch,
            sessions=count,
            reads=prompts - count,
            edits=prompts,
        )
    )
    skill = rng.choice(SKILLS)
    db.add(
        m.DailySkillStats(
            **key,
            skill_name=skill,
            plugin="studio",
            source="tool_invocation",
            invocations=count,
            successes=count - int(rng.random() < 0.06),
            avg_duration_ms=rng.randint(500, 5100),
        )
    )
    portion = dict(
        input_tokens=1450 * count,
        output_tokens=360 * count,
        cost_usd=totals["cost_usd"] * count / requests,
    )
    db.add(m.DailySkillTokenStats(**key, skill_name=skill, turns=count, **portion))
    if launches:
        agent = rng.choice(("Explore", "Plan", "general-purpose"))
        sub = dict(**key, repo=repo, launches=launches, sessions=launches)
        db.add(m.DailySubagentSessionStats(**sub))
        db.add(
            m.DailySubagentStats(
                **sub,
                subagent_type=agent,
                completed=launches,
                total_duration_ms=launches * rng.randint(8000, 90000),
            )
        )
        db.add(
            m.DailySubagentModelStats(
                **key,
                subagent_type=agent,
                model=model,
                attribution="exact",
                requests=launches,
                input_tokens=1450 * launches,
                output_tokens=360 * launches,
                cost_usd=totals["cost_usd"] * launches / requests,
            )
        )
    server = rng.choice(("issues", "docs", "design"))
    servers[server] += count
    db.add(m.DailyMcpUserStats(**key, server_name=server, connections=count))
    for tool, host, calls in (
        ("Read", "", prompts - count),
        ("Edit", "", prompts),
        ("Bash", "", prompts),
        ("search", server, count),
    ):
        failures = int(tool == "Bash" and rng.random() < 0.4)
        counts = dict(calls=calls, failures=failures, accepts=calls if tool == "Edit" else 0)
        tools[tool, host].update(counts)
        db.add(m.DailyUserToolStats(**key, tool_name=tool, mcp_server_name=host, **counts))
    family = rng.choice(("git", "gh", "docker", "kubectl", "aws", "curl", "ssh"))
    db.add(
        m.DailyUserCommandStats(
            **key,
            family=family,
            calls=prompts,
            sessions=count,
            prod_hint_calls=int(family in ("aws", "kubectl")),
        )
    )
    return Counter(code_sessions=count, file_edits=prompts, pull_requests=pr)


def _desktop(db, day, members, rng, summary):
    users = rng.sample(members[:10], rng.randint(2, 5)) + [members[10]]
    model = MODELS[0]
    total = 0
    for member in users:
        email = member["email"]
        prompts = rng.randint(3, 18)
        total += prompts
        summary[email].update(cowork_sessions=1, cowork_messages=prompts)
        key = dict(date=day, user_email=email)
        db.add(
            m.DailyCoworkUserStats(
                **key,
                session_ids_seen=1,
                prompts=prompts,
                requests=prompts * 2,
                models_used={model: prompts * 2},
                effort_mix={"medium": prompts * 2},
                speed_mix={"normal": prompts * 2},
                tool_calls=prompts,
                **_usage(prompts * 2, 0.026),
            )
        )
        db.add(
            m.DailyCoworkUserToolStats(**key, tool_name="search", results=prompts, accepted=prompts)
        )
        db.add(m.DailyCoworkUserMcpStats(**key, server_name="docs", connections=1))
        db.add(m.DailyCoworkUserHookStats(**key, hook_name="check-links", executions=prompts))
    db.add(
        m.DailyCoworkModelStats(
            date=day, model=model, requests=total * 2, **_usage(total * 2, 0.026)
        )
    )
    db.add(
        m.DailyCoworkToolStats(
            date=day,
            tool_name="search",
            results=total,
            decisions=total,
            accepted=total,
            successes=total,
            avg_duration_ms=245,
        )
    )
    db.add(m.DailyCoworkMcpStats(date=day, server_name="docs", connections=len(users), avg_ms=92))
    db.add(
        m.DailyCoworkMcpToolStats(
            date=day,
            server_name="docs",
            tool_name="search",
            calls=total,
            input_tokens=total * 1450,
            output_tokens=total * 360,
            cost_usd=total * 0.026,
        )
    )
    db.add(
        m.DailyCoworkHookStats(
            date=day,
            hook_name="check-links",
            hook_event="PostToolUse",
            executions=total,
            successes=total,
            avg_duration_ms=80,
        )
    )
    db.add(
        m.DailyCoworkPluginStats(
            date=day,
            plugin_name="studio",
            plugin_scope="user",
            loads=len(users),
            users=len(users),
            has_hooks=True,
            has_mcp=True,
            skill_path_count=6,
        )
    )


def _day(db, day, members, summary, last_active):
    rng = Random(day.toordinal())
    models, tools, servers = defaultdict(Counter), defaultdict(Counter), Counter()
    daily = defaultdict(Counter)
    for i, member in enumerate(members[:10]):
        if i and rng.random() < (0.65 if day.weekday() >= 5 else 0.21):
            continue
        daily[member["email"]] = _cli(db, day, i, member, rng, models, tools, servers)
    _desktop(db, day, members, rng, daily)
    for email, counts in daily.items():
        summary[email].update(days_active=1, **counts)
        last_active[email] = day
    for model, usage in models.items():
        db.add(m.DailyModelStats(date=day, model=model, **usage))
    for (tool, host), counts in tools.items():
        db.add(
            m.DailyToolStats(
                date=day,
                tool_name=tool,
                mcp_server_name=host,
                **counts,
                successes=counts["calls"] - counts["failures"],
                avg_duration_ms=rng.randint(50, 900),
            )
        )
    for server, count in servers.items():
        db.add(
            m.DailyMcpStats(
                date=day,
                server_name=server,
                transport="http",
                connections=count,
                disconnects=count,
                avg_connect_ms=rng.randint(50, 260),
            )
        )
    db.add(
        m.DailyContextStats(
            date=day,
            file_path="CLAUDE.md",
            memory_type="Project",
            sessions_loaded=sum(servers.values()),
        )
    )
    for job in JOBS:
        db.add(
            m.RollupRun(
                run_date=day,
                job=job,
                status="completed",
                completed_at=dt.datetime.combine(day + dt.timedelta(days=1), dt.time()),
            )
        )


def main() -> None:
    if os.environ.get("AGENTLENS_DEMO") != "true":
        raise SystemExit("Demo seeding requires AGENTLENS_DEMO=true.")
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    with Session(get_engine()) as db, db.begin():
        db.execute(text("CREATE TABLE IF NOT EXISTS agentlens_demo_marker (id integer primary key)"))
        if db.scalar(text("SELECT id FROM agentlens_demo_marker WHERE id=1")):
            return
        for table in m.Base.metadata.sorted_tables:
            if db.scalar(select(1).select_from(table).limit(1)):
                raise SystemExit("Refusing to expose existing application data as a demo.")
        db.execute(text("INSERT INTO agentlens_demo_marker(id) VALUES (1)"))
        members = _roster(db, now)
        summary: defaultdict[str, Counter[str]] = defaultdict(Counter)
        last_active: dict[str, dt.date] = {}
        for age in range(30, 0, -1):
            _day(db, now.date() - dt.timedelta(days=age), members, summary, last_active)
            db.flush()
        upload = m.ExtraUsageUpload(
            org_name=ORG, window_days=30, uploaded_at=now, row_count=len(members)
        )
        db.add(upload)
        db.flush()
        for member in members:
            email = member["email"]
            counts = summary[email]
            db.add(
                m.ExtraUsageRow(
                    **member,
                    upload_id=upload.id,
                    last_active=last_active.get(email),
                    spend_usd=round(max(0, counts["code_sessions"] - 40) * 0.72, 2),
                    **counts,
                )
            )
    print("Loaded 30 completed UTC days of fictional activity.")


def demo_recent(now):
    total = demo_today()["sessions"]
    return [
        dict(
            session_id=f"demo-today-{i}", user_email=PEOPLE[i % 10].split()[0].lower()+"@example.org",
            user_name=PEOPLE[i % 10], repo=REPOS[i % len(REPOS)], branch="main",
            model=MODELS[i % len(MODELS)], terminal_type="vscode",
            started_at=(dt.datetime.combine(now.date(), dt.time())+dt.timedelta(minutes=i*30)).isoformat(),
            ended_at=None, cost_usd=1.72, input_tokens=6800, output_tokens=920, prompts=3,
            tool_calls=6, api_errors=0, ticket_keys=[],
        )
        for i in reversed(range(total))
    ]


def demo_spans(summary):
    start = dt.datetime.fromisoformat(summary["started_at"])
    return [
        dict(op=op, ts=(start+dt.timedelta(seconds=i)).isoformat(),
             model=summary["model"] if i == 1 else None, tool_name="Read" if i == 2 else None,
             cost_usd=summary["cost_usd"] if i == 1 else None, skill_name=None,
             subagent_type=None, command_family=None)
        for i, op in enumerate(("session.start", "api.request", "tool.result"))
    ]


def demo_flow(skill, since, until):
    """The demo assigns one skill to each user's active day."""
    from fastapi import HTTPException
    from app.services.skill_flow import _top_n

    stats = m.DailySkillStats
    counts = defaultdict(Counter)
    with Session(get_engine()) as db:
        sessions = db.scalars(select(m.SessionSummary).where(
            m.SessionSummary.started_at >= dt.datetime.combine(since, dt.time()),
            m.SessionSummary.started_at <= dt.datetime.combine(until, dt.time.max),
        ))
        selected = set(db.execute(select(stats.date, stats.user_email).where(
            stats.skill_name == skill, stats.date.between(since, until)
        )).tuples())
        for row in sessions:
            if (row.started_at.date(), row.user_email) in selected:
                counts["model"][row.model] += 1
                counts["repo"][row.repo] += 1
        for tool in db.scalars(select(m.DailyUserToolStats).where(
            m.DailyUserToolStats.date.between(since, until)
        )):
            if (tool.date, tool.user_email) in selected:
                layer = "mcp" if tool.mcp_server_name else "tool"
                counts[layer][tool.mcp_server_name or tool.tool_name] += tool.calls
    turns = sum(counts["model"].values())
    if not turns:
        raise HTTPException(404, "No skill activity in this range")
    root = f"skill:{skill}"
    nodes = [dict(id=root, layer="skill", label=skill, value=turns)]
    for layer in ("model", "tool", "mcp", "repo"):
        nodes.extend(_top_n(counts[layer], layer))
    edges = [dict(source=root, target=n["id"], value=n["value"]) for n in nodes[1:]]
    return dict(skill_name=skill, nodes=nodes, edges=edges, turns=turns, approximate=True, truncated=False)


if __name__ == "__main__":
    main()
