import datetime as dt
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DailyOrgUsage, OrgSwitch
from app.seats import teams
from app.seats.parser import canonical
from app.services.claude_orgs import org_names
from app.services.seats import SEAT_PRICE_USD


def _usage_rows(db: Session, ref: dt.date, days: int) -> list[DailyOrgUsage]:
    start = ref - dt.timedelta(days=days)
    return list(
        db.execute(
            select(DailyOrgUsage).where(DailyOrgUsage.date > start, DailyOrgUsage.date <= ref)
        )
        .scalars()
        .all()
    )


def _switch_rows(db: Session, ref: dt.date) -> list[OrgSwitch]:
    start = ref - dt.timedelta(days=30)
    return list(
        db.execute(select(OrgSwitch).where(OrgSwitch.date > start, OrgSwitch.date <= ref))
        .scalars()
        .all()
    )


def _build_report(
    db: Session, as_of: dt.date, idle_days: int, low_share_pct: float, comparison: bool = False
) -> dict:
    """`comparison` builds the earlier report that new verdicts are told apart from.

    It skips the history requirement: with a trimmed history it would otherwise
    have no verdicts, and every current one would look new.
    """
    if not 1 <= idle_days <= 90:
        raise ValueError("idle_days must be between 1 and 90")
    if not 0 <= low_share_pct <= 100:
        raise ValueError("low_share_pct must be between 0 and 100")
    first_date, data_through = db.execute(
        select(func.min(DailyOrgUsage.date), func.max(DailyOrgUsage.date))
    ).one()
    if data_through is None:
        return {
            "as_of": as_of.isoformat(),
            "data_through": None,
            "history_days": 0,
            "idle_days": idle_days,
            "low_share_pct": low_share_pct,
            "summary": {"people": 0, "removable": 0, "recoverable_usd_month": 0.0},
            "unmapped_teams": [],
            "mapping_pending": not bool(org_names(db)),
            "people": [],
        }
    ref = min(as_of, data_through)
    # Usage is read over 90 days at most; a young or trimmed history is shorter.
    history_days = max(0, min((ref - first_date).days + 1, 90))
    recent = _usage_rows(db, ref, 90)
    recent30 = [r for r in recent if r.date > ref - dt.timedelta(days=30)]
    names = org_names(db)
    mapping_pending = not names
    uuid_by_team = {name: org_id for org_id, name in names.items()}
    roster = teams.all_current_teams(db)
    held_orgs = {
        org_id
        for memberships in roster.values()
        for membership in memberships
        if (org_id := uuid_by_team.get(membership.org_name))
    }
    unmapped = sorted(
        {
            m.org_name
            for memberships in roster.values()
            for m in memberships
            if m.org_name not in uuid_by_team
        }
    )

    membership_by_person: dict[str, dict[str, teams.TeamMembership]] = defaultdict(dict)
    for email, memberships in roster.items():
        for membership in memberships:
            org_id = uuid_by_team.get(membership.org_name)
            if org_id:
                membership_by_person[email.lower()][org_id] = membership

    ids_by_person: dict[str, set[str]] = defaultdict(set)
    for row in recent:
        ids_by_person[row.user_email.lower()].add(row.org_id)
    for email, mapped in membership_by_person.items():
        ids_by_person[email].update(mapped)
    people_emails = sorted(
        email for email, ids in ids_by_person.items()
        if len(ids & names.keys()) >= 2 or (not names and len(ids) >= 2)
    )

    agg90: dict[tuple[str, str], dict] = defaultdict(lambda: {"last": None})
    agg30: dict[tuple[str, str], dict[str, float | int]] = defaultdict(
        lambda: {"cost": 0.0, "tokens": 0, "requests": 0, "cli": 0, "errors": 0}
    )
    for row in recent:
        key = (row.user_email.lower(), row.org_id)
        if row.requests > 0:
            old = agg90[key]["last"]
            agg90[key]["last"] = max(row.date, old) if old else row.date
    for row in recent30:
        key = (row.user_email.lower(), row.org_id)
        data = agg30[key]
        data["cost"] += row.cost_usd
        data["tokens"] += (
            row.input_tokens + row.output_tokens + row.cache_read_tokens + row.cache_creation_tokens
        )
        data["requests"] += row.requests
        data["cli"] += row.cli_requests
        data["errors"] += row.limit_errors
    switches = _switch_rows(db, ref)
    switch_counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for switch in switches:
        counts = switch_counts[(switch.user_email.lower(), switch.to_org)]
        counts[0] += 1
        counts[1] += int(bool(switch.limit_driven))

    prior_removable: set[tuple[str, str]] = set()
    if not comparison:
        prior = _build_report(
            db, ref - dt.timedelta(days=1), idle_days, low_share_pct, comparison=True
        )
        prior_removable = {
            (person["email"], seat["org_id"])
            for person in prior["people"]
            for seat in person["seats"]
            if seat["verdict"] and seat["verdict"].startswith("remove_")
        }

    people = []
    removable = 0
    recoverable = 0.0
    for email in people_emails:
        all_org_ids = sorted(ids_by_person[email])
        org_ids = sorted(set(all_org_ids) & names.keys())
        informational_org_ids = sorted(set(all_org_ids) - names.keys())
        total_cost = sum(float(agg30[(email, oid)]["cost"]) for oid in org_ids)
        last_dates = [agg90[(email, oid)]["last"] for oid in org_ids]
        inactive = not any(last and (ref - last).days <= idle_days for last in last_dates)
        active_org_ids = [
            oid
            for oid in org_ids
            if agg90[(email, oid)]["last"]
            and (ref - agg90[(email, oid)]["last"]).days <= idle_days
        ]
        main = min(
            active_org_ids,
            key=lambda oid: (
                -float(agg30[(email, oid)]["cost"]),
                -int(agg30[(email, oid)]["requests"]),
                oid,
            ),
        ) if active_org_ids else None
        if inactive:
            held_org_ids = [oid for oid in org_ids if membership_by_person[email].get(oid)]
            main_candidates = held_org_ids or org_ids
            main = min(
                main_candidates,
                key=lambda oid: (
                    -SEAT_PRICE_USD.get(
                        canonical(membership_by_person[email][oid].seat_tier)
                        if oid in membership_by_person[email]
                        else "",
                        0.0,
                    ),
                    -(agg90[(email, oid)]["last"].toordinal()
                      if agg90[(email, oid)]["last"] else 0),
                    oid,
                ),
                default=None,
            )
        seats = []
        for oid in [*org_ids, *informational_org_ids]:
            stats = agg30[(email, oid)]
            seat_membership = membership_by_person[email].get(oid)
            last = agg90[(email, oid)]["last"]
            share = 100 * float(stats["cost"]) / total_cost if total_cost else 0.0
            count, limit_count = switch_counts[(email, oid)]
            desktop_only = int(stats["requests"]) > 0 and int(stats["cli"]) == 0
            verdict = None
            reason = ""
            if inactive:
                if oid == main:
                    reason = "main seat"
                elif oid not in names:
                    reason = "org not in the extension mapping"
                elif seat_membership is None and oid in held_orgs:
                    reason = "no longer on this team"
                elif last is None and oid in held_orgs:
                    verdict = "remove_never_used"
                    reason = f"no usage in the last {history_days} days"
                elif last is not None:
                    verdict = "remove_idle"
                    reason = f"last used {(ref - last).days} days ago"
            elif oid == main:
                reason = "main seat"
            elif oid not in names:
                reason = "org not in the extension mapping"
            elif seat_membership is not None and last is None:
                verdict = "remove_never_used"
                reason = f"no usage in the last {history_days} days"
            elif seat_membership is None and oid in held_orgs:
                reason = "no longer on this team"
            elif last is not None and (ref - last).days > idle_days:
                verdict = "remove_idle"
                reason = f"last used {(ref - last).days} days ago"
            elif share < low_share_pct and limit_count == 0:
                verdict = "remove_low_use"
                reason = f"{share:.1f}% of usage"
            else:
                verdict = "keep"
                reason = (
                    f"{limit_count} limit-driven switch{'es' if limit_count != 1 else ''}"
                    if limit_count
                    else f"{share:.1f}% of usage"
                )
            too_short = not comparison and history_days < idle_days
            if too_short and verdict and verdict.startswith("remove_"):
                verdict = None
                reason = f"only {history_days} days of history, {idle_days} needed"
            if desktop_only:
                suffix = "(Desktop limits not collected)"
                reason = f"{reason} {suffix}" if reason else suffix
            is_new = bool(
                verdict and verdict.startswith("remove_") and (email, oid) not in prior_removable
            )
            if verdict and verdict.startswith("remove_"):
                removable += 1
                recoverable += (
                    SEAT_PRICE_USD.get(canonical(seat_membership.seat_tier), 0.0)
                    if seat_membership
                    else 0.0
                )
            seats.append(
                {
                    "org_id": oid,
                    "team_name": names.get(oid),
                    "role": "main" if oid == main else "second",
                    "seat_tier": seat_membership.seat_tier if seat_membership else None,
                    "cost_30d": float(stats["cost"]),
                    "tokens_30d": int(stats["tokens"]),
                    "share_pct": share if oid in names else None,
                    "last_used": last.isoformat() if last else None,
                    "limit_hits_30d": int(stats["errors"]),
                    "switches_in_30d": count,
                    "limit_switches_in_30d": limit_count,
                    "desktop_only": desktop_only,
                    "verdict": verdict,
                    "reason": reason,
                    "is_new": is_new,
                }
            )
        people.append(
            {
                "email": email,
                "status": (
                    "mapping_pending" if mapping_pending
                    else "inactive_all_seats" if inactive else "multi_seat"
                ),
                "seats": seats,
            }
        )
    return {
        "as_of": as_of.isoformat(),
        "data_through": data_through.isoformat(),
        "history_days": history_days,
        "idle_days": idle_days,
        "low_share_pct": low_share_pct,
        "summary": {
            "people": len(people),
            "removable": removable,
            "recoverable_usd_month": recoverable,
        },
        "unmapped_teams": unmapped,
        "mapping_pending": mapping_pending,
        "people": people,
    }


