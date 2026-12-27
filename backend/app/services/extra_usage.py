"""Extra-usage (shared-budget overage) report."""

import calendar
import datetime as dt
import json
import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    DailyUserStats,
    ExtraUsageBudgetSnapshot,
    ExtraUsageRow,
    ExtraUsageUpload,
)

WINDOWS = (30, 60, 90)

_TIER_PREMIUM = "premium"
_TIER_STANDARD = "standard"


def _cost_window(upload: ExtraUsageUpload) -> tuple[dt.date, dt.date]:
    """The telemetry date range matching one upload's snapshot period.

    `uploaded_at - window_days` through `uploaded_at`, inclusive. Anchored to
    the upload rather than to today so that `spend_usd` (from the CSV) and
    `api_cost_usd` (from the rollup) describe the SAME days and are therefore
    addable. An upload that is 24 days old reports a window that ended 24 days
    ago -- that staleness is real and is surfaced in the UI, not hidden by
    silently substituting fresher telemetry from a different month.
    """
    assert upload.window_days is not None, "only window uploads have a window"
    until = upload.uploaded_at.date()
    return until - dt.timedelta(days=upload.window_days - 1), until


def _api_costs(
    db: Session,
    emails: set[str],
    windows: list[tuple[dt.date, dt.date]],
) -> dict[tuple[str, tuple[dt.date, dt.date]], float]:
    """Summed DailyUserStats.cost_usd per (email, window).

    Keyed by window as well as email because two teams' uploads can carry
    different timestamps, and each team's rows must be costed over its own
    period. Emails absent from the rollup are simply missing from the result
    (the caller maps that to None), never present with a 0.0.

    Deliberately NOT named cost_usd on the way out: this module's contract is
    that extra-usage spend never blends into the `cost_usd` field name used by
    the rollup pipeline. These are two separate kinds of money that this one
    view happens to display side by side.
    """
    out: dict[tuple[str, tuple[dt.date, dt.date]], float] = {}
    if not emails:
        return out
    for window in set(windows):
        since, until = window
        rows = db.execute(
            select(
                DailyUserStats.user_email,
                func.sum(DailyUserStats.cost_usd).label("cost_usd"),
            )
            .where(
                DailyUserStats.user_email.in_(emails),
                DailyUserStats.date >= since,
                DailyUserStats.date <= until,
            )
            .group_by(DailyUserStats.user_email)
        ).all()
        for r in rows:
            if r.cost_usd is not None:
                out[(r.user_email, window)] = round(float(r.cost_usd), 2)
    return out


def extra_usage_report(
    db: Session, window_days: int, org_name: str | None = None
) -> dict:
    """The latest 30/60/90-day export per team; every column, spend
    included, covers the window."""
    if window_days not in WINDOWS:
        raise ValueError(f"window_days must be one of {WINDOWS}, got {window_days}")
    org_name = org_name.strip().lower() if org_name else None
    org_name = org_name or None
    latest_ids = (
        select(func.max(ExtraUsageUpload.id))
        .where(ExtraUsageUpload.window_days == window_days)
        .group_by(ExtraUsageUpload.org_name)
    ).scalar_subquery()
    uploads = (
        db.execute(select(ExtraUsageUpload).where(ExtraUsageUpload.id.in_(latest_ids)))
        .scalars()
        .all()
    )
    windows = {u.id: _cost_window(u) for u in uploads}
    teams: list[dict] = [
        {
            "org_name": u.org_name,
            "uploaded_at": u.uploaded_at.isoformat(),
            "row_count": u.row_count,
            "cost_window": {
                "since": windows[u.id][0].isoformat(),
                "until": windows[u.id][1].isoformat(),
            },
        }
        for u in sorted(uploads, key=lambda u: u.org_name)
    ]
    selected = {
        u.id: u for u in uploads if org_name is None or u.org_name == org_name
    }
    members: list[dict] = []
    if selected:
        rows = (
            db.execute(
                select(ExtraUsageRow).where(
                    ExtraUsageRow.upload_id.in_(list(selected))
                )
            )
            .scalars()
            .all()
        )
        api_costs = _api_costs(
            db,
            emails={r.email for r in rows},
            windows=[windows[uid] for uid in selected],
        )
        for r in rows:
            api_cost = api_costs.get((r.email, windows[r.upload_id]))
            members.append(
                _member(
                    org_name=selected[r.upload_id].org_name,
                    identity=r,
                    activity=r,
                    spend_usd=r.spend_usd,
                    api_cost=api_cost,
                )
            )
    _sort_members(members)
    spend = _upload_spend(db, [u.id for u in uploads])
    by_org = {u.org_name: u.id for u in uploads}
    for team in teams:
        team.update(spend[by_org[team["org_name"]]])
    return {"summary": _summary(members), "teams": teams, "members": members}


