"""SCIM 2.0 ingestion endpoints. HTTP adapter only -- no `select(` here.

Reachable from identity provider's cloud via an oauth2-proxy skip-auth-route, so it
carries its own fail-closed bearer (app/scim/auth.py). It exposes NO /api/*
route and reads no cost data: a stolen SCIM token can corrupt group
membership, but cannot read spend or the daily_* tables.
"""

import datetime as dt
import re
import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.scim.auth import require_scim_token
from app.scim.schemas import ScimError, group_resource, list_response, user_resource
from app.services import scim_sync

router = APIRouter(
    prefix="/scim/v2",
    tags=["scim"],
    dependencies=[Depends(require_scim_token)],
)

_USERNAME_EQ = re.compile(r'^\s*userName\s+eq\s+"(?P<value>[^"]*)"\s*$', re.IGNORECASE)

_DISPLAYNAME_EQ = re.compile(
    r'^\s*displayName\s+eq\s+"(?P<value>[^"]*)"\s*$', re.IGNORECASE
)


def _primary_email_or_none(payload: dict) -> str | None:
    """The primary email from an `emails` list, or None if none is supplied.

    None (not "") signals "the caller did not send an email at all" -- the
    caller must fall back to the STORED value, never to the empty string or
    to userName. Collapsing "not supplied" into a fallback-to-userName value
    is what silently corrupted `scim_users.email` (the join key to
    DailyUserStats.user_email) on a userName-only PATCH.
    """
    emails = payload.get("emails") or []
    for entry in emails:
        if isinstance(entry, dict) and entry.get("primary"):
            return str(entry.get("value") or "") or None
    for entry in emails:
        if isinstance(entry, dict):
            return str(entry.get("value") or "") or None
    return None


def _primary_email(payload: dict) -> str:
    """Create-path only: a userName-derived email is a reasonable default
    when a brand new user arrives with no `emails` array at all. Never use
    this on the update path -- see `_primary_email_or_none`.
    """
    return _primary_email_or_none(payload) or str(payload.get("userName") or "")


def _email_from_operations(payload: dict) -> str | None:
    """Email supplied via PATCH `Operations`, honoring three wire forms:
    `{"op":"replace","path":"emails","value":[...]}` (list of dicts),
    `{"op":"replace","value":{"emails":[...]}}` (dict-value), and the RFC
    7644 sub-attribute path form `{"path":"emails[type eq \"work\"].value",
    "value":"x@y.com"}` (a bare scalar string). Returns None -- never "" and
    never a raised exception -- when Operations does not mention a USABLE
    email, so the F2 guard still applies: a malformed or junk value must
    fall back to the stored email, not corrupt it and not 500.
    """
    for op in payload.get("Operations") or []:
        path = str(op.get("path") or "")
        value = op.get("value")
        if path == "emails" or path.startswith("emails"):
            if isinstance(value, str):
                scalar_email = value.strip().lower()
                if scalar_email:
                    return scalar_email
                continue
            entries = value if isinstance(value, list) else [value]
            found = _primary_email_or_none({"emails": entries})
            if found is not None:
                return found
        elif isinstance(value, dict) and "emails" in value:
            found = _primary_email_or_none({"emails": value["emails"]})
            if found is not None:
                return found
    return None


def _user_name_from_operations(payload: dict) -> str | None:
    """userName supplied via PATCH `Operations`, honoring both wire forms:
    `{"op":"replace","path":"userName","value":"..."}` and
    `{"op":"replace","value":{"userName":"..."}}`.
    """
    for op in payload.get("Operations") or []:
        path = str(op.get("path") or "")
        value = op.get("value")
        if path == "userName" and isinstance(value, str) and value:
            return value
        if isinstance(value, dict) and value.get("userName"):
            return str(value["userName"])
    return None


def _active_from_operations(payload: dict) -> bool | None:
    """active supplied via PATCH `Operations`, honoring both wire forms:
    `{"op":"replace","path":"active","value":false}` and
    `{"op":"replace","value":{"active":false}}`.
    """
    for op in payload.get("Operations") or []:
        path = str(op.get("path") or "")
        value = op.get("value")
        if path == "active" and isinstance(value, bool):
            return value
        if isinstance(value, dict) and "active" in value:
            return bool(value["active"])
    return None


