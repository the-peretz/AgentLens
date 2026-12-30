"""Role boundaries, SCIM provisioning, security history, posture windows and downloads."""

import csv
import datetime as dt
import io
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import models as m
from app.config import get_settings
from app.exporting import Column, csv_stream

ORIGIN = "https://dashboard.example.org"
AUDIT = "/api/security/audit"
SCIM = {"Authorization": "Bearer scim-test-value"}
TODAY = dt.datetime.now(dt.UTC).date()


def identity(user):
    return {"X-Forwarded-Email": f"{user}@example.org", "Origin": ORIGIN}


ADMIN = identity("admin")
MEMBER = identity("member")
SECURITY = identity("security")


@pytest.fixture(scope="module")
def client(database):
    from app.main import create_app

    with pytest.MonkeyPatch.context() as patch:
        settings = get_settings()
        patch.setattr(settings, "scim_enabled", True)
        patch.setattr(settings, "scim_bearer_token", "scim-test-value")
        patch.setattr(settings, "ingest_bearer_token", "ingest-test-value")
        patch.setattr(settings, "security_emails", "security@example.org")
        patch.setattr(settings, "security_internal_domains", "example.org")
        with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as http:
            yield http


@contextmanager
def rows(database, *records):
    """Insert records and remove every row of their tables afterwards."""
    tables = {type(r) for r in records}
    with Session(database) as db, db.begin():
        db.add_all(records)
    try:
        yield
    finally:
        with Session(database) as db, db.begin():
            for table in tables:
                db.execute(delete(table))


@pytest.fixture
def clean(database):
    def wipe():
        with Session(database) as db, db.begin():
            for table in (m.ScimGroupMember, m.ScimGroup, m.ScimUser, m.SecurityEvent):
                db.execute(delete(table))

    wipe()
    yield
    wipe()


# --- seat roster ---------------------------------------------------------------


def test_seat_roster_requires_admin(client):
    path = "/api/seats/adoption"
    assert client.get(path, headers=MEMBER).status_code == 403
    assert client.get(path, headers=SECURITY).status_code == 403
    assert client.get(path, headers=ADMIN).status_code == 200


# --- SCIM users ----------------------------------------------------------------


def make_user(client, name):
    result = client.post(
        "/scim/v2/Users",
        headers=SCIM,
        json={"userName": f"{name}@example.org", "externalId": name},
    )
    assert result.status_code == 201
    return result.json()["id"]


def patch_body(*operations):
    return {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": list(operations),
    }


def active_of(client, user):
    return client.get(f"/scim/v2/Users/{user}", headers=SCIM).json()["active"]


def set_active(client, user, form, value):
    url = f"/scim/v2/Users/{user}"
    if form == "path":
        body = patch_body({"op": "Replace", "path": "active", "value": value})
        return client.patch(url, headers=SCIM, json=body)
    if form == "no-path":
        body = patch_body({"op": "replace", "value": {"active": value}})
        return client.patch(url, headers=SCIM, json=body)
    body = {"userName": f"{user}@example.org", "active": value}
    return client.put(url, headers=SCIM, json=body)


@pytest.mark.parametrize("form", ["path", "no-path", "put"])
def test_scim_active_accepts_booleans_and_their_text_forms(client, clean, form):
    user = make_user(client, "person")
    for value, expected in (
        ("False", False),
        ("True", True),
        (False, False),
        (True, True),
        ("false", False),
        ("TRUE", True),
    ):
        result = set_active(client, user, form, value)
        assert result.status_code == 200, result.text
        assert result.json()["active"] is expected
        assert active_of(client, user) is expected


@pytest.mark.parametrize("form", ["path", "no-path", "put"])
@pytest.mark.parametrize("value", ["no", "", 0, 1, [False]])
def test_scim_active_rejects_other_values(client, clean, form, value):
    user = make_user(client, "person")
    result = set_active(client, user, form, value)
    assert result.status_code == 400, result.text
    assert result.json()["scimType"] == "invalidValue"
    assert active_of(client, user) is True