_ACTIVITY_FIELDS = (
    "days_active",
    "chats",
    "messages",
    "projects_created",
    "projects_used",
    "pull_requests",
    "code_sessions",
    "file_edits",
    "cowork_sessions",
    "cowork_messages",
    "artifacts_created",
)


def _member(
    org_name: str,
    identity: ExtraUsageRow,
    activity: ExtraUsageRow | None,
    spend_usd: float | None,
    api_cost: float | None,
) -> dict:
    """One member row of either report.

    `identity` supplies name/role/seat tier; `activity` supplies the activity
    columns, or None when no export covering the period exists for this
    person -- then every activity field is None, not 0 (absent is not "did
    nothing"). `spend_usd` is None only when the team has no upload at all
    from which that period's spend could be read.
    """
    out: dict = {
        "email": identity.email,
        "name": identity.name,
        "role": identity.role,
        "seat_tier": identity.seat_tier,
        "org_name": org_name,
        "last_active": (
            activity.last_active.isoformat()
            if activity is not None and activity.last_active
            else None
        ),
    }
    for field in _ACTIVITY_FIELDS:
        out[field] = getattr(activity, field) if activity is not None else None
    out["spend_usd"] = spend_usd
    out["api_cost_usd"] = api_cost
    out["total_cost_usd"] = round((spend_usd or 0.0) + (api_cost or 0.0), 2)
    return out


def _spend(m: dict) -> float:
    return m["spend_usd"] or 0.0


def _sort_members(members: list[dict]) -> None:
    members.sort(key=lambda m: (-_spend(m), m["email"]))


def _upload_spend(db: Session, upload_ids: list[int]) -> dict[int, dict]:
    """Spend total and spender count per upload, i.e. per team.

    Summed in SQL over the upload's rows rather than from the (possibly
    org-filtered) member list, so every team carries its real total even
    while the report is filtered to one of them. Only `spend_usd` is summed:
    it is per team plan, whereas api cost repeats a person's full value on
    each of their teams.
    """
    out = {uid: {"spend_usd": 0.0, "spenders": 0} for uid in upload_ids}
    if not upload_ids:
        return out
    rows = db.execute(
        select(
            ExtraUsageRow.upload_id,
            func.sum(ExtraUsageRow.spend_usd).label("spend"),
            func.count().filter(ExtraUsageRow.spend_usd > 0).label("spenders"),
        )
        .where(ExtraUsageRow.upload_id.in_(upload_ids))
        .group_by(ExtraUsageRow.upload_id)
    ).all()
    for r in rows:
        out[r.upload_id] = {
            "spend_usd": round(float(r.spend or 0.0), 2),
            "spenders": int(r.spenders),
        }
    return out


def _summary(members: list[dict]) -> dict:
    total = round(sum(_spend(m) for m in members), 2)
    spenders = [m for m in members if _spend(m) > 0]
    premium = round(
        sum(_spend(m) for m in members if m["seat_tier"] == _TIER_PREMIUM), 2
    )
    standard = round(
        sum(_spend(m) for m in members if m["seat_tier"] == _TIER_STANDARD), 2
    )
    top = spenders[0] if spenders else None
    return {
        "total_spend_usd": float(total),
        "spenders": len(spenders),
        "members": len(members),
        "premium_spend_usd": float(premium),
        "standard_spend_usd": float(standard),
        "top_spender": (
            {
                "email": top["email"],
                "name": top["name"],
                "spend_usd": top["spend_usd"],
            }
            if top
            else None
        ),
    }


def known_orgs(db: Session) -> list[str]:
    """Every team name that has ever been uploaded, across all windows.

    Names TEAMS, not (team, window) pairs: a team uploaded only for the
    90-day window must still be offered while the dialog sits on 30 days.

    Returns the STORED (stripped + lowercased) form, which is what
    import_extra_usage writes and what the report's `org` filter matches --
    offering back a differently-cased name would produce a filter that
    silently matches nothing.
    """
    return sorted(
        db.execute(select(ExtraUsageUpload.org_name).distinct()).scalars().all()
    )



_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def _utc_today() -> dt.date:
    return dt.datetime.utcnow().date()