_MEMBERS_FILTER = re.compile(
    r'^members\[\s*value\s+eq\s+"(?P<value>[^"]*)"\s*\]$', re.IGNORECASE
)


def _paginate(resources: list[dict], start_index: int, count: int) -> dict:
    offset = max(start_index - 1, 0)
    return list_response(
        resources[offset : offset + count], len(resources), start_index, count
    )


@router.get("/ServiceProviderConfig")
def service_provider_config() -> dict:
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
        "patch": {"supported": True},
        "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "filter": {"supported": True, "maxResults": 200},
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        "etag": {"supported": False},
        "authenticationSchemes": [
            {"type": "oauthbearertoken", "name": "OAuth Bearer Token",
             "description": "Static bearer token"}
        ],
    }


@router.get("/Users")
def get_users(
    startIndex: int = Query(1, ge=1),  # noqa: N803 -- SCIM wire name
    count: int = Query(100, ge=1, le=200),
    filter: str | None = Query(default=None),  # noqa: A002 -- SCIM wire name
    db: Session = Depends(get_db),
) -> dict:
    user_name = None
    if filter is not None:
        match = _USERNAME_EQ.match(filter)
        if match is None:
            raise ScimError(400, f"unsupported filter: {filter}", "invalidFilter")
        user_name = match.group("value")
    users = scim_sync.list_scim_users(db, user_name=user_name)
    resources = [
        user_resource(u.scim_id, u.user_name, u.email, u.active) for u in users
    ]
    return _paginate(resources, startIndex, count)


@router.get("/Users/{scim_id}")
def get_user(scim_id: str, db: Session = Depends(get_db)) -> dict:
    existing = scim_sync.list_scim_users(db)
    user = next((u for u in existing if u.scim_id == scim_id), None)
    if user is None:
        raise ScimError(404, f"user {scim_id} not found")
    return user_resource(user.scim_id, user.user_name, user.email, user.active)


@router.post("/Users", status_code=201)
def create_user(payload: dict, db: Session = Depends(get_db)) -> dict:
    email = _primary_email(payload)
    user_name = str(payload.get("userName") or "")

    existing = scim_sync.find_user_by_email_or_username(db, needle=email or user_name)
    if existing is not None:
        scim_id = existing.scim_id
    else:
        scim_id = str(payload.get("id") or payload.get("externalId") or "").strip()
        if not scim_id:
            scim_id = str(uuid.uuid4())
    user = scim_sync.upsert_user(
        db,
        scim_id=scim_id,
        email=email,
        user_name=user_name,
        active=bool(payload.get("active", True)),
        now=dt.datetime.utcnow(),
    )
    db.commit()
    return user_resource(user.scim_id, user.user_name, user.email, user.active)


@router.put("/Users/{scim_id}")
@router.patch("/Users/{scim_id}")
def update_user(scim_id: str, payload: dict, db: Session = Depends(get_db)) -> dict:
    existing = scim_sync.list_scim_users(db)
    current = next((u for u in existing if u.scim_id == scim_id), None)
    if current is None:
        raise ScimError(404, f"user {scim_id} not found")
    active = payload.get("active")
    if active is None:
        active = _active_from_operations(payload)
    email = _primary_email_or_none(payload)
    if email is None:
        email = _email_from_operations(payload)
    if email is None:
        email = current.email
    user_name = payload.get("userName") or _user_name_from_operations(payload)
    user = scim_sync.upsert_user(
        db,
        scim_id=scim_id,
        email=email,
        user_name=str(user_name or current.user_name),
        active=current.active if active is None else bool(active),
        now=dt.datetime.utcnow(),
    )
    db.commit()
    return user_resource(user.scim_id, user.user_name, user.email, user.active)


@router.delete("/Users/{scim_id}", status_code=204)
def delete_user(scim_id: str, db: Session = Depends(get_db)) -> Response:
    if not scim_sync.deactivate_user(db, scim_id=scim_id, now=dt.datetime.utcnow()):
        raise ScimError(404, f"user {scim_id} not found")
    db.commit()
    return Response(status_code=204)