def test_scim_create_reads_active_as_a_boolean(client, clean):
    for name, value, expected in (("one", "False", False), ("two", "true", True)):
        result = client.post(
            "/scim/v2/Users",
            headers=SCIM,
            json={"userName": f"{name}@example.org", "active": value},
        )
        assert result.status_code == 201
        assert result.json()["active"] is expected
    result = client.post(
        "/scim/v2/Users", headers=SCIM, json={"userName": "x@example.org", "active": "maybe"}
    )
    assert result.status_code == 400


def test_scim_user_patch_tolerates_attributes_it_does_not_store(client, clean):
    user = make_user(client, "person")
    enterprise = "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"
    result = client.patch(
        f"/scim/v2/Users/{user}",
        headers=SCIM,
        json=patch_body(
            {"op": "Add", "path": "externalId", "value": "abc"},
            {"op": "replace", "path": "displayName", "value": "Person"},
            {"op": "remove", "path": "title"},
            {"op": "Replace", "path": f"{enterprise}:department", "value": "Platform"},
            {"op": "replace", "value": {"name.givenName": "P", enterprise: {"division": "d"}}},
            {
                "op": "replace",
                "path": "urn:ietf:params:scim:schemas:core:2.0:User:active",
                "value": "False",
            },
        ),
    )
    assert result.status_code == 200, result.text
    assert result.json()["active"] is False
    assert result.json()["userName"] == "person@example.org"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"Operations": {"op": "replace"}},
        {"Operations": ["replace"]},
        patch_body({"op": "move", "path": "active", "value": False}),
        patch_body({"path": "active", "value": False}),
        patch_body({"op": "replace", "value": False}),
        patch_body({"op": "remove"}),
        patch_body({"op": "remove", "path": "active"}),
    ],
)
def test_scim_user_patch_rejects_requests_it_cannot_apply(client, clean, body):
    user = make_user(client, "person")
    result = client.patch(f"/scim/v2/Users/{user}", headers=SCIM, json=body)
    assert result.status_code == 400, result.text
    assert result.json()["schemas"] == ["urn:ietf:params:scim:api:messages:2.0:Error"]
    assert active_of(client, user) is True


def user_of(client, user):
    return client.get(f"/scim/v2/Users/{user}", headers=SCIM).json()


@pytest.mark.parametrize("form", ["path", "no-path", "put"])
def test_scim_accepts_values_wrapped_in_a_one_entry_list(client, clean, form):
    user = make_user(client, "person")
    result = set_active(client, user, form, [{"value": "False"}])
    assert result.status_code == 200, result.text
    assert user_of(client, user)["active"] is False

    url = f"/scim/v2/Users/{user}"
    wrapped = [{"value": "renamed@example.org"}]
    if form == "path":
        body = patch_body({"op": "replace", "path": "userName", "value": wrapped})
    elif form == "no-path":
        body = patch_body({"op": "replace", "value": {"userName": wrapped}})
    else:
        body = {"userName": wrapped}
    send = client.put if form == "put" else client.patch
    result = send(url, headers=SCIM, json=body)
    assert result.status_code == 200, result.text
    assert user_of(client, user)["userName"] == "renamed@example.org"


NOT_TEXT = [7, True, ["a"], [], {"value": "a"}, [{"value": 7}], [{"value": "a"}, {"value": "b"}]]


@pytest.mark.parametrize("form", ["path", "no-path", "put"])
@pytest.mark.parametrize("value", NOT_TEXT)
def test_scim_user_name_must_be_text(client, clean, form, value):
    user = make_user(client, "person")
    url = f"/scim/v2/Users/{user}"
    if form == "path":
        body = patch_body({"op": "replace", "path": "userName", "value": value})
    elif form == "no-path":
        body = patch_body({"op": "replace", "value": {"userName": value}})
    else:
        body = {"userName": value}
    send = client.put if form == "put" else client.patch
    result = send(url, headers=SCIM, json=body)
    assert result.status_code == 400, result.text
    assert result.json()["scimType"] == "invalidValue"
    assert user_of(client, user)["userName"] == "person@example.org"