def parse_month(value: str, today: dt.date | None = None) -> dt.date:
    """'YYYY-MM' -> the first day of that month. Raises ValueError for a
    malformed or future month (a future month has no data to report)."""
    match = _MONTH_RE.match(value.strip()) if isinstance(value, str) else None
    if not match or not 1 <= int(match[2]) <= 12:
        raise ValueError(f"month must be YYYY-MM, got {value!r}")
    start = dt.date(int(match[1]), int(match[2]), 1)
    if start > (today or _utc_today()):
        raise ValueError(f"month {value!r} is in the future")
    return start


def upload_period(
    window_days: int | None, month: str | None
) -> tuple[int | None, dt.date | None]:
    """Validate an upload's period: exactly one of a 30/60/90-day window or
    a 'YYYY-MM' month. Returns (window_days, first day of month)."""
    if (window_days is None) == (month is None):
        raise ValueError("pass exactly one of window_days or month")
    if month is not None:
        return None, parse_month(month)
    if window_days not in WINDOWS:
        raise ValueError(f"window_days must be one of {sorted(WINDOWS)}")
    return window_days, None


def _month_end(start: dt.date) -> dt.date:
    return start.replace(day=calendar.monthrange(start.year, start.month)[1])


def _midnight(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.min)


def _month_key(day: dt.date) -> str:
    return day.strftime("%Y-%m")


def _covered_month(upload: ExtraUsageUpload) -> dt.date | None:
    """The calendar month this upload covers, if it covers exactly one.

    A month-kind upload covers its `month` (fetched with start_date on the
    1st and end_date on the last day, or on the fetch day while the month is
    still running). A window upload covers a month only when its window
    coincides with one: a 30-day export taken on September 30 spans
    September 1-30. That is how September 2026 -- synced before month
    uploads existed -- has a month at all.

    The match uses the server's `uploaded_at` date, not dates the client
    sent: a sync run straddling UTC midnight onto a month's last day can be
    mis-assigned (rare; the client sending its own start/end dates fixes it).
    """
    if upload.month is not None:
        return upload.month
    taken = upload.uploaded_at.date()
    start = taken.replace(day=1)
    if taken == _month_end(start) and upload.window_days == taken.day:
        return start
    return None


def _latest_per_org(uploads: list[ExtraUsageUpload]) -> dict[str, ExtraUsageUpload]:
    out: dict[str, ExtraUsageUpload] = {}
    for u in uploads:
        if u.org_name not in out or u.id > out[u.org_name].id:
            out[u.org_name] = u
    return out


