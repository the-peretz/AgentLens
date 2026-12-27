"""SCIM 2.0 wire shapes. No DB access.

Two protocol details identity provider is unforgiving about:
  * `startIndex` is 1-BASED (RFC 7644 §3.4.2.4). Off-by-one here makes
    identity provider silently skip or duplicate records while reconciling.
  * Errors use the SCIM error schema, not FastAPI's {"detail": ...} --
    identity provider parses them to decide whether to retry.
"""

LIST_RESPONSE_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
ERROR_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:Error"
USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
GROUP_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Group"


def list_response(
    resources: list[dict], total: int, start_index: int, count: int
) -> dict:
    return {
        "schemas": [LIST_RESPONSE_SCHEMA],
        "totalResults": total,
        "startIndex": start_index,
        "itemsPerPage": len(resources),
        "Resources": resources,
    }


def scim_error(status: int, detail: str, scim_type: str | None = None) -> dict:
    body: dict = {"schemas": [ERROR_SCHEMA], "status": str(status), "detail": detail}
    if scim_type is not None:
        body["scimType"] = scim_type
    return body


class ScimError(Exception):
    """Raise instead of FastAPI's `HTTPException` for any SCIM error response.

    `HTTPException(status, detail=scim_error(...))` serializes as
    `{"detail": {...}}` -- nesting the SCIM envelope under FastAPI's own
    "detail" key instead of putting `schemas` at the response root as RFC
    7644 §3.12 requires. This carries the status and body separately so a
    dedicated exception handler (registered in app/main.py, alongside the
    existing ScimAuthError handler) can return the body unwrapped.
    """

    def __init__(self, status: int, detail: str, scim_type: str | None = None) -> None:
        self.status = status
        self.body = scim_error(status, detail, scim_type)
        super().__init__(detail)


def user_resource(scim_id: str, user_name: str, email: str, active: bool) -> dict:
    return {
        "schemas": [USER_SCHEMA],
        "id": scim_id,
        "userName": user_name,
        "emails": [{"value": email, "primary": True}],
        "active": active,
    }


def group_resource(scim_id: str, display_name: str, member_ids: list[str]) -> dict:
    return {
        "schemas": [GROUP_SCHEMA],
        "id": scim_id,
        "displayName": display_name,
        "members": [{"value": m} for m in member_ids],
    }