def test_scim_create_reads_user_name_as_text(client, clean):
    body = {"userName": [{"value": "new@example.org"}]}
    result = client.post("/scim/v2/Users", headers=SCIM, json=body)
    assert result.status_code == 201, result.text
    assert result.json()["userName"] == "new@example.org"
    assert result.json()["emails"][0]["value"] == "new@example.org"
    result = client.post("/scim/v2/Users", headers=SCIM, json={"userName": 7})
    assert result.status_code == 400, result.text
    assert result.json()["scimType"] == "invalidValue"


# --- SCIM groups ---------------------------------------------------------------


def make_group(client, name, members=()):
    result = client.post(
        "/scim/v2/Groups",
        headers=SCIM,
        json={"displayName": name, "members": [{"value": v} for v in members]},
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


def members_of(client, group):
    body = client.get(f"/scim/v2/Groups/{group}", headers=SCIM).json()
    return [member["value"] for member in body["members"]]


def refs(*values):
    return [{"value": v} for v in values]


@pytest.mark.parametrize(
    ("operations", "expected"),
    [
        ([{"op": "Replace", "path": "members", "value": refs("u2")}], ["u2"]),
        ([{"op": "replace", "path": "members", "value": []}], []),
        ([{"op": "Remove", "path": "members"}], []),
        ([{"op": "remove", "path": 'members[value eq "u0"]'}], ["u1"]),
        ([{"op": "Remove", "path": "members", "value": refs("u0")}], ["u1"]),
        ([{"op": "ADD", "path": "members", "value": refs("u1", "u2")}], ["u0", "u1", "u2"]),
        ([{"op": "add", "value": {"members": refs("u2")}}], ["u0", "u1", "u2"]),
        ([{"op": "replace", "value": {"id": "x", "members": refs("u2")}}], ["u2"]),
        (
            [
                {"op": "replace", "path": "members", "value": refs("u2")},
                {"op": "add", "path": "members", "value": refs("u3")},
                {"op": "remove", "path": 'members[value eq "u2"]'},
            ],
            ["u3"],
        ),
        (
            [
                {"op": "replace", "path": "externalId", "value": "abc"},
                {"op": "add", "path": "members", "value": refs("u2")},
            ],
            ["u0", "u1", "u2"],
        ),
    ],
)
def test_scim_group_patch_applies_membership_changes(client, clean, operations, expected):
    group = make_group(client, "Platform", ["u0", "u1"])
    result = client.patch(
        f"/scim/v2/Groups/{group}", headers=SCIM, json=patch_body(*operations)
    )
    assert result.status_code == 200, result.text
    assert [v["value"] for v in result.json()["members"]] == expected
    assert members_of(client, group) == expected


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "copy", "path": "members", "value": refs("u2")},
        {"op": "remove"},
        {"op": "replace", "value": "u2"},
        {"op": "replace", "path": "members"},
        {"op": "replace", "path": "members", "value": ["u2"]},
        {"op": "replace", "path": 'members[value eq "u0"]', "value": refs("u2")},
        {"op": "remove", "path": 'members[display eq "u0"]'},
        {"op": "remove", "path": "displayName"},
    ],
)
def test_scim_group_patch_rejects_requests_it_cannot_apply(client, clean, operation):
    group = make_group(client, "Platform", ["u0", "u1"])
    # A valid operation ahead of the refused one must not be applied either.
    body = patch_body({"op": "add", "path": "members", "value": refs("u9")}, operation)
    result = client.patch(f"/scim/v2/Groups/{group}", headers=SCIM, json=body)
    assert result.status_code == 400, result.text
    assert result.json()["schemas"] == ["urn:ietf:params:scim:api:messages:2.0:Error"]
    assert members_of(client, group) == ["u0", "u1"]
    missing = client.patch(f"/scim/v2/Groups/{group}", headers=SCIM, json={})
    assert missing.status_code == 400


