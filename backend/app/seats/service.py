import datetime as dt
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import MemberSnapshot, OrgMember
from app.seats.parser import CANONICAL_COLUMNS, canonical
from app.seats.teams import all_current_teams, representative

# Advisory lock key. Retention cleanup and rollups use the neighbouring keys.
ROSTER_IMPORT_LOCK = 473180253


def lock_roster_imports(db: Session) -> None:
    """Make roster imports take turns until commit, as they write shared rows."""
    db.execute(select(func.pg_advisory_xact_lock(ROSTER_IMPORT_LOCK)))


def import_members(
    db: Session, rows: list[dict], org_name: str, uploaded_at: dt.datetime
) -> dict:
    lock_roster_imports(db)
    upload_id = str(uuid.uuid4())
    new = updated = 0
    rows = [
        {**row, **{col: canonical(str(row.get(col) or "")) for col in CANONICAL_COLUMNS}}
        for row in rows
    ]
    for row in rows:
        member = db.execute(
            select(OrgMember).where(OrgMember.email == row["email"])
        ).scalar_one_or_none()
        if member is None:
            member = OrgMember(email=row["email"])
            db.add(member)
            new += 1
        else:
            updated += 1
        member.updated_at = uploaded_at
        db.add(
            MemberSnapshot(
                upload_id=upload_id,
                uploaded_at=uploaded_at,
                email=row["email"],
                name=row["name"],
                role=row["role"],
                status=row["status"],
                seat_tier=row["seat_tier"],
                org_name=org_name,
            )
        )
    if not rows:
        db.add(
            MemberSnapshot(
                upload_id=upload_id,
                uploaded_at=uploaded_at,
                email="",
                name="",
                role="",
                status="",
                seat_tier="",
                org_name=org_name,
            )
        )
        db.flush()

    affected_emails = set(
        db.execute(
            select(MemberSnapshot.email).where(MemberSnapshot.org_name == org_name).distinct()
        )
        .scalars()
        .all()
    )
    # Members can outlive the older uploads that listed them on this team.
    affected_emails.update(
        db.execute(select(OrgMember.email).where(OrgMember.org_name == org_name)).scalars()
    )
    by_email = all_current_teams(db)
    for email in affected_emails:
        member = db.execute(
            select(OrgMember).where(OrgMember.email == email)
        ).scalar_one_or_none()
        if member is None:
            continue
        teams = by_email.get(email, [])
        rep = representative(teams)
        if rep is None:
            db.delete(member)
        else:
            member.seat_tier = rep.seat_tier
            member.org_name = rep.org_name
            member.name = rep.name
            member.role = rep.role
            member.status = rep.status
    db.commit()
    return {"upload_id": upload_id, "members": len(rows), "new": new, "updated": updated}
