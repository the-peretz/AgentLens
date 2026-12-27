"""Read-time resolution of a identity provider group to a set of emails.

Mirrors app/seats/teams.py: membership is derived at READ time, never baked
into a rollup table or a primary key. One query per request, not one per
member.
"""

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    DailyCoworkUserStats,
    DailyUserStats,
    OrgMember,
    ScimGroup,
    ScimGroupMember,
    ScimUser,
)
from app.seats.parser import STATUS_ACTIVE, canonical


def resolve_group_emails(db: Session, group_name: str) -> set[str]:
    """Lowercased emails of the group's ACTIVE members.

    Raises LookupError if no such group exists. Deliberately NOT an empty
    set: an empty group and a misspelled group look identical downstream, and
    the silent version is how a typo gets read as "this team does nothing".
    Routes translate this to 404; services never raise HTTPException.
    """
    group = db.execute(
        select(ScimGroup).where(ScimGroup.display_name == group_name)
    ).scalar_one_or_none()
    if group is None:
        raise LookupError(f"unknown group: {group_name}")
    rows = db.execute(
        select(ScimUser.email)
        .join(ScimGroupMember, ScimGroupMember.user_scim_id == ScimUser.scim_id)
        .where(
            ScimGroupMember.group_scim_id == group.scim_id,
            ScimUser.active.is_(True),
        )
    )
    return {email for (email,) in rows}


def list_groups(db: Session) -> list[dict]:
    """Every group with its ACTIVE member count, for the filter dropdown.

    `member_count` counts active SCIM members -- everyone identity provider put in
    the group, seat or no seat. It is deliberately NOT the seat-holder
    intersection: it is the "18 members" half of the matched-count label,
    whose whole purpose is to expose the gap between group size and telemetry
    coverage.
    """
    counts: dict[str, int] = dict(
        db.execute(
            select(ScimGroupMember.group_scim_id, func.count())
            .join(ScimUser, ScimUser.scim_id == ScimGroupMember.user_scim_id)
            .where(ScimUser.active.is_(True))
            .group_by(ScimGroupMember.group_scim_id)
        ).tuples().all()
    )
    groups = db.execute(select(ScimGroup).order_by(ScimGroup.display_name)).scalars()
    return [
        {"name": g.display_name, "member_count": int(counts.get(g.scim_id, 0))}
        for g in groups
    ]


def reconcile_groups(db: Session, since: dt.date, until: dt.date) -> dict:
    """Diagnose the four-way email join that this whole feature rests on.

    oauth2-proxy, SCIM, the seats CSV and Coralogix each spell emails
    independently, but all four lowercase: oauth2-proxy in viewer.py, SCIM on
    write, the seats CSV in seats/parser.py, and Coralogix telemetry at the
    rollup boundary (app/rollup/aggregate.py's `_email`, used at every
    DailyUserStats write site and shared by cowork_aggregate.py). So a
    mixed-case telemetry email cannot silently drop someone from their group.
    The real exposure is narrower: a genuine identity variant -- an alias, a
    legacy domain, a display-name variant -- that is a different string even
    once lowercased. That person vanishes from their group's numbers with NO
    error: the filter returns a valid set, the IN clause matches nothing, and
    the dashboard shows a confidently wrong lower number.

    `scim_only` by itself is NOT a broken-join signal and must not be read as
    one. It conflates three populations this endpoint cannot otherwise tell
    apart: (a) people with no Claude Code seat at all -- expected, most of
    scim_only is this; (b) seat holders who were simply idle during the
    window -- also expected, and inflated by a narrow `days` (the route
    default is 30; `days=1` will report close to the whole org as scim_only
    for this reason alone, meaning nothing); and (c) seat holders who WERE
    active but whose telemetry email doesn't match their identity provider one --
    the only case this endpoint exists to catch. Seat adoption in this org
    is legitimately 44-70%, so seeing 30-56% of active SCIM users in
    scim_only in any given window is normal, not evidence of a broken join.

    `scim_only_with_seat` isolates (c) by intersecting scim_only against
    active OrgMember seat holders. THIS is the number to watch: a nonzero
    (and especially a large) scim_only_with_seat means someone who holds a
    seat produced no matching telemetry row all window, which is either an
    idle seat or an email mismatch -- worth a manual look either way, since a
    real mismatch silently understates that person's group's numbers.

    `telemetry_only` remains the cleanest join-break signal on its own:
    someone producing telemetry who is in no SCIM group at all is invisible
    to every group filter, and there is no legitimate reason for that
    population to be large.

    No auto-repair, deliberately: no fuzzy matching, no alias inference. A
    wrong guess silently attributes one person's usage to another, which is
    worse than a visible gap because nothing would ever reveal it.
    """
    scim_emails = set(
        db.execute(
            select(ScimUser.email)
            .join(ScimGroupMember, ScimGroupMember.user_scim_id == ScimUser.scim_id)
            .where(ScimUser.active.is_(True))
        )
        .scalars()
        .all()
    )
    cli = set(
        db.execute(
            select(DailyUserStats.user_email).where(
                DailyUserStats.date >= since, DailyUserStats.date <= until
            )
        )
        .scalars()
        .all()
    )
    desktop = set(
        db.execute(
            select(DailyCoworkUserStats.user_email).where(
                DailyCoworkUserStats.date >= since,
                DailyCoworkUserStats.date <= until,
            )
        )
        .scalars()
        .all()
    )
    telemetry = cli | desktop
    matched = sorted(scim_emails & telemetry)
    scim_only_set = scim_emails - telemetry
    scim_only = sorted(scim_only_set)
    telemetry_only = sorted(telemetry - scim_emails)
    seat_holder_emails = {
        m.email
        for m in db.execute(select(OrgMember)).scalars()
        if canonical(m.status) == STATUS_ACTIVE
    }
    scim_only_with_seat = sorted(scim_only_set & seat_holder_emails)
    return {
        "matched": matched,
        "matched_count": len(matched),
        "scim_only": scim_only,
        "scim_only_count": len(scim_only),
        "scim_only_with_seat": scim_only_with_seat,
        "scim_only_with_seat_count": len(scim_only_with_seat),
        "telemetry_only": telemetry_only,
        "telemetry_only_count": len(telemetry_only),
    }