def group_name(client, group):
    return client.get(f"/scim/v2/Groups/{group}", headers=SCIM).json()["displayName"]


def group_writes(client, group, value):
    url = f"/scim/v2/Groups/{group}"
    body = {"displayName": value, "members": []}
    yield client.patch(
        url,
        headers=SCIM,
        json=patch_body({"op": "replace", "path": "displayName", "value": value}),
    )
    yield client.patch(
        url,
        headers=SCIM,
        json=patch_body({"op": "replace", "value": {"displayName": value}}),
    )
    yield client.put(url, headers=SCIM, json=body)


def test_scim_group_name_accepts_a_one_entry_list(client, clean):
    group = make_group(client, [{"value": "Platform"}])
    assert group_name(client, group) == "Platform"
    for n in range(3):
        name = f"Name {n}"
        result = list(group_writes(client, group, [{"value": name}]))[n]
        assert result.status_code == 200, result.text
        assert group_name(client, group) == name


@pytest.mark.parametrize("value", NOT_TEXT)
def test_scim_group_name_must_be_text(client, clean, value):
    group = make_group(client, "Platform")
    created = client.post("/scim/v2/Groups", headers=SCIM, json={"displayName": value})
    for result in (created, *group_writes(client, group, value)):
        assert result.status_code == 400, result.text
        assert result.json()["scimType"] == "invalidValue"
    assert group_name(client, group) == "Platform"


def test_scim_group_reads_can_exclude_members(client, clean):
    group = make_group(client, "Platform", ["u0"])
    for params in (
        {"excludedAttributes": "members"},
        {"excludedAttributes": "externalId,Members"},
    ):
        single = client.get(f"/scim/v2/Groups/{group}", headers=SCIM, params=params).json()
        listed = client.get(
            "/scim/v2/Groups",
            headers=SCIM,
            params={**params, "filter": 'displayName eq "Platform"'},
        ).json()["Resources"]
        for body in (single, *listed):
            assert body["displayName"] == "Platform"
            assert "members" not in body
    assert members_of(client, group) == ["u0"]


def test_scim_duplicate_group_name_is_a_conflict(client, clean):
    make_group(client, "Platform", ["u0"])
    other = make_group(client, "Product", ["u1"])
    url = f"/scim/v2/Groups/{other}"
    taken = {"displayName": "Platform", "members": refs("u2")}
    for result in (
        client.post("/scim/v2/Groups", headers=SCIM, json=taken),
        client.put(url, headers=SCIM, json=taken),
        client.patch(
            url,
            headers=SCIM,
            json=patch_body(
                {"op": "replace", "path": "displayName", "value": "Platform"},
                {"op": "replace", "path": "members", "value": refs("u2")},
            ),
        ),
    ):
        assert result.status_code == 409, result.text
        assert result.json()["scimType"] == "uniqueness"
    assert members_of(client, other) == ["u1"]


# --- security history ----------------------------------------------------------