def multi_seat_report(db: Session, as_of: dt.date, idle_days: int, low_share_pct: float) -> dict:
    return _build_report(db, as_of, idle_days, low_share_pct)


def new_removable_seats(
    db: Session, as_of: dt.date, idle_days: int, low_share_pct: float,
    since: dt.date | None = None,
) -> list[dict]:
    report = multi_seat_report(db, as_of, idle_days, low_share_pct)
    data_through = report.get("data_through")
    ref = min(as_of, dt.date.fromisoformat(data_through)) if data_through else as_of
    previous = _build_report(
        db, since if since is not None else ref - dt.timedelta(days=1),
        idle_days, low_share_pct, comparison=True,
    )
    previous_removable = {
        (person["email"], seat["org_id"])
        for person in previous["people"] for seat in person["seats"]
        if (seat["verdict"] or "").startswith("remove_")
    }
    return [
        {"email": p["email"], **seat,
         "is_new": (p["email"], seat["org_id"]) not in previous_removable}
        for p in report["people"]
        for seat in p["seats"]
        if (seat["verdict"] or "").startswith("remove_")
        and (p["email"], seat["org_id"]) not in previous_removable
    ]


def report_data_through(db: Session) -> dt.date | None:
    return db.execute(select(func.max(DailyOrgUsage.date))).scalar_one()


