import datetime as dt
from dataclasses import dataclass
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DailyCoworkUserStats, DailyUserStats, MemberSnapshot, OrgMember
from app.seats.parser import STATUS_ACTIVE, canonical
from app.seats.teams import (
    TeamMembership,
    all_current_teams,
    representative,
    roster_sources_as_of,
    teams_as_of,
)

SEAT_PRICE_USD = {"premium": 125.0, "standard": 25.0, "unassigned": 0.0}


@dataclass(frozen=True)
class _MemberRecord:
    """The subset of OrgMember's scalar fields the adoption loop reads.

    Exists so the big per-member loop in `seat_adoption` below can iterate one
    shared list regardless of whether the roster came from live OrgMember rows
    (`roster_as_of=None`) or was reconstructed from upload history
    (`roster_as_of=<a cutoff>`) -- see `_records_from_teams` below. Field names
    mirror OrgMember's on purpose so the loop body doesn't have to branch on
    which path produced a given record.
    """

    email: str
    name: str
    seat_tier: str
    status: str
    org_name: str


def _records_from_teams(
    teams_by_email: dict[str, list[TeamMembership]], emails: set[str] | None
) -> list[_MemberRecord]:
    """Turn a `teams_as_of`-shaped roster into `_MemberRecord`s.

    `teams_by_email` only ever holds emails with at least one real
    TeamMembership row (see `teams_as_of`'s tombstone-skipping), so
    `representative(teams)` is never None here -- unlike the general contract
    of `representative`, which accepts an empty list from other call sites.
    """
    records = []
    for email, teams in teams_by_email.items():
        if emails is not None and email not in emails:
            continue
        rep = representative(teams)
        assert rep is not None, f"{email} has an empty TeamMembership list"
        records.append(
            _MemberRecord(
                email=email,
                name=rep.name,
                seat_tier=rep.seat_tier,
                status=rep.status,
                org_name=rep.org_name,
            )
        )
    return records


def seat_adoption(
    db: Session,
    since: dt.date,
    until: dt.date,
    emails: set[str] | None = None,
    roster_as_of: dt.datetime | None = None,
) -> dict:
    if roster_as_of is None:
        members_stmt = select(OrgMember)
        if emails is not None:
            members_stmt = members_stmt.where(OrgMember.email.in_(emails))
        records = [
            _MemberRecord(
                email=m.email,
                name=m.name,
                seat_tier=m.seat_tier,
                status=m.status,
                org_name=m.org_name,
            )
            for m in db.execute(members_stmt).scalars().all()
        ]
        teams_by_email = all_current_teams(db)
        roster_sources: list[dict[str, object]] | None = None
    else:
        teams_by_email = teams_as_of(db, roster_as_of)
        records = _records_from_teams(teams_by_email, emails)
        roster_sources = [
            {
                "org_name": src["org_name"],
                "uploaded_at": cast(dt.datetime, src["uploaded_at"]).isoformat(),
            }
            for src in roster_sources_as_of(db, roster_as_of)
        ]
    cli_stmt = (
        select(
            DailyUserStats.user_email,
            func.sum(DailyUserStats.sessions),
            func.sum(DailyUserStats.cost_usd),
            func.max(DailyUserStats.date),
        )
        .where(DailyUserStats.date >= since, DailyUserStats.date <= until)
        .group_by(DailyUserStats.user_email)
    )
    if emails is not None:
        cli_stmt = cli_stmt.where(DailyUserStats.user_email.in_(emails))
    activity = {
        email: (int(sessions), float(cost), last)
        for email, sessions, cost, last in db.execute(cli_stmt)
    }
    cowork_stmt = (
        select(
            DailyCoworkUserStats.user_email,
            func.sum(DailyCoworkUserStats.requests),
            func.sum(DailyCoworkUserStats.cost_usd),
            func.max(DailyCoworkUserStats.date),
        )
        .where(
            DailyCoworkUserStats.date >= since,
            DailyCoworkUserStats.date <= until,
        )
        .group_by(DailyCoworkUserStats.user_email)
    )
    if emails is not None:
        cowork_stmt = cowork_stmt.where(DailyCoworkUserStats.user_email.in_(emails))
    cowork_activity = {
        email: (int(requests), float(cost), last)
        for email, requests, cost, last in db.execute(cowork_stmt)
    }
    out: list[dict[str, object]] = []
    active_seats = 0
    active_cli_only = 0
    active_desktop_only = 0
    active_both = 0
    premium_seats = 0
    standard_seats = 0
    unassigned_seats = 0
    seat_cost_usd = 0.0
    billed_cost_usd = 0.0
    premium_cost_usd = 0.0
    standard_cost_usd = 0.0
    idle_seat_cost_usd = 0.0
    active_members = [m for m in records if canonical(m.status) == STATUS_ACTIVE]
    for m in records:
        sessions, cli_cost, cli_last = activity.get(m.email, (0, 0.0, None))
        dt_requests, dt_cost, dt_last = cowork_activity.get(m.email, (0, 0.0, None))
        used_cli = sessions > 0
        used_desktop = dt_requests > 0
        if used_cli and used_desktop:
            source = "both"
        elif used_cli:
            source = "cli"
        elif used_desktop:
            source = "desktop"
        else:
            source = "none"
        is_active_status = canonical(m.status) == STATUS_ACTIVE
        if is_active_status and (used_cli or used_desktop):
            active_seats += 1
            if source == "both":
                active_both += 1
            elif source == "cli":
                active_cli_only += 1
            else:
                active_desktop_only += 1
        if is_active_status:
            tier = canonical(m.seat_tier)
            price = SEAT_PRICE_USD.get(tier, 0.0)
            if tier == "premium":
                premium_seats += 1
                premium_cost_usd += price
            elif tier == "standard":
                standard_seats += 1
                standard_cost_usd += price
            else:
                unassigned_seats += 1
            seat_cost_usd += price
            if source == "none":
                idle_seat_cost_usd += price
            memberships = teams_by_email.get(m.email)
            if memberships:
                billed_cost_usd += sum(
                    SEAT_PRICE_USD.get(canonical(t.seat_tier), 0.0)
                    for t in memberships
                )
            else:
                billed_cost_usd += price
        last = (
            max(d for d in (cli_last, dt_last) if d is not None)
            if (cli_last or dt_last)
            else None
        )
        teams = sorted(t.org_name for t in teams_by_email.get(m.email, []))
        out.append(
            {
                "email": m.email,
                "name": m.name,
                "seat_tier": m.seat_tier,
                "status": m.status,
                "org_name": m.org_name,
                "sessions": sessions,
                "cost_usd": cli_cost + dt_cost,
                "cli_cost_usd": cli_cost,
                "desktop_cost_usd": dt_cost,
                "desktop_requests": dt_requests,
                "source": source,
                "last_active": last.isoformat() if last else None,
                "teams": teams,
                "team_count": len(teams),
            }
        )
    total = len(active_members)
    out.sort(key=lambda r: (-cast(int, r["sessions"]), str(r["email"])))
    return {
        "summary": {
            "total_seats": total,
            "active_seats": active_seats,
            "inactive_seats": total - active_seats,
            "adoption_rate": round(active_seats / total, 4) if total else 0.0,
            "active_cli_only": active_cli_only,
            "active_desktop_only": active_desktop_only,
            "active_both": active_both,
            "premium_seats": premium_seats,
            "standard_seats": standard_seats,
            "unassigned_seats": unassigned_seats,
            "seat_cost_usd": round(seat_cost_usd, 2),
            "premium_cost_usd": round(premium_cost_usd, 2),
            "standard_cost_usd": round(standard_cost_usd, 2),
            "idle_seat_cost_usd": round(idle_seat_cost_usd, 2),
            "billed_cost_usd": round(billed_cost_usd, 2),
            "multi_team_cost_usd": round(billed_cost_usd - seat_cost_usd, 2),
        },
        "members": out,
        "roster_as_of": roster_as_of.isoformat() if roster_as_of is not None else None,
        "roster_sources": roster_sources,
    }