def events(client, **params):
    response = client.get(AUDIT, headers=SECURITY, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_history_counts_refusals_without_credentials_together(client, clean):
    path = "/api/export/users?from=2026-01-01&to=2026-01-02"
    assert client.get(path, headers=MEMBER).status_code == 200
    for n in range(110):
        assert client.post("/api/ingest/seats").status_code == 401
        assert client.delete(f"/scim/v2/Users/unknown-{n}").status_code == 401
    wrong = {"Authorization": "Bearer wrong"}
    assert client.get("/api/export/users", headers=wrong).status_code == 401
    large = client.post("/api/ingest/budget", content=b"x" * 70_000)
    assert large.status_code == 413

    listed = events(client)["events"]
    assert ("member@example.org", "export.users", 200) in [
        (e["actor"], e["action"], e["status"]) for e in listed
    ]
    assert {(e["action"], e["status"]) for e in listed} == {
        ("export.users", 200),
        ("export.users", 401),
        ("ingest.budget", 413),
        ("ingest.seats", 401),
        ("scim.users.delete", 401),
    }
    assert len(listed) <= 7  # one row per kind of refusal, two if the hour turns over
    counted = [e["actor"] for e in listed if e["action"] == "ingest.seats"]
    assert sum(int(a.removeprefix("ingest (unverified x").rstrip(")")) for a in counted) == 110


def test_history_keeps_signed_in_and_credentialed_requests_individually(client, clean):
    for _ in range(3):
        assert client.post("/api/seats/upload", headers=MEMBER).status_code == 403
        token = {"Authorization": "Bearer ingest-test-value"}
        assert client.post("/api/ingest/budget", headers=token, json={}).status_code == 422
        assert client.delete("/scim/v2/Users/unknown", headers=SCIM).status_code == 404
    listed = events(client)["events"]
    actors = [e["actor"] for e in listed]
    assert sorted(actors) == ["ingest"] * 3 + ["member@example.org"] * 3 + ["scim"] * 3


def test_history_count_is_exact_under_concurrency(client, clean):
    from app import audit

    moment = dt.datetime(2030, 1, 1, 10, 30, tzinfo=dt.UTC)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(
            lambda _: audit.record_unverified("ingest", "ingest.seats", 401, moment), range(40)
        ))
    audit.record_unverified("ingest", "ingest.seats", 401, moment + dt.timedelta(hours=1))
    assert [e["actor"] for e in events(client)["events"]] == [
        "ingest (unverified x1)",
        "ingest (unverified x40)",
    ]


def test_history_pages_and_filters_by_action(client, database, clean):
    start = dt.datetime.now(dt.UTC) - dt.timedelta(hours=1)
    with Session(database) as db, db.begin():
        db.add_all(
            m.SecurityEvent(
                occurred_at=start + dt.timedelta(seconds=n),
                actor=str(n),
                action="collector.pair" if n % 2 else "export.users",
                status=200,
            )
            for n in range(5)
        )
    first = events(client, limit=2)
    assert [e["actor"] for e in first["events"]] == ["4", "3"]
    assert first["has_more"] is True
    assert {"collector.pair", "export.users", "scim.users.patch"} <= set(first["actions"])
    last = events(client, limit=2, offset=4)
    assert [e["actor"] for e in last["events"]] == ["0"]
    assert last["has_more"] is False
    filtered = events(client, action="export.users")
    assert [e["actor"] for e in filtered["events"]] == ["4", "2", "0"]
    assert client.get(AUDIT, headers=SECURITY, params={"limit": 501}).status_code == 422
    assert client.get(AUDIT, headers=MEMBER, params={"offset": 1}).status_code == 403


# --- posture board windows -----------------------------------------------------


def desktop(email, age):
    return m.DailyCoworkUserStats(
        date=TODAY - dt.timedelta(days=age), user_email=email, requests=1
    )


def identity_records():
    left = dt.datetime.combine(TODAY - dt.timedelta(days=15), dt.time.min)
    return (
        desktop("outside@example.net", 1),
        desktop("leaver@example.org", 1),
        m.ScimUser(
            scim_id="leaver",
            email="leaver@example.org",
            user_name="leaver@example.org",
            active=False,
            updated_at=left,
            deactivated_at=left,
        ),
    )


def board(client, until=TODAY):
    response = client.get(
        "/api/security/board",
        headers=SECURITY,
        params={"from": str(until - dt.timedelta(days=30)), "to": str(until)},
    )
    assert response.status_code == 200, response.text
    return response.json()


def found(body):
    return {(f["rule"], f["entity_key"]) for f in body["findings"]}


IDENTITY_FINDINGS = {
    ("external_account", "outside@example.net"),
    ("active_after_deactivation", "leaver@example.org"),
}


def test_board_identity_checks_do_not_need_command_data(client, database, clean):
    with rows(database, *identity_records()):
        body = board(client)
        assert IDENTITY_FINDINGS <= found(body)
        assert body["window"]["week_end"] == str(TODAY - dt.timedelta(days=1))
        assert body["window"]["baseline_ok"] is False
        assert body["notes"]["command_window"] is None
        assert body["heatmap"] == {"families": [], "rows": []}