def multi_seat_timeline(db: Session, email: str, as_of: dt.date, days: int = 30) -> dict:
    if not 1 <= days <= 90:
        raise ValueError("days must be between 1 and 90")
    email = email.strip().lower()
    through = db.execute(select(func.max(DailyOrgUsage.date))).scalar_one()
    ref = min(as_of, through) if through else as_of
    start = ref - dt.timedelta(days=days)
    rows = (
        db.execute(
            select(DailyOrgUsage).where(
                DailyOrgUsage.date > start,
                DailyOrgUsage.date <= ref,
                DailyOrgUsage.user_email == email,
            )
        )
        .scalars()
        .all()
    )
    switches = [
        s
        for s in db.execute(
            select(OrgSwitch).where(
                OrgSwitch.date > start,
                OrgSwitch.date <= ref,
                OrgSwitch.user_email == email,
            )
        )
        .scalars()
        .all()
    ]
    if not rows and not switches:
        raise LookupError(email)
    names = org_names(db)
    by_org: dict[str, dict[dt.date, float]] = defaultdict(lambda: defaultdict(float))
    for row in rows:
        by_org[row.org_id][row.date] += row.cost_usd
    return {
        "email": email,
        "as_of": ref.isoformat(),
        "orgs": [
            {
                "org_id": oid,
                "team_name": names.get(oid),
                "daily": [
                    {"date": day.isoformat(), "cost_usd": cost}
                    for day, cost in sorted(days_map.items())
                ],
            }
            for oid, days_map in sorted(by_org.items())
        ],
        "switches": [
            {
                "ts": s.ts.isoformat(),
                "from_org": s.from_org,
                "to_org": s.to_org,
                "limit_driven": bool(s.limit_driven),
                "limit_kind": s.limit_kind,
            }
            for s in sorted(switches, key=lambda s: s.ts)
        ],
    }