def known_orgs(db: Session) -> list[str]:
    """Every org name that has ever been uploaded, sorted.

    Read from member_snapshots (the upload history), NOT org_members: when
    the last member of a team is retired their org_members rows are deleted,
    and an org that vanished from the picker would have to be retyped -- the
    exact free-text path that produced two generations of labels for the same
    three team plans ('Assaf Revach Team' alongside 'corp', etc.).

    Case is preserved as uploaded; org_name is the grouping key readers match
    on, so this must offer back the exact strings already stored.
    """
    return sorted(
        db.execute(select(MemberSnapshot.org_name).distinct()).scalars().all()
    )


def month_range(
    month: str, today: dt.date | None = None
) -> tuple[dt.date, dt.date, dt.datetime | None]:
    """Parse a `?month=YYYY-MM` query param into `(since, until, roster_as_of)`.

    A pure function (no DB access) so app/api/seats.py and app/api/export.py
    can both call it and turn its `ValueError` into a 422 the same way every
    other service validation error becomes one (see e.g. export_users). Raises
    `ValueError` for a malformed month or one after the current month.

    - The CURRENT month uses the LIVE roster: `since` = the 1st, `until` =
      today (matching `upper_bound()` with no `to` given), `roster_as_of` =
      None -- exactly the `roster_as_of=None` fast path in `seat_adoption`.
    - A PAST month is reconstructed from upload history: `since` = the 1st,
      `until` = the last day of that month, `roster_as_of` = 00:00 on the 1st
      of the FOLLOWING month (naive UTC) -- the cutoff `teams_as_of` uses to
      pick each org's latest batch uploaded strictly before that instant, per
      the "roster as of month end" semantics this filter implements.
    """
    today = today or dt.date.today()
    parts = month.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2 or not all(
        p.isdigit() for p in parts
    ):
        raise ValueError(f"invalid month: {month!r}")
    year, mon = int(parts[0]), int(parts[1])
    if not 1 <= mon <= 12:
        raise ValueError(f"invalid month: {month!r}")
    first = dt.date(year, mon, 1)

    current_first = today.replace(day=1)
    if first > current_first:
        raise ValueError(f"month {month!r} is in the future")

    next_first = dt.date(year + 1, 1, 1) if mon == 12 else dt.date(year, mon + 1, 1)

    if first == current_first:
        return first, today, None
    until = next_first - dt.timedelta(days=1)
    roster_as_of = dt.datetime(next_first.year, next_first.month, next_first.day)
    return first, until, roster_as_of