def test_board_uses_command_dates_only_for_command_checks(client, database, clean):
    old = TODAY - dt.timedelta(days=45)
    commands = [
        m.DailyUserCommandStats(date=old, user_email="dev@example.org", family=family, calls=3)
        for family in ("curl", "openssl")
    ]
    with rows(database, *identity_records(), *commands):
        body = board(client)
        assert IDENTITY_FINDINGS <= found(body)
        assert ("credential_plus_network", "dev@example.org") in found(body)
        assert body["window"]["week_end"] == str(TODAY - dt.timedelta(days=1))
        assert body["notes"]["command_window"] == {
            "week_start": str(old - dt.timedelta(days=6)),
            "week_end": str(old),
        }
        command = next(f for f in body["findings"] if f["rule"] == "credential_plus_network")
        assert command["id"].endswith(str(old))
        assert {"curl", "openssl"} <= set(body["heatmap"]["families"])


# --- ordering for viewers without cost access -----------------------------------


def cost_records():
    day = TODAY - dt.timedelta(days=1)
    # Cost order is bob, cy, ann; request order is the reverse, with a tie on names.
    people = (("bob", 90.0, 1), ("cy", 50.0, 5), ("ann", 10.0, 9), ("abe", 1.0, 5))
    records = []
    for name, cost, requests in people:
        records += [
            m.DailyCoworkUserStats(
                date=day, user_email=f"{name}@example.org", cost_usd=cost, requests=requests
            ),
            m.DailyCoworkModelStats(date=day, model=name, cost_usd=cost, requests=requests),
            m.DailyModelStats(date=day, model=name, cost_usd=cost, requests=requests),
            m.DailyCoworkMcpToolStats(
                date=day, server_name="docs", tool_name=name, cost_usd=cost, calls=requests
            ),
        ]
    return records


@pytest.mark.parametrize(
    ("headers", "expected"),
    [(MEMBER, ["ann", "abe", "cy", "bob"]), (ADMIN, ["bob", "cy", "ann", "abe"])],
)
def test_list_order_follows_what_the_viewer_can_see(client, database, headers, expected):
    day = TODAY - dt.timedelta(days=1)
    window = {"from": str(day), "to": str(day)}

    def get(path):
        response = client.get(path, headers=headers, params=window)
        assert response.status_code == 200, response.text
        return response.json()

    with rows(database, *cost_records()):
        assert [u["user_email"].split("@")[0] for u in get("/api/cowork/users")] == expected
        assert [r["model"] for r in get("/api/cowork/models")] == expected
        assert [t["tool_name"] for t in get("/api/cowork/mcp")["tools"]] == expected
        assert [r["model"] for r in get("/api/overview")["top_models"]] == expected


# --- downloads -----------------------------------------------------------------

LEADING = [
    "=1+1",
    "+1+1",
    "-1+1",
    "@cell",
    "\tcell",
    "\rcell",
    "\ncell",
    " =2+2",
    "\u00a0@nbsp",
    "\u3000 +3",
    "\uff1d1+1",
    "\uff0b1+1",
    "\uff0d1+1",
    " \uff20cell",
]
PLAIN = ["plain", "  padded", "a=1"]


def parse(text):
    return list(csv.reader(io.StringIO(text, newline="")))


def test_spreadsheet_columns_keep_text_as_text_and_numbers_as_numbers():
    columns = [Column("name", spreadsheet_safe=True), Column("value", spreadsheet_safe=True)]
    data = [{"name": name, "value": -2.5} for name in [*LEADING, *PLAIN]]
    parsed = parse("".join(csv_stream(data, columns)))[1:]
    assert [r[0] for r in parsed] == [*("'" + name for name in LEADING), *PLAIN]
    assert {r[1] for r in parsed} == {"-2.5"}