@router.get("/Groups")
def get_groups(
    startIndex: int = Query(1, ge=1),  # noqa: N803 -- SCIM wire name
    count: int = Query(100, ge=1, le=200),
    filter: str | None = Query(default=None),  # noqa: A002 -- SCIM wire name
    db: Session = Depends(get_db),
) -> dict:
    display_name = None
    if filter is not None:
        match = _DISPLAYNAME_EQ.match(filter)
        if match is None:
            raise ScimError(400, f"unsupported filter: {filter}", "invalidFilter")
        display_name = match.group("value")
    resources = [
        group_resource(g.scim_id, g.display_name, members)
        for g, members in scim_sync.list_groups_with_members(db)
        if display_name is None or g.display_name == display_name
    ]
    return _paginate(resources, startIndex, count)


@router.get("/Groups/{scim_id}")
def get_group(scim_id: str, db: Session = Depends(get_db)) -> dict:
    for group, members in scim_sync.list_groups_with_members(db):
        if group.scim_id == scim_id:
            return group_resource(group.scim_id, group.display_name, members)
    raise ScimError(404, f"group {scim_id} not found")


@router.post("/Groups", status_code=201)
def create_group(payload: dict, db: Session = Depends(get_db)) -> dict:
    scim_id = str(payload.get("id") or payload.get("externalId") or "").strip()
    if not scim_id:
        scim_id = str(uuid.uuid4())
    members = [str(m.get("value")) for m in (payload.get("members") or [])]
    group = scim_sync.upsert_group(
        db,
        scim_id=scim_id,
        display_name=str(payload.get("displayName") or ""),
        member_scim_ids=members,
        now=dt.datetime.utcnow(),
    )
    db.commit()
    return group_resource(group.scim_id, group.display_name, members)


@router.put("/Groups/{scim_id}")
def replace_group(scim_id: str, payload: dict, db: Session = Depends(get_db)) -> dict:
    members = [str(m.get("value")) for m in (payload.get("members") or [])]
    group = scim_sync.upsert_group(
        db,
        scim_id=scim_id,
        display_name=str(payload.get("displayName") or ""),
        member_scim_ids=members,
        now=dt.datetime.utcnow(),
    )
    db.commit()
    return group_resource(group.scim_id, group.display_name, members)


@router.patch("/Groups/{scim_id}")
def patch_group(scim_id: str, payload: dict, db: Session = Depends(get_db)) -> dict:
    existing_groups = scim_sync.list_groups_with_members(db)
    if not any(g.scim_id == scim_id for g, _ in existing_groups):
        raise ScimError(404, f"group {scim_id} not found")

    add: list[str] = []
    remove: list[str] = []
    display_name: str | None = None
    for op in payload.get("Operations") or []:
        kind = str(op.get("op") or "").lower()
        path = str(op.get("path") or "")
        value = op.get("value")
        if path == "members" or path.startswith("members"):
            if isinstance(value, list) or value is not None:
                entries = value if isinstance(value, list) else [value]
                ids = [
                    str(e.get("value"))
                    for e in entries
                    if isinstance(e, dict) and e.get("value")
                ]
            else:
                filter_match = _MEMBERS_FILTER.match(path)
                ids = [filter_match.group("value")] if filter_match else []
            if kind in ("add", "replace"):
                add.extend(ids)
            elif kind == "remove":
                remove.extend(ids)
        elif path == "displayName" and isinstance(value, str):
            display_name = value
        elif isinstance(value, dict) and "displayName" in value:
            display_name = str(value["displayName"])

    if display_name is not None:
        scim_sync.upsert_group(
            db,
            scim_id=scim_id,
            display_name=display_name,
            member_scim_ids=None,
            now=dt.datetime.utcnow(),
        )
    if add or remove:
        scim_sync.apply_member_patch(
            db, group_scim_id=scim_id, add=add, remove=remove
        )
    db.commit()
    for group, members in scim_sync.list_groups_with_members(db):
        if group.scim_id == scim_id:
            return group_resource(group.scim_id, group.display_name, members)
    raise ScimError(404, f"group {scim_id} not found")


@router.delete("/Groups/{scim_id}", status_code=204)
def remove_group(scim_id: str, db: Session = Depends(get_db)) -> Response:
    if not scim_sync.delete_group(db, scim_id=scim_id):
        raise ScimError(404, f"group {scim_id} not found")
    db.commit()
    return Response(status_code=204)
