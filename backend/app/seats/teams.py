"""Derive a member's teams from MemberSnapshot at read time."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import MemberSnapshot
from app.seats.parser import canonical

TIER_RANK = {"unassigned": 0, "standard": 1, "premium": 2}


@dataclass(frozen=True)
class TeamMembership:
    org_name: str
    seat_tier: str
    name: str
    role: str
    status: str


def _upload_ids_as_of(db: Session, cutoff: dt.datetime | None) -> set[str]:
    """The upload_id of the MOST RECENT upload for each org_name, optionally
    restricted to batches uploaded before `cutoff`.

    Re-uploading the same team produces a new MemberSnapshot batch (a new
    upload_id) without deleting the old one, so a roster comparison must only
    ever look at the latest batch per org — otherwise a member removed from a
    team (present in upload 1, absent from upload 2) would keep showing that
    team forever because their upload-1 row never gets superseded by a
    same-email row (there isn't one).

    `max(id)`, not `max(uploaded_at)`: two uploads of the same org can share a
    timestamp (the API stamps a single `utcnow()` per request; tests reuse
    one fixed datetime across calls), and the autoincrement id is the only
    strict insertion order available.

    `cutoff=None` means "no restriction" (today's live roster). A non-None
    cutoff restricts the candidate rows to `uploaded_at < cutoff` BEFORE
    taking `max(id)`, so an org with no upload before the cutoff is simply
    absent from the result rather than falling back to a later batch — this
    is what lets the seats month filter reconstruct "the roster as of month
    end" from upload history (see app/services/seats.py).
    """
    id_stmt = select(func.max(MemberSnapshot.id))
    if cutoff is not None:
        id_stmt = id_stmt.where(MemberSnapshot.uploaded_at < cutoff)
    newest_id_per_org = id_stmt.group_by(MemberSnapshot.org_name).scalar_subquery()
    return set(
        db.execute(
            select(MemberSnapshot.upload_id).where(MemberSnapshot.id.in_(newest_id_per_org))
        )
        .scalars()
        .all()
    )


def teams_as_of(db: Session, cutoff: dt.datetime | None) -> dict[str, list[TeamMembership]]:
    """Every member's team memberships as of `cutoff`, keyed by email.

    "As of `cutoff`" means: from the latest upload_id per org_name among
    batches with `uploaded_at < cutoff` only (see `_upload_ids_as_of`), so a
    superseded roster (a re-upload, or a member removed from a later upload of
    the same team) never leaks into the result, and no upload that happened on
    or after `cutoff` is visible either. `cutoff=None` means "no restriction"
    — today's live roster, equivalent to the old `all_current_teams`. One DB
    round trip for `_upload_ids_as_of` plus one for the snapshots, regardless
    of how many members exist — call this once per request rather than per
    member.
    """
    upload_ids = _upload_ids_as_of(db, cutoff)
    if not upload_ids:
        return {}
    snapshots = (
        db.execute(select(MemberSnapshot).where(MemberSnapshot.upload_id.in_(upload_ids)))
        .scalars()
        .all()
    )
    by_email: dict[str, list[TeamMembership]] = defaultdict(list)
    for snap in snapshots:
        if not snap.email:
            continue
        by_email[snap.email].append(
            TeamMembership(
                org_name=snap.org_name,
                seat_tier=snap.seat_tier,
                name=snap.name,
                role=snap.role,
                status=snap.status,
            )
        )
    return dict(by_email)


def all_current_teams(db: Session) -> dict[str, list[TeamMembership]]:
    """Every member's CURRENT team memberships, keyed by email.

    Thin wrapper around `teams_as_of(db, None)` — kept as its own name because
    "current" (today's live roster) is by far the most common call site and
    reads better there than a bare `None` cutoff would.
    """
    return teams_as_of(db, None)


def roster_sources_as_of(db: Session, cutoff: dt.datetime | None) -> list[dict[str, object]]:
    """Which upload batch was selected per org for `teams_as_of(db, cutoff)`.

    Returns `[{"org_name": ..., "uploaded_at": <the batch's own timestamp>}]`,
    sorted by org_name, for every org that has a batch satisfying the cutoff
    — including one whose selected batch is the empty-upload tombstone (see
    app/seats/service.py), so a viewer can see WHICH upload a reconstructed
    past-month roster carried forward, even for an org that is currently
    empty. An org with no upload before the cutoff is simply absent, same as
    it is from `teams_as_of`.
    """
    upload_ids = _upload_ids_as_of(db, cutoff)
    if not upload_ids:
        return []
    rows = db.execute(
        select(MemberSnapshot.org_name, MemberSnapshot.uploaded_at)
        .where(MemberSnapshot.upload_id.in_(upload_ids))
        .distinct()
    ).all()
    return sorted(
        ({"org_name": org_name, "uploaded_at": uploaded_at} for org_name, uploaded_at in rows),
        key=lambda r: cast(str, r["org_name"]),
    )


def representative(teams: list[TeamMembership]) -> TeamMembership | None:
    """Pick ONE team's row to represent scalar (name/role/status/org_name)
    fields that OrgMember can only hold a single value of.

    An active membership always beats one that is not (e.g. a pending invite).

    Tier precedence: among those, the HIGHEST tier held on any team wins
    (premium > standard > unassigned, per TIER_RANK) -- e.g. unassigned on
    one team plus premium on another resolves to premium. Ties (the same top
    tier on two or more teams) are broken alphabetically by org_name, NEVER
    by upload recency, so the same set of teams always yields the same
    representative regardless of what order they were uploaded in.
    """
    if not teams:
        return None
    return min(
        teams,
        key=lambda t: (
            canonical(t.status) != "active",
            -TIER_RANK.get(t.seat_tier, -1),
            t.org_name,
        ),
    )
