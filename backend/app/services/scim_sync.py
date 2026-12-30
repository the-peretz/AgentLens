"""Persistence for SCIM-pushed users and groups.

Lives in services/ (not app/scim/router.py) because `select(` is forbidden in
the HTTP-adapter layers. The router validates wire shapes and calls these.

Emails are lowercased HERE, at the write boundary, exactly as
app/seats/parser.py does for the CSV -- so nothing downstream ever has to
case-fold at comparison time.
"""

import datetime as dt

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import Insert as PgInsert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import Insert as SqliteInsert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import ScimGroup, ScimGroupMember, ScimUser


def find_user_by_email_or_username(db: Session, *, needle: str) -> ScimUser | None:
    """Look up a user by email OR userName, INCLUDING inactive (soft-deleted)
    ones -- for create-time deduplication.

    identity provider's Custom SCIM client asserts email/userName uniqueness before
    provisioning: "we assert that there's only one (1) user, otherwise, we
    don't provision the user." Confirmed live: a repeated activation test
    against the same Test User Email, each POSTing with no client-supplied
    id (per RFC 7644 3.3, we generate a fresh uuid4 when none is given),
    created a NEW row every time rather than reusing the deactivated one
    from the prior run -- three soft-deleted rows for one email, which
    fails that uniqueness assertion even though every individual HTTP call
    in the test returned the correct status code. This lookup is what lets
    create_user reactivate the existing row instead of duplicating it.

    Excluding inactive rows would just move the duplication to "the second
    activation attempt creates row 2 because row 1 is inactive" -- the
    whole point is deactivated identity is still an identity for
    uniqueness purposes, exactly like OrgMember/DailyUserStats never
    hard-delete either.
    """
    needle = needle.strip().lower()
    return db.execute(
        select(ScimUser).where(
            or_(ScimUser.email == needle, func.lower(ScimUser.user_name) == needle)
        )
    ).scalars().first()


def _apply_active(user: ScimUser, active: bool, now: dt.datetime) -> None:
    """Shared by every path that sets active, so they cannot drift apart.

    `user.active is not False` means "was active or brand new" (a new row's
    `active` is still None until flush). A row already inactive keeps its
    timestamp, including NULL on rows deactivated before the column existed.
    """
    if active:
        user.active = True
        user.deactivated_at = None
        return
    if user.active is not False:
        user.deactivated_at = now
    user.active = False


def upsert_user(
    db: Session,
    *,
    scim_id: str,
    email: str,
    user_name: str,
    active: bool,
    now: dt.datetime,
) -> ScimUser:
    user = db.execute(
        select(ScimUser).where(ScimUser.scim_id == scim_id)
    ).scalar_one_or_none()
    if user is None:
        user = ScimUser(scim_id=scim_id)
        db.add(user)
    user.email = email.strip().lower()
    user.user_name = user_name.strip()
    _apply_active(user, active, now)
    user.updated_at = now
    return user


def deactivate_user(db: Session, *, scim_id: str, now: dt.datetime) -> bool:
    """Soft delete. Returns False if the user is unknown (SCIM 404)."""
    user = db.execute(
        select(ScimUser).where(ScimUser.scim_id == scim_id)
    ).scalar_one_or_none()
    if user is None:
        return False
    _apply_active(user, False, now)
    user.updated_at = now
    return True


def upsert_group(
    db: Session,
    *,
    scim_id: str,
    display_name: str,
    member_scim_ids: list[str] | None,
    now: dt.datetime,
) -> ScimGroup:
    """Create or update a group.

    `member_scim_ids=None` means "membership not supplied" (e.g. a
    rename-only PATCH) and leaves existing membership untouched. An empty
    LIST means "this group now has no members". Collapsing the two would make
    a rename silently empty the group.
    """
    group = db.execute(
        select(ScimGroup).where(ScimGroup.scim_id == scim_id)
    ).scalar_one_or_none()
    if group is None:
        group = ScimGroup(scim_id=scim_id)
        db.add(group)
    group.display_name = display_name.strip()
    group.updated_at = now
    if member_scim_ids is not None:
        db.execute(
            delete(ScimGroupMember).where(ScimGroupMember.group_scim_id == scim_id)
        )
        for user_scim_id in dict.fromkeys(member_scim_ids):
            db.add(
                ScimGroupMember(group_scim_id=scim_id, user_scim_id=user_scim_id)
            )
    return group


def apply_member_patch(
    db: Session, *, group_scim_id: str, add: list[str], remove: list[str], clear: bool = False
) -> None:
    """Incremental membership change -- the day-to-day churn operation.

    Idempotent in both directions: adding an existing member is a no-op
    rather than a PK violation, and removing an absent one is a no-op rather
    than an error. identity provider re-sends operations, and raising here stalls the
    entire sync.

    `clear` drops every current member first (a SCIM `replace`).
    """
    if clear:
        db.execute(
            delete(ScimGroupMember).where(ScimGroupMember.group_scim_id == group_scim_id)
        )
    if remove:
        db.execute(
            delete(ScimGroupMember).where(
                ScimGroupMember.group_scim_id == group_scim_id,
                ScimGroupMember.user_scim_id.in_(remove),
            )
        )
    if add:
        rows = [
            {"group_scim_id": group_scim_id, "user_scim_id": user_scim_id}
            for user_scim_id in dict.fromkeys(add)
        ]
        dialect = db.get_bind().dialect.name
        stmt: PgInsert | SqliteInsert
        if dialect == "postgresql":
            stmt = pg_insert(ScimGroupMember).values(rows).on_conflict_do_nothing()
        elif dialect == "sqlite":
            stmt = sqlite_insert(ScimGroupMember).values(rows).on_conflict_do_nothing()
        else:
            raise NotImplementedError(f"idempotent member insert for {dialect!r}")
        db.execute(stmt)


def delete_group(db: Session, *, scim_id: str) -> bool:
    """Remove a group and its memberships. Users are untouched."""
    group = db.execute(
        select(ScimGroup).where(ScimGroup.scim_id == scim_id)
    ).scalar_one_or_none()
    if group is None:
        return False
    db.execute(delete(ScimGroupMember).where(ScimGroupMember.group_scim_id == scim_id))
    db.delete(group)
    return True


def list_scim_users(db: Session, *, user_name: str | None = None) -> list[ScimUser]:
    """All SCIM users, optionally filtered by exact userName/email.

    Includes inactive users: identity provider's reconciliation must be able to SEE a
    deprovisioned person, or it will create them again.
    """
    stmt = select(ScimUser).order_by(ScimUser.scim_id)
    if user_name is not None:
        needle = user_name.strip().lower()
        stmt = stmt.where(
            or_(ScimUser.email == needle, func.lower(ScimUser.user_name) == needle)
        )
    return list(db.execute(stmt).scalars().all())


def list_groups_with_members(db: Session) -> list[tuple[ScimGroup, list[str]]]:
    groups = list(db.execute(select(ScimGroup).order_by(ScimGroup.scim_id)).scalars().all())
    rows = db.execute(
        select(ScimGroupMember.group_scim_id, ScimGroupMember.user_scim_id)
    ).all()
    by_group: dict[str, list[str]] = {}
    for group_id, user_id in rows:
        by_group.setdefault(group_id, []).append(user_id)
    return [(g, sorted(by_group.get(g.scim_id, []))) for g in groups]