def skill(name):
    return m.DailySkillStats(
        date=TODAY - dt.timedelta(days=1),
        skill_name=name,
        user_email="dev@example.org",
        source="slash_command",
        invocations=2,
    )


def test_dashboard_downloads_differ_from_script_exports_only_in_text_cells(client, database):
    day = str(TODAY - dt.timedelta(days=1))
    session = m.SessionSummary(
        session_id="s1",
        user_email="dev@example.org",
        repo="=1+1",
        branch="@branch",
        model="m",
        started_at=dt.datetime.combine(TODAY - dt.timedelta(days=1), dt.time(12)),
        ended_at=dt.datetime.combine(TODAY - dt.timedelta(days=1), dt.time(13)),
    )
    with rows(database, skill("=1+1"), session):
        for path, column, exact in (
            ("/api/export/skills", "skill_name", "=1+1"),
            ("/api/export/sessions", "branch", "@branch"),
        ):
            params = {"from": day, "to": day}
            for extra, expected in (({}, exact), ({"measured_only": "true"}, "'" + exact)):
                response = client.get(path, headers=ADMIN, params={**params, **extra})
                assert response.status_code == 200, response.text
                header, row = parse(response.text)[:2]
                assert row[header.index(column)] == expected
            response = client.get(
                path, headers=ADMIN, params={**params, "measured_only": "true", "format": "json"}
            )
            assert response.json()[0][column] == exact


def test_every_dashboard_download_keeps_text_cells_as_text(client, database):
    date = TODAY - dt.timedelta(days=1)
    name = " =1+1"
    records = (
        m.DailyRepoStats(date=date, repo=name, user_email="dev@example.org", sessions=1),
        m.DailyImpactStats(date=date, user_email=name, loc_added=3),
        m.DailyMcpStats(date=date, server_name=name, connections=2),
        m.OrgMember(
            email="dev@example.org",
            name=name,
            status="Active",
            updated_at=dt.datetime.combine(date, dt.time.min),
        ),
    )
    with rows(database, *records):
        for path, column in (
            ("/api/export/repos", "repo"),
            ("/api/export/impact", "user_email"),
            ("/api/export/mcp", "server_name"),
            ("/api/export/seats", "name"),
        ):
            params = {"from": str(date), "to": str(date)}
            headers = []
            for extra, expected in (({}, name), ({"measured_only": "true"}, "'" + name)):
                response = client.get(path, headers=ADMIN, params={**params, **extra})
                assert response.status_code == 200, response.text
                header, row = parse(response.text)[:2]
                assert row[header.index(column)] == expected, path
                headers.append(header)
            assert headers[0] == headers[1]
            response = client.get(
                path, headers=ADMIN, params={**params, "measured_only": "true", "format": "json"}
            )
            assert response.json()[0][column] == name


def test_browser_download_keeps_text_cells_as_text(client, database):
    from app.main import DEFAULT_STATIC

    assert (DEFAULT_STATIC / "index.html").exists(), "Build the frontend before browser tests"

    def serve(route):
        url = urlsplit(route.request.url)
        if url.netloc != urlsplit(ORIGIN).netloc:
            return route.abort()
        response = client.get(route.request.url, headers=ADMIN)
        route.fulfill(
            status=response.status_code,
            content_type=response.headers.get("content-type", "application/octet-stream"),
            body=response.content,
        )

    records = [skill(name) for name in (*LEADING, *PLAIN)]
    with rows(database, *records), sync_playwright() as playwright:
        chromium = playwright.chromium.launch(
            executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        )
        try:
            page = chromium.new_page(accept_downloads=True)
            page.set_default_timeout(8000)
            page.route("**/*", serve)
            page.goto(ORIGIN + "/skills")
            with page.expect_download() as download:
                page.get_by_role("button", name="Export CSV").first.click()
            text = Path(download.value.path()).read_bytes().decode()
        finally:
            chromium.close()
    cells = [row[0] for row in parse(text)[1:]]
    assert sorted(cells) == sorted([*("'" + name for name in LEADING), *PLAIN])
