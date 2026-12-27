"""People identity provider deactivated (SCIM) who still hold a Claude seat.

Deactivation is only reported after GRACE, so a person removed and re-added
within the window is not flagged. A person counts as deactivated only when
no ACTIVE scim row exists for their email; a duplicate row that is still
active means they are not outstanding.

SCIM emails are lowercased at write (scim_sync.upsert_user), so the SQL join
is exact. Seat emails are lowercased here, when keyed into the seat map.
"""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from typing import cast

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, aliased

from app.models import ScimUser
from app.seats.teams import TeamMembership, all_current_teams, roster_sources_as_of

GRACE = dt.timedelta(hours=48)
STALE_AFTER = dt.timedelta(hours=48)
NOT_SYNCING_AFTER = dt.timedelta(days=14)


@dataclass(frozen=True)
class OutstandingSeat:
    email: str
    teams: list[TeamMembership]
    deactivated_at: dt.datetime | None


@dataclass(frozen=True)
class TeamSync:
    org_name: str
    uploaded_at: dt.datetime


@dataclass(frozen=True)
class RevocationReport:
    outstanding: list[OutstandingSeat]
    roster: list[TeamSync]
    stale: list[TeamSync]


def _deactivated_emails(db: Session) -> dict[str, dt.datetime | None]:
    """Email -> latest deactivation time, for emails with no active row.

    `max` over the timestamp ignores NULLs, so the result is NULL only when
    every inactive row for the email is a legacy NULL. Never aggregate over
    the boolean `active` column: that passes SQLite and fails on Postgres.
    """
    inactive = aliased(ScimUser)
    active = aliased(ScimUser)
    rows = db.execute(
        select(inactive.email, func.max(inactive.deactivated_at))
        .where(
            inactive.active.is_(False),
            ~exists()
            .where(active.email == inactive.email, active.active.is_(True))
            .correlate(inactive),
        )
        .group_by(inactive.email)
    ).all()
    return {email: deactivated_at for email, deactivated_at in rows}


def build_revocation_report(db: Session, *, now: dt.datetime) -> RevocationReport:
    seats: dict[str, list[TeamMembership]] = defaultdict(list)
    for email, teams in all_current_teams(db).items():
        seats[email.lower()].extend(teams)

    cutoff = now - GRACE
    outstanding: list[OutstandingSeat] = []
    for email, deactivated_at in _deactivated_emails(db).items():
        teams = seats.get(email) or []
        if not teams:
            continue
        if deactivated_at is not None and deactivated_at >= cutoff:
            continue
        outstanding.append(
            OutstandingSeat(
                email=email,
                teams=sorted(teams, key=lambda t: t.org_name),
                deactivated_at=deactivated_at,
            )
        )
    outstanding.sort(
        key=lambda o: (
            o.deactivated_at is not None,
            o.deactivated_at or dt.datetime.min,
            o.email,
        )
    )

    roster = [
        TeamSync(org_name=str(src["org_name"]), uploaded_at=cast(dt.datetime, src["uploaded_at"]))
        for src in roster_sources_as_of(db, None)
    ]
    stale_before = now - STALE_AFTER
    stale = [t for t in roster if t.uploaded_at < stale_before]
    return RevocationReport(outstanding=outstanding, roster=roster, stale=stale)
