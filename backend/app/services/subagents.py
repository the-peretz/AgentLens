"""Subagents tab: who launches which subagent types, how long they run, which
models they burn. Reads the `subagents` rollup tables.

Response shapes (all JSON-safe; every cost key is `cost_usd`, which the
CostRedactionMiddleware / MCP guard null for non-admins, and nothing is ever
ORDERED by cost, so the ranking cannot leak either):

subagent_overview(db, since, until, emails=None) -> {
  "kpis": {
    "launches": int, "completed": int,
    "active_users": int,               # users with >= 1 launch
    "pct_of_active_users": float|null, # 0-100, 1 decimal; denominator = users
    "sessions_with_subagents": int,    # sum of per-day distinct sessions
    "avg_duration_s": float|null,      # over COMPLETED launches; null if none
    "estimated_share_of_requests": float|null,
    "subagent_share_of_requests": float|null,
    "model_mix_scope": "all_requests" | "sessions_with_subagents"
  },
  "trend": [{"date": "YYYY-MM-DD", "launches": int, "completed": int}],
  "by_type": [{"type": str, "kind": "builtin"|"custom"|"plugin"|"unknown",
               "launches": int, "users": int, "sessions": int,
               "avg_duration_s": float|null, "total_duration_s": float,
               "top_models": [{"model": str, "requests": int, "cost_usd": float,
                               "attribution": "exact"|"estimated"|"mixed"}]  # top 3
              }],                       # launches desc
  "by_user": [{"user_email": str, "user_name": str, "launches": int,
               "distinct_types": int, "top_type": str, "sessions": int}],
  "by_repo": [{"repo": str, "launches": int, "users": int, "sessions": int,
               "top_type": str}],       # repo "" = unknown; top 200
  "model_mix": [{"subagent_type": str, "model": str, "requests": int,
                 "cost_usd": float, "share": float, "attribution":
                 "exact"|"estimated"}]  # share of `requests` over the rows; requests
}

subagent_type_detail(db, subagent_type, since, until, emails=None) -> {
  "type": str, "kind": str,
  "kpis": {"launches", "completed", "users", "sessions", "avg_duration_s",
           "total_duration_s"},
  "trend": [{"date", "launches"}],
  "users": [{"user_email", "user_name", "launches", "sessions", "avg_duration_s"}],
  "repos": [{"repo", "launches"}],
  "models": [{"model", "requests", "cost_usd", "attribution"}]   # requests desc
}   # LookupError when the type has neither launches nor model rows in range

subagent_user_detail(db, email, since, until) -> {
  "user_email": str, "user_name": str,
  "kpis": {"launches", "completed", "sessions", "distinct_types", "avg_duration_s"},
  "trend": [{"date", "launches"}],
  "types": [{"type", "kind", "launches", "sessions", "avg_duration_s"}],
  "repos": [{"repo", "launches"}],
  "models": [{"subagent_type", "model", "requests", "cost_usd", "attribution"}]
}   # LookupError when the user has no launches in range

Known limits: `sessions` and `users` are sums of per-day distinct counts, so a
session that spans midnight counts once per day (same as every other tab).
Distinct sessions per type are exact; per repo/user/overall they come from
daily_subagent_session_stats so they never double-count a multi-type session.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models import (
    DailySubagentModelStats,
    DailySubagentSessionStats,
    DailySubagentStats,
    DailyUserStats,
)
from app.rollup.subagent_aggregate import AMBIGUOUS, EXACT, MAIN_LOOP, UNKNOWN
from app.services.users import _latest_names

BUILTIN_TYPES = frozenset(
    {
        "general-purpose",
        "Explore",
        "Plan",
        "fork",
        "web-fetch",
        "statusline-setup",
        "claude-code-guide",
    }
)
_PSEUDO_TYPES = frozenset({MAIN_LOOP, AMBIGUOUS, UNKNOWN})
_TOP_MODELS = 3
_MIX_LIMIT = 200
_REPO_LIMIT = 200


def subagent_kind(subagent_type: str) -> str:
    if subagent_type == UNKNOWN:
        return "unknown"
    if subagent_type in BUILTIN_TYPES:
        return "builtin"
    return "plugin" if ":" in subagent_type else "custom"


def _avg_s(total_ms: Any, completed: Any) -> float | None:
    done = int(completed or 0)
    return round(int(total_ms or 0) / 1000 / done, 1) if done else None


def _stats_where(since: dt.date, until: dt.date, emails: set[str] | None) -> list:
    where = [DailySubagentStats.date >= since, DailySubagentStats.date <= until]
    if emails is not None:
        where.append(DailySubagentStats.user_email.in_(emails))
    return where


def _session_where(since: dt.date, until: dt.date, emails: set[str] | None) -> list:
    where = [DailySubagentSessionStats.date >= since, DailySubagentSessionStats.date <= until]
    if emails is not None:
        where.append(DailySubagentSessionStats.user_email.in_(emails))
    return where


def _model_where(since: dt.date, until: dt.date, emails: set[str] | None) -> list:
    where = [DailySubagentModelStats.date >= since, DailySubagentModelStats.date <= until]
    if emails is not None:
        where.append(DailySubagentModelStats.user_email.in_(emails))
    return where


def _combine_attribution(kinds: set[str]) -> str:
    return next(iter(kinds)) if len(kinds) == 1 else "mixed"


def _model_rows(db: Session, where: list) -> list[tuple[str, str, str, int, float]]:
    """(subagent_type, model, attribution, requests, cost) summed over `where`."""
    stmt = (
        select(
            DailySubagentModelStats.subagent_type,
            DailySubagentModelStats.model,
            DailySubagentModelStats.attribution,
            func.sum(DailySubagentModelStats.requests),
            func.sum(DailySubagentModelStats.cost_usd),
        )
        .where(*where)
        .group_by(
            DailySubagentModelStats.subagent_type,
            DailySubagentModelStats.model,
            DailySubagentModelStats.attribution,
        )
    )
    return [
        (t, m, a, int(r or 0), float(c or 0.0)) for t, m, a, r, c in db.execute(stmt).all()
    ]


def _merge_models(rows: Sequence[tuple[str, str, str, int, float]]) -> list[dict]:
    """Collapse the attribution split per (type, model); requests desc."""
    merged: dict[tuple[str, str], dict] = {}
    kinds: dict[tuple[str, str], set[str]] = defaultdict(set)
    for typ, model, attribution, requests, cost in rows:
        entry = merged.setdefault(
            (typ, model),
            {"subagent_type": typ, "model": model, "requests": 0, "cost_usd": 0.0},
        )
        entry["requests"] += requests
        entry["cost_usd"] += cost
        kinds[(typ, model)].add(attribution)
    for key, entry in merged.items():
        entry["attribution"] = _combine_attribution(kinds[key])
    return sorted(merged.values(), key=lambda e: (-e["requests"], e["model"]))


def _trend(db: Session, where: list) -> list[dict]:
    return [
        {"date": d.isoformat(), "launches": int(n or 0), "completed": int(c or 0)}
        for d, n, c in db.execute(
            select(
                DailySubagentStats.date,
                func.sum(DailySubagentStats.launches),
                func.sum(DailySubagentStats.completed),
            )
            .where(*where)
            .group_by(DailySubagentStats.date)
            .order_by(DailySubagentStats.date)
        )
    ]


def _top_type_by(db: Session, group_col: Any, where: list) -> dict[str, str]:
    """For each value of `group_col`, the subagent type with the most launches.

    Ties go to the alphabetically first type so the answer is stable.
    """
    best: dict[str, tuple[int, str]] = {}
    for key, typ, n in db.execute(
        select(group_col, DailySubagentStats.subagent_type, func.sum(DailySubagentStats.launches))
        .where(*where)
        .group_by(group_col, DailySubagentStats.subagent_type)
    ):
        candidate = (-int(n or 0), typ)
        if key not in best or candidate < best[key]:
            best[key] = candidate
    return {k: v[1] for k, v in best.items()}


def subagent_overview(
    db: Session, since: dt.date, until: dt.date, emails: set[str] | None = None
) -> dict:
    """Overview payload; see the module docstring for the exact shape.

    `emails` constrains every per-user aggregate to one group's members. `None`
    means no filter; an EMPTY SET is a real group with no members and yields
    zeros. Test `is not None`, never truthiness.
    """
    where = _stats_where(since, until, emails)
    launches, completed, total_ms, users = db.execute(
        select(
            func.coalesce(func.sum(DailySubagentStats.launches), 0),
            func.coalesce(func.sum(DailySubagentStats.completed), 0),
            func.coalesce(func.sum(DailySubagentStats.total_duration_ms), 0),
            func.count(distinct(DailySubagentStats.user_email)),
        ).where(*where)
    ).one()
    sessions_with = db.execute(
        select(func.coalesce(func.sum(DailySubagentSessionStats.sessions), 0)).where(
            *_session_where(since, until, emails)
        )
    ).scalar_one()
    active_where = [
        DailyUserStats.date >= since,
        DailyUserStats.date <= until,
        DailyUserStats.sessions > 0,
    ]
    if emails is not None:
        active_where.append(DailyUserStats.user_email.in_(emails))
    active = db.execute(
        select(func.count(distinct(DailyUserStats.user_email))).where(*active_where)
    ).scalar_one()

    model_rows = _model_rows(db, _model_where(since, until, emails))
    real = [r for r in model_rows if r[0] not in _PSEUDO_TYPES]
    real_requests = sum(r[3] for r in real)
    estimated_requests = sum(r[3] for r in real if r[2] != EXACT)
    all_requests = sum(r[3] for r in model_rows)

    models_by_type: dict[str, list[tuple[str, str, str, int, float]]] = defaultdict(list)
    for row in model_rows:
        models_by_type[row[0]].append(row)
    by_type = []
    for typ, n, comp, dur, sess, usr in db.execute(
        select(
            DailySubagentStats.subagent_type,
            func.sum(DailySubagentStats.launches),
            func.sum(DailySubagentStats.completed),
            func.sum(DailySubagentStats.total_duration_ms),
            func.sum(DailySubagentStats.sessions),
            func.count(distinct(DailySubagentStats.user_email)),
        )
        .where(*where)
        .group_by(DailySubagentStats.subagent_type)
    ):
        by_type.append(
            {
                "type": typ,
                "kind": subagent_kind(typ),
                "launches": int(n or 0),
                "users": int(usr or 0),
                "sessions": int(sess or 0),
                "avg_duration_s": _avg_s(dur, comp),
                "total_duration_s": round(int(dur or 0) / 1000, 1),
                "top_models": [
                    {k: m[k] for k in ("model", "requests", "cost_usd", "attribution")}
                    for m in _merge_models(models_by_type.get(typ, []))[:_TOP_MODELS]
                ],
            }
        )
    by_type.sort(key=lambda t: (-t["launches"], t["type"]))

    top_type_user = _top_type_by(db, DailySubagentStats.user_email, where)
    sessions_by_user = {
        u: int(s or 0)
        for u, s in db.execute(
            select(
                DailySubagentSessionStats.user_email,
                func.sum(DailySubagentSessionStats.sessions),
            )
            .where(*_session_where(since, until, emails))
            .group_by(DailySubagentSessionStats.user_email)
        )
    }
    user_rows = db.execute(
        select(
            DailySubagentStats.user_email,
            func.sum(DailySubagentStats.launches),
            func.count(distinct(DailySubagentStats.subagent_type)),
        )
        .where(*where)
        .group_by(DailySubagentStats.user_email)
    ).all()
    names = _latest_names(db, [r[0] for r in user_rows])
    by_user = [
        {
            "user_email": email,
            "user_name": names.get(email, ("", None))[0],
            "launches": int(n or 0),
            "distinct_types": int(types or 0),
            "top_type": top_type_user.get(email, ""),
            "sessions": sessions_by_user.get(email, 0),
        }
        for email, n, types in user_rows
    ]
    by_user.sort(key=lambda u: (-u["launches"], u["user_email"]))

    top_type_repo = _top_type_by(db, DailySubagentStats.repo, where)
    sessions_by_repo = {
        r: int(s or 0)
        for r, s in db.execute(
            select(DailySubagentSessionStats.repo, func.sum(DailySubagentSessionStats.sessions))
            .where(*_session_where(since, until, emails))
            .group_by(DailySubagentSessionStats.repo)
        )
    }
    by_repo = [
        {
            "repo": repo,
            "launches": int(n or 0),
            "users": int(usr or 0),
            "sessions": sessions_by_repo.get(repo, 0),
            "top_type": top_type_repo.get(repo, ""),
        }
        for repo, n, usr in db.execute(
            select(
                DailySubagentStats.repo,
                func.sum(DailySubagentStats.launches),
                func.count(distinct(DailySubagentStats.user_email)),
            )
            .where(*where)
            .group_by(DailySubagentStats.repo)
        )
    ]
    by_repo.sort(key=lambda r: (-r["launches"], r["repo"]))

    mix_total = sum(r[3] for r in model_rows)
    model_mix = [
        {
            "subagent_type": typ,
            "model": model,
            "requests": requests,
            "cost_usd": cost,
            "share": round(requests / mix_total, 4) if mix_total else 0.0,
            "attribution": attribution,
        }
        for typ, model, attribution, requests, cost in sorted(
            model_rows, key=lambda r: (-r[3], r[0], r[1], r[2])
        )[:_MIX_LIMIT]
    ]

    return {
        "kpis": {
            "launches": int(launches),
            "completed": int(completed),
            "active_users": int(users),
            "pct_of_active_users": round(100 * int(users) / int(active), 1) if active else None,
            "sessions_with_subagents": int(sessions_with),
            "avg_duration_s": _avg_s(total_ms, completed),
            "estimated_share_of_requests": (
                round(estimated_requests / real_requests, 4) if real_requests else None
            ),
            "subagent_share_of_requests": (
                round(real_requests / all_requests, 4) if all_requests else None
            ),
            "model_mix_scope": "all_requests" if emails is None else "sessions_with_subagents",
        },
        "trend": _trend(db, where),
        "by_type": by_type,
        "by_user": by_user,
        "by_repo": by_repo[:_REPO_LIMIT],
        "model_mix": model_mix,
    }


def subagent_type_detail(
    db: Session,
    subagent_type: str,
    since: dt.date,
    until: dt.date,
    emails: set[str] | None = None,
) -> dict:
    where = [*_stats_where(since, until, emails), DailySubagentStats.subagent_type == subagent_type]
    model_where = [
        *_model_where(since, until, emails),
        DailySubagentModelStats.subagent_type == subagent_type,
    ]
    launches, completed, total_ms, sessions, users = db.execute(
        select(
            func.coalesce(func.sum(DailySubagentStats.launches), 0),
            func.coalesce(func.sum(DailySubagentStats.completed), 0),
            func.coalesce(func.sum(DailySubagentStats.total_duration_ms), 0),
            func.coalesce(func.sum(DailySubagentStats.sessions), 0),
            func.count(distinct(DailySubagentStats.user_email)),
        ).where(*where)
    ).one()
    model_rows = _model_rows(db, model_where)
    if int(launches) == 0 and not model_rows:
        raise LookupError(f"no subagent activity for type {subagent_type!r} in range")

    user_rows = db.execute(
        select(
            DailySubagentStats.user_email,
            func.sum(DailySubagentStats.launches),
            func.sum(DailySubagentStats.completed),
            func.sum(DailySubagentStats.total_duration_ms),
            func.sum(DailySubagentStats.sessions),
        )
        .where(*where)
        .group_by(DailySubagentStats.user_email)
    ).all()
    names = _latest_names(db, [r[0] for r in user_rows])
    users_out = [
        {
            "user_email": email,
            "user_name": names.get(email, ("", None))[0],
            "launches": int(n or 0),
            "sessions": int(sess or 0),
            "avg_duration_s": _avg_s(dur, comp),
        }
        for email, n, comp, dur, sess in user_rows
    ]
    users_out.sort(key=lambda u: (-u["launches"], u["user_email"]))
    repos = [
        {"repo": repo, "launches": int(n or 0)}
        for repo, n in db.execute(
            select(DailySubagentStats.repo, func.sum(DailySubagentStats.launches))
            .where(*where)
            .group_by(DailySubagentStats.repo)
        )
    ]
    repos.sort(key=lambda r: (-r["launches"], r["repo"]))
    return {
        "type": subagent_type,
        "kind": subagent_kind(subagent_type),
        "kpis": {
            "launches": int(launches),
            "completed": int(completed),
            "users": int(users),
            "sessions": int(sessions),
            "avg_duration_s": _avg_s(total_ms, completed),
            "total_duration_s": round(int(total_ms) / 1000, 1),
        },
        "trend": [{"date": t["date"], "launches": t["launches"]} for t in _trend(db, where)],
        "users": users_out,
        "repos": repos,
        "models": [
            {k: m[k] for k in ("model", "requests", "cost_usd", "attribution")}
            for m in _merge_models(model_rows)
        ],
    }


def subagent_user_detail(db: Session, email: str, since: dt.date, until: dt.date) -> dict:
    email = email.lower()
    where = [*_stats_where(since, until, None), DailySubagentStats.user_email == email]
    launches, completed, total_ms, kinds = db.execute(
        select(
            func.coalesce(func.sum(DailySubagentStats.launches), 0),
            func.coalesce(func.sum(DailySubagentStats.completed), 0),
            func.coalesce(func.sum(DailySubagentStats.total_duration_ms), 0),
            func.count(distinct(DailySubagentStats.subagent_type)),
        ).where(*where)
    ).one()
    if int(launches) == 0:
        raise LookupError(f"no subagent activity for {email} in range")
    sessions = db.execute(
        select(func.coalesce(func.sum(DailySubagentSessionStats.sessions), 0)).where(
            *_session_where(since, until, None), DailySubagentSessionStats.user_email == email
        )
    ).scalar_one()
    types = [
        {
            "type": typ,
            "kind": subagent_kind(typ),
            "launches": int(n or 0),
            "sessions": int(sess or 0),
            "avg_duration_s": _avg_s(dur, comp),
        }
        for typ, n, comp, dur, sess in db.execute(
            select(
                DailySubagentStats.subagent_type,
                func.sum(DailySubagentStats.launches),
                func.sum(DailySubagentStats.completed),
                func.sum(DailySubagentStats.total_duration_ms),
                func.sum(DailySubagentStats.sessions),
            )
            .where(*where)
            .group_by(DailySubagentStats.subagent_type)
        )
    ]
    types.sort(key=lambda t: (-t["launches"], t["type"]))
    repos = [
        {"repo": repo, "launches": int(n or 0)}
        for repo, n in db.execute(
            select(DailySubagentStats.repo, func.sum(DailySubagentStats.launches))
            .where(*where)
            .group_by(DailySubagentStats.repo)
        )
    ]
    repos.sort(key=lambda r: (-r["launches"], r["repo"]))
    models = _merge_models(
        _model_rows(
            db,
            [*_model_where(since, until, None), DailySubagentModelStats.user_email == email],
        )
    )
    return {
        "user_email": email,
        "user_name": _latest_names(db, [email]).get(email, ("", None))[0],
        "kpis": {
            "launches": int(launches),
            "completed": int(completed),
            "sessions": int(sessions),
            "distinct_types": int(kinds),
            "avg_duration_s": _avg_s(total_ms, completed),
        },
        "trend": [{"date": t["date"], "launches": t["launches"]} for t in _trend(db, where)],
        "types": types,
        "repos": repos,
        "models": models,
    }
