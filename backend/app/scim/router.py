"""SCIM 2.0 ingestion endpoints. HTTP adapter only -- no `select(` here.

Reachable from identity provider's cloud via an oauth2-proxy skip-auth-route, so it
carries its own fail-closed bearer (app/scim/auth.py). It exposes NO /api/*
route and reads no cost data: a stolen SCIM token can corrupt group
membership, but cannot read spend or the daily_* tables.
"""

import contextlib
import datetime as dt
import re
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.exc import IntegrityError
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


def _primary_email(payload: dict, user_name: str) -> str:
    """Create-path only: a userName-derived email is a reasonable default
    when a brand new user arrives with no `emails` array at all. Never use
    this on the update path -- see `_primary_email_or_none`.
    """
    return _primary_email_or_none(payload) or user_name


_CORE_PREFIX = re.compile(
    r"^urn:ietf:params:scim:schemas:core:2\.0:(User|Group):", re.IGNORECASE
)

Operation = tuple[str, str, object]  # (add | replace | remove, attribute path, value)


def _operations(payload: dict) -> list[Operation]:
    """PATCH `Operations` (RFC 7644 3.5.2) as one entry per targeted attribute.

    Operation names are case-insensitive. An operation without a path carries
    an object of attributes, which is expanded into one entry per attribute.
    """
    operations = payload.get("Operations")
    if not isinstance(operations, list):
        raise ScimError(400, "Operations must be a list", "invalidSyntax")
    found: list[Operation] = []
    for operation in operations:
        if not isinstance(operation, dict):
            raise ScimError(400, "each operation must be an object", "invalidSyntax")
        kind = str(operation.get("op") or "").lower()
        if kind not in ("add", "replace", "remove"):
            raise ScimError(400, "op must be add, replace or remove", "invalidSyntax")
        path = operation.get("path") or ""
        if not isinstance(path, str):
            raise ScimError(400, "path must be a string", "invalidPath")
        value = operation.get("value")
        if path:
            found.append((kind, _CORE_PREFIX.sub("", path), value))
        elif kind == "remove":
            raise ScimError(400, "remove requires a path", "noTarget")
        elif isinstance(value, dict):
            found.extend((kind, _CORE_PREFIX.sub("", str(k)), v) for k, v in value.items())
        else:
            raise ScimError(400, "an operation without a path needs an object", "invalidValue")
    return found


def _unwrap(value: object) -> object:
    """The string in a one-entry list `[{"value": "..."}]`; anything else unchanged."""
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        inner = value[0].get("value")
        if isinstance(inner, str):
            return inner
    return value


def _text(value: object, attribute: str) -> str:
    value = _unwrap(value)
    if isinstance(value, str):
        return value
    raise ScimError(400, f"{attribute} must be a string", "invalidValue")


def _optional_text(payload: dict, attribute: str) -> str:
    value = payload.get(attribute)
    return "" if value is None else _text(value, attribute)


def _boolean(value: object) -> bool:
    """A JSON boolean, or the text "true" or "false" in any case."""
    value = _unwrap(value)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    raise ScimError(400, "active must be true or false", "invalidValue")


def _email_from_operations(operations: list[Operation]) -> str | None:
    """Email supplied via PATCH, as `emails` (a list or one entry) or as the
    sub-attribute path form `emails[type eq "work"].value` with a scalar
    string. Returns None -- never "" and never a raised exception -- when no
    USABLE email is mentioned, so the F2 guard still applies: a malformed or
    junk value must fall back to the stored email, not corrupt it and not 500.
    """
    for kind, path, value in operations:
        if kind == "remove" or not path.lower().startswith("emails"):
            continue
        if isinstance(value, str):
            scalar_email = value.strip().lower()
            if scalar_email:
                return scalar_email
            continue
        entries = value if isinstance(value, list) else [value]
        found = _primary_email_or_none({"emails": entries})
        if found is not None:
            return found
    return None


def _user_name_from_operations(operations: list[Operation]) -> str | None:
    """userName supplied via PATCH."""
    user_name = None
    for kind, path, value in operations:
        if kind != "remove" and path.lower() == "username":
            user_name = _text(value, "userName") or user_name
    return user_name


def _active_from_operations(operations: list[Operation]) -> bool | None:
    """active supplied via PATCH; the last operation on it wins."""
    active = None
    for kind, path, value in operations:
        if path.lower() != "active":
            continue
        if kind == "remove":
            raise ScimError(400, "active cannot be removed", "invalidValue")
        active = _boolean(value)
    return active


_MEMBERS_FILTER = re.compile(
    r'^members\[\s*value\s+eq\s+"(?P<value>[^"]*)"\s*\]$', re.IGNORECASE
)


def _member_ids(value: object) -> list[str]:
    """User ids from a `members` value: one `{"value": id}` object or a list of them."""
    entries = value if isinstance(value, list) else [value]
    if not all(isinstance(e, dict) and e.get("value") for e in entries):
        raise ScimError(400, "each member needs a value", "invalidValue")
    return [str(e["value"]) for e in entries]


