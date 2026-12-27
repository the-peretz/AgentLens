"""Per-user model mix, read from `DailyUserStats.models_used`.

That column has been populated by the nightly rollup since the initial schema
and was read by nothing before this module, so these functions work over the
full existing history with no backfill.

CAVEAT worth knowing before trusting the numbers: `api.request` spans carry no
subagent marker, so these request counts blend a user's main loop with every
subagent it dispatched. An orchestrator user (main loop on one model, subagents
on others) legitimately reads as a *minority* user of their own main model. For
"did this user stay on one model", use `model_consistency` instead.
"""

import datetime as dt
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DailyUserModelConsistency, DailyUserStats, SessionSummary
from app.services.model_names import FAMILIES, OUTDATED_VERSIONS, normalize_model

_FAMILY_RANK = {f: i for i, f in enumerate(FAMILIES)}


def _rows(db: Session, since: dt.date, until: dt.date, email: str | None = None):
    stmt = select(DailyUserStats.date, DailyUserStats.user_email, DailyUserStats.models_used).where(
        DailyUserStats.date >= since, DailyUserStats.date <= until
    )
    if email is not None:
        stmt = stmt.where(DailyUserStats.user_email == email.lower())
    return db.execute(stmt.order_by(DailyUserStats.date)).all()


def user_model_mix(db: Session, since: dt.date, until: dt.date) -> dict:
    families: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    versions: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    emails: set[str] = set()
    for _date, email, models_used in _rows(db, since, until):
        emails.add(email)
        for raw, count in (models_used or {}).items():
            family, version = normalize_model(raw)
            families[email][family] += int(count)
            versions[email][version] += int(count)

    users = []
    for email in sorted(emails):
        fam = dict(families.get(email, {}))
        ver = dict(versions.get(email, {}))
        total = sum(fam.values())
        if total:
            primary_family = min(
                fam, key=lambda k: (-fam[k], _FAMILY_RANK.get(k, len(FAMILIES)))
            )
            primary_share = round(fam[primary_family] / total, 4)
        else:
            primary_family, primary_share = "unknown", 0.0
        users.append(
            {
                "user_email": email,
                "primary_family": primary_family,
                "primary_share": primary_share,
                "requests": total,
                "families": fam,
                "versions": ver,
                "stale_requests": sum(
                    c for v, c in ver.items() if v in OUTDATED_VERSIONS
                ),
            }
        )
    return {"users": users}


def user_model_daily(db: Session, email: str, since: dt.date, until: dt.date) -> list[dict]:
    out: list[dict] = []
    for date, _email, models_used in _rows(db, since, until, email=email):
        fam: dict[str, int] = defaultdict(int)
        for raw, count in (models_used or {}).items():
            family, _version = normalize_model(raw)
            fam[family] += int(count)
        if not fam:
            continue
        out.append({"date": date.isoformat(), "families": dict(fam), "total": sum(fam.values())})
    return out


def user_session_models(db: Session, email: str, since: dt.date, until: dt.date) -> dict:
    """Model each session was LAUNCHED as, from `session.start` telemetry."""
    end = dt.datetime.combine(until, dt.time.max)
    rows = db.execute(
        select(SessionSummary.model).where(
            SessionSummary.user_email == email.lower(),
            SessionSummary.started_at >= dt.datetime.combine(since, dt.time.min),
            SessionSummary.started_at <= end,
        )
    ).all()

    families: dict[str, int] = defaultdict(int)
    unknown = 0
    for (raw,) in rows:
        family, _version = normalize_model(raw or "")
        families[family] += 1
        if family == "unknown":
            unknown += 1
    return {"families": dict(families), "sessions": len(rows), "unknown_sessions": unknown}


def user_model_consistency(db: Session, since: dt.date, until: dt.date) -> dict[str, dict]:
    """Per user: what fraction of sessions ran on a single model.

    Returns `{}` for users with no rows -- the backing table is populated by the
    nightly rollup, so an absent user means "not measured yet", which callers
    must render differently from "0% consistent".
    """
    rows = db.execute(
        select(
            DailyUserModelConsistency.user_email,
            func.sum(DailyUserModelConsistency.sessions),
            func.sum(DailyUserModelConsistency.single_model_sessions),
        )
        .where(
            DailyUserModelConsistency.date >= since,
            DailyUserModelConsistency.date <= until,
        )
        .group_by(DailyUserModelConsistency.user_email)
    ).all()

    families = db.execute(
        select(
            DailyUserModelConsistency.user_email,
            DailyUserModelConsistency.dominant_family,
        )
        .where(
            DailyUserModelConsistency.date >= since,
            DailyUserModelConsistency.date <= until,
            DailyUserModelConsistency.dominant_family != "",
        )
        .order_by(DailyUserModelConsistency.date)
    ).all()
    latest_family = {email: fam for email, fam in families}

    out: dict[str, dict] = {}
    for email, sessions, single in rows:
        sessions, single = int(sessions), int(single)
        out[email] = {
            "sessions": sessions,
            "single_model_sessions": single,
            "consistency": round(single / sessions, 4) if sessions else 0.0,
            "dominant_family": latest_family.get(email, ""),
        }
    return out