def _month_sources(db: Session, start: dt.date) -> dict[str, ExtraUsageUpload]:
    """Per org, the latest upload covering exactly this month.

    It supplies BOTH spend and activity: `start_date` clips both columns
    (verified). Never "the last upload taken during the month" -- a 90-day
    export taken on the 30th carries 90 days of spend.
    """
    end = _month_end(start)
    candidates = (
        db.execute(
            select(ExtraUsageUpload).where(
                or_(
                    ExtraUsageUpload.month == start,
                    ExtraUsageUpload.uploaded_at.between(
                        _midnight(end), _midnight(end + dt.timedelta(days=1))
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    return _latest_per_org([u for u in candidates if _covered_month(u) == start])


def _data_until(upload: ExtraUsageUpload, start: dt.date) -> dt.date:
    """Last day the upload's data reaches into its month: the month's last
    day, or the fetch day while the month was still running."""
    return min(_month_end(start), upload.uploaded_at.date())


def _budget_usd(snapshot: ExtraUsageBudgetSnapshot) -> float:
    """used_credits in dollars. cap.credits.exponent is the authority for the
    unit (observed as 2, i.e. cents); fall back to 2 when it is absent."""
    try:
        exponent = int(json.loads(snapshot.raw)["cap"]["credits"]["exponent"])
    except (ValueError, KeyError, TypeError):
        exponent = 2
    return round(snapshot.used_credits / 10**exponent, 2)


def _budget_by_org_month(db: Session) -> dict[tuple[str, str], dict]:
    """The last budget snapshot per (org, month it was captured in).

    claude.ai's own month-to-date total for the team: the cross-check for
    the per-person spend summed from the exports.
    """
    snapshots = db.execute(select(ExtraUsageBudgetSnapshot)).scalars().all()
    latest: dict[tuple[str, str], ExtraUsageBudgetSnapshot] = {}
    for snap in snapshots:
        key = (snap.org_name, _month_key(snap.captured_at.date()))
        if key not in latest or snap.id > latest[key].id:
            latest[key] = snap
    return {
        key: {
            "budget_used_usd": _budget_usd(snap),
            "budget_as_of": snap.captured_at.isoformat(),
        }
        for key, snap in latest.items()
    }


def _rows_by_email(db: Session, upload_id: int | None) -> dict[str, ExtraUsageRow]:
    if upload_id is None:
        return {}
    rows = (
        db.execute(select(ExtraUsageRow).where(ExtraUsageRow.upload_id == upload_id))
        .scalars()
        .all()
    )
    return {r.email: r for r in rows}


def monthly_report(
    db: Session,
    month: dt.date,
    org_name: str | None = None,
    today: dt.date | None = None,
) -> dict:
    """Per-person extra usage for one calendar month, with per-team totals.

    Same member/summary shape as `extra_usage_report`, read per team from the
    latest export covering exactly the month (`_month_sources`). A team
    without one is absent from the month.

    Per team, `data_until` is the last day the export reaches and `complete`
    says whether it was fetched after the month ended -- an export taken on
    the month's last day misses the rest of that day. For a window-sourced
    month (September 2026) `complete` is permanently False: data_until is the
    sync day. It does not mean "still loading".
    """
    if month.day != 1:
        raise ValueError("month must be the first day of a month")
    today = today or _utc_today()
    org_name = org_name.strip().lower() if org_name else None
    org_name = org_name or None
    end = _month_end(month)
    sources = _month_sources(db, month)
    budget = _budget_by_org_month(db)
    key = _month_key(month)
    totals = _upload_spend(db, [u.id for u in sources.values()])
    windows = {org: (month, _data_until(u, month)) for org, u in sources.items()}

    teams: list[dict] = []
    selected: list[tuple[str, ExtraUsageRow]] = []
    for org in sorted(sources):
        u = sources[org]
        rows = _rows_by_email(db, u.id)
        team_budget = budget.get((org, key), {})
        teams.append(
            {
                "org_name": org,
                "uploaded_at": u.uploaded_at.isoformat(),
                "data_until": windows[org][1].isoformat(),
                "complete": u.uploaded_at.date() > end,
                "cost_window": {
                    "since": windows[org][0].isoformat(),
                    "until": windows[org][1].isoformat(),
                },
                "spend_usd": totals[u.id]["spend_usd"],
                "spenders": totals[u.id]["spenders"],
                "budget_used_usd": team_budget.get("budget_used_usd"),
                "budget_as_of": team_budget.get("budget_as_of"),
                "row_count": len(rows),
            }
        )
        if org_name is None or org == org_name:
            selected.extend((org, r) for r in rows.values())

    api_costs = _api_costs(
        db,
        emails={r.email for _, r in selected},
        windows=[windows[org] for org, _ in selected],
    )
    members = [
        _member(
            org_name=org,
            identity=r,
            activity=r,
            spend_usd=r.spend_usd,
            api_cost=api_costs.get((r.email, windows[org])),
        )
        for org, r in selected
    ]
    _sort_members(members)
    return {
        "month": key,
        "is_partial": month <= today <= end,
        "summary": _summary(members),
        "teams": teams,
        "members": members,
    }


def months_overview(db: Session, today: dt.date | None = None) -> dict:
    """Every month with extra-usage data, oldest first, with team totals.

    Feeds the month picker and the monthly trend. A month is listed when any
    team has an export covering exactly that month (see `_month_sources`).
    """
    today = today or _utc_today()
    uploads = db.execute(select(ExtraUsageUpload)).scalars().all()
    sources: dict[tuple[str, str], ExtraUsageUpload] = {}
    for u in uploads:
        covered = _covered_month(u)
        if covered is None:
            continue
        k = (u.org_name, _month_key(covered))
        if k not in sources or u.id > sources[k].id:
            sources[k] = u
    totals = _upload_spend(db, [u.id for u in sources.values()])
    budget = _budget_by_org_month(db)
    current = _month_key(today)
    out = []
    for key in sorted({k for _, k in sources}):
        teams: list[dict] = []
        for org in sorted(o for o, k in sources if k == key):
            u = sources[(org, key)]
            start = _covered_month(u)
            assert start is not None
            team_budget = budget.get((org, key), {})
            teams.append(
                {
                    "org_name": org,
                    "spend_usd": totals[u.id]["spend_usd"],
                    "spenders": totals[u.id]["spenders"],
                    "data_until": _data_until(u, start).isoformat(),
                    "complete": u.uploaded_at.date() > _month_end(start),
                    "budget_used_usd": team_budget.get("budget_used_usd"),
                    "budget_as_of": team_budget.get("budget_as_of"),
                }
            )
        out.append(
            {
                "month": key,
                "is_partial": key == current,
                "total_spend_usd": round(sum(t["spend_usd"] for t in teams), 2),
                "teams": teams,
            }
        )
    return {"months": out}