def _group_operations(payload: dict) -> list[tuple[str, str | list[str]]]:
    """Validate a whole group PATCH before any of it is applied.

    Returns ("rename", name), ("add", ids), ("remove", ids) and
    ("replace", ids) steps in request order. Attributes that are not stored,
    such as externalId, are accepted and skipped.
    """
    steps: list[tuple[str, str | list[str]]] = []
    for kind, path, value in _operations(payload):
        attribute = path.lower()
        if attribute == "displayname":
            if kind == "remove":
                raise ScimError(400, "displayName cannot be removed", "invalidValue")
            steps.append(("rename", _text(value, "displayName")))
        elif attribute == "members":
            if kind == "remove" and value is None:
                steps.append(("replace", []))  # remove every member
            else:
                steps.append((kind, _member_ids(value)))
        elif attribute.startswith("members"):
            selected = _MEMBERS_FILTER.match(path)
            if kind != "remove" or selected is None:
                raise ScimError(400, f"unsupported path: {path}", "invalidPath")
            steps.append(("remove", [selected.group("value")]))
    return steps


def _without_members(excluded: str | None) -> bool:
    names = (excluded or "").split(",")
    return any(n.strip().lower().rsplit(":", 1)[-1] == "members" for n in names)


def _group(scim_id: str, display_name: str, members: list[str], excluded: str | None) -> dict:
    resource = group_resource(scim_id, display_name, members)
    if _without_members(excluded):
        del resource["members"]
    return resource


@contextlib.contextmanager
def _unique_group_name(db: Session) -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        db.rollback()
        detail = "a group with this displayName already exists"
        raise ScimError(409, detail, "uniqueness") from exc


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
    user_name = _optional_text(payload, "userName")
    email = _primary_email(payload, user_name)
    active = True if payload.get("active") is None else _boolean(payload["active"])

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
        active=active,
        now=dt.datetime.utcnow(),
    )
    db.commit()
    return user_resource(user.scim_id, user.user_name, user.email, user.active)


@router.put("/Users/{scim_id}")
@router.patch("/Users/{scim_id}")
def update_user(
    scim_id: str, payload: dict, request: Request, db: Session = Depends(get_db)
) -> dict:
    existing = scim_sync.list_scim_users(db)
    current = next((u for u in existing if u.scim_id == scim_id), None)
    if current is None:
        raise ScimError(404, f"user {scim_id} not found")
    known = ("active", "userName", "emails", "displayName", "name", "externalId")
    bare_patch = request.method == "PATCH" and not any(k in payload for k in known)
    operations = _operations(payload) if bare_patch or "Operations" in payload else []
    active = None if payload.get("active") is None else _boolean(payload["active"])
    from_operations = _active_from_operations(operations)
    if from_operations is not None:
        active = from_operations
    email = _primary_email_or_none(payload)
    if email is None:
        email = _email_from_operations(operations)
    if email is None:
        email = current.email
    patched_name = _user_name_from_operations(operations)
    user_name = _optional_text(payload, "userName") or patched_name
    user = scim_sync.upsert_user(
        db,
        scim_id=scim_id,
        email=email,
        user_name=user_name or current.user_name,
        active=current.active if active is None else active,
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
    excludedAttributes: str | None = Query(default=None),  # noqa: N803 -- SCIM wire name
    db: Session = Depends(get_db),
) -> dict:
    display_name = None
    if filter is not None:
        match = _DISPLAYNAME_EQ.match(filter)
        if match is None:
            raise ScimError(400, f"unsupported filter: {filter}", "invalidFilter")
        display_name = match.group("value")
    resources = [
        _group(g.scim_id, g.display_name, members, excludedAttributes)
        for g, members in scim_sync.list_groups_with_members(db)
        if display_name is None or g.display_name == display_name
    ]
    return _paginate(resources, startIndex, count)


@router.get("/Groups/{scim_id}")
def get_group(
    scim_id: str,
    excludedAttributes: str | None = Query(default=None),  # noqa: N803 -- SCIM wire name
    db: Session = Depends(get_db),
) -> dict:
    for group, members in scim_sync.list_groups_with_members(db):
        if group.scim_id == scim_id:
            return _group(group.scim_id, group.display_name, members, excludedAttributes)
    raise ScimError(404, f"group {scim_id} not found")


@router.post("/Groups", status_code=201)
def create_group(payload: dict, db: Session = Depends(get_db)) -> dict:
    scim_id = str(payload.get("id") or payload.get("externalId") or "").strip()
    if not scim_id:
        scim_id = str(uuid.uuid4())
    members = _member_ids(payload.get("members") or [])
    display_name = _optional_text(payload, "displayName")
    with _unique_group_name(db):
        group = scim_sync.upsert_group(
            db,
            scim_id=scim_id,
            display_name=display_name,
            member_scim_ids=members,
            now=dt.datetime.utcnow(),
        )
        db.commit()
    return group_resource(group.scim_id, group.display_name, members)


@router.put("/Groups/{scim_id}")
def replace_group(scim_id: str, payload: dict, db: Session = Depends(get_db)) -> dict:
    members = _member_ids(payload.get("members") or [])
    display_name = _optional_text(payload, "displayName")
    with _unique_group_name(db):
        group = scim_sync.upsert_group(
            db,
            scim_id=scim_id,
            display_name=display_name,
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

    steps = _group_operations(payload)
    with _unique_group_name(db):
        for kind, value in steps:
            if isinstance(value, str):
                scim_sync.upsert_group(
                    db,
                    scim_id=scim_id,
                    display_name=value,
                    member_scim_ids=None,
                    now=dt.datetime.utcnow(),
                )
            else:
                scim_sync.apply_member_patch(
                    db,
                    group_scim_id=scim_id,
                    add=[] if kind == "remove" else value,
                    remove=value if kind == "remove" else [],
                    clear=kind == "replace",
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
