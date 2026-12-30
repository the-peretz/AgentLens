"""Long date ranges and busy live views: same answers, bounded work and memory."""

import asyncio
import contextlib
import csv
import datetime as dt
import io
import json
import os
import re
import threading
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import delete, event
from sqlalchemy.orm import Session

from app import models as m
from app.cache import TTLCache, cache

ORIGIN = "https://dashboard.example.org"
ADMIN = {"X-Forwarded-Email": "admin@example.org"}
MEMBER = {"X-Forwarded-Email": "member@example.org"}
T = dt.datetime.combine(dt.date.today() - dt.timedelta(days=60), dt.time(12))
WINDOW = dt.timedelta(days=30)
SECOND = dt.timedelta(seconds=1)
BRANCH = "feature/DEMO-1-export"


def session(sid, start, email="dana@example.org", repo="acme/app", branch=BRANCH, **extra):
    return m.SessionSummary(
        session_id=sid, started_at=start, user_email=email, repo=repo, branch=branch, **extra
    )


def pull(number, created, session_id, head=BRANCH, user="dana@example.org", repo="acme/app"):
    return m.ClaudePullRequest(
        pr_url=f"https://github.com/acme/app/pull/{number}", repo=repo, number=number,
        title=f"DEMO-{number} change", head_branch=head, base_branch="main",
        created_at=created, session_id=session_id, user_email=user,
    )


def wipe(database, *models):
    with database.begin() as conn:
        for model in models:
            conn.execute(delete(model))
    cache.clear()


@pytest.fixture
def dataset(database):
    """Case-differing addresses, blank repo and branch, overlaps and window edges."""
    models = (m.SessionSummary, m.ClaudePullRequest, m.SessionModelUsage)
    wipe(database, *models)
    with Session(database) as db, db.begin():
        db.add_all([
            session("creator", T - 40 * dt.timedelta(days=1), email="Dana@example.org",
                    repo="Acme/App", branch="other", user_name="Old name"),
            session("first-edge", T - WINDOW, email="dana@EXAMPLE.org", prompts=2,
                    input_tokens=10, output_tokens=1, ended_at=T - WINDOW + 60 * SECOND),
            session("overlap", T - WINDOW + 30 * SECOND, repo="ACME/app", prompts=3,
                    user_name="Dana", ended_at=T - WINDOW + 90 * SECOND),
            session("last-edge", T + WINDOW, tool_calls=4),
            session("too-early", T - WINDOW - SECOND),
            session("too-late", T + WINDOW + dt.timedelta(days=1) + SECOND),
            session("branch-case", T, branch="Feature/DEMO-1-export"),
            session("blank", T + SECOND, repo="", branch=""),
            session("colleague", T + 2 * SECOND, email="lee@example.org"),
            session("undated", None),
            session("trunk", T + 3 * SECOND, branch="Main"),
            pull(1, T, "creator", head=f"  {BRANCH}  ", user="DANA@example.org", repo="acme/App"),
            pull(2, T + dt.timedelta(days=1), "first-edge"),
            pull(3, T, "trunk", head="Main"),
            pull(4, T, "not-recorded", head=""),
            m.SessionModelUsage(date=T.date(), session_id="first-edge", model="model-a",
                                requests=2, cost_usd=1.5, input_tokens=10, output_tokens=1),
            m.SessionModelUsage(date=T.date(), session_id="overlap", model="model-b",
                                requests=1, cost_usd=0.25, input_tokens=4, output_tokens=2),
        ])
    yield database
    wipe(database, *models)


@pytest.fixture
def loaded_sessions():
    """Sessions materialised as full ORM objects."""
    seen = []

    def record(target, _context):
        seen.append(target.session_id)

    event.listen(m.SessionSummary, "load", record)
    yield seen
    event.remove(m.SessionSummary, "load", record)


@pytest.fixture
def client(database):
    from app.main import create_app

    cache.clear()
    with TestClient(create_app(), base_url=ORIGIN, client=("127.0.0.1", 4180)) as http:
        yield http
    cache.clear()


BEHIND = {
    1: ["creator", "first-edge", "overlap", "last-edge"],
    # The second request's window starts a day later.
    2: ["first-edge", "last-edge"],
    3: ["trunk"],
    4: [],
}


def test_sessions_behind_pull_requests(dataset):
    from app.services import pull_requests as prs_svc

    with Session(dataset) as db:
        prs = [db.get(m.ClaudePullRequest, f"https://github.com/acme/app/pull/{n}") for n in BEHIND]
        behind = prs_svc.behind_many(db, prs)
        assert {p.number: [s.session_id for s in behind[p.pr_url]] for p in prs} == BEHIND
        detail = prs_svc.pr_detail(db, "https://github.com/acme/app/pull/1")
    assert [(s["session_id"], s["shared_with"]) for s in detail["sessions"]] == [
        ("creator", 0), ("first-edge", 1), ("overlap", 0), ("last-edge", 1),
    ]


def test_pull_request_and_ticket_totals(dataset):
    from app.services import pull_requests as prs_svc
    from app.services import tickets as tickets_svc

    since, until = (T - WINDOW - dt.timedelta(days=1)).date(), (T + WINDOW).date()
    with Session(dataset) as db:
        listed = prs_svc.list_prs(db, since, until)
        tickets = tickets_svc.list_tickets(db, since, until)
        ticket = tickets_svc.ticket_detail(db, "DEMO-1")
    rows = {r["number"]: r for r in listed["pull_requests"]}
    assert {n: r["sessions"] for n, r in rows.items()} == {n: len(s) for n, s in BEHIND.items()}
    assert (rows[1]["cost_usd"], rows[1]["prompts"], rows[1]["tool_calls"]) == (1.75, 5, 4)
    # The creator's spelling of the repository wins.
    assert rows[1]["repo"] == "Acme/App"
    assert listed["summary"]["sessions"] == 5 and listed["summary"]["cost_usd"] == 1.75

    by_key = {r["key"]: r for r in tickets["tickets"]}
    assert {k: (r["pr_count"], r["session_count"]) for k, r in by_key.items()} == {
        # first-edge, overlap, last-edge and branch-case; creator predates the range.
        "DEMO-1": (2, 6),
        "DEMO-2": (1, 2),
        "DEMO-3": (1, 1),
        "DEMO-4": (1, 0),
    }
    assert by_key["DEMO-1"]["title"] == "change"
    assert by_key["DEMO-1"]["people"] == ["dana@example.org", "lee@example.org"]
    assert tickets["summary"]["sessions"] == 7
    assert tickets["summary"]["sessions_in_range"] == 8
    assert tickets["summary"]["sessions_without_ticket"] == 1

    assert [s["session_id"] for s in ticket["sessions"]] == [
        "creator", "too-early", "first-edge", "overlap", "branch-case", "colleague",
        "last-edge", "too-late", "undated",
    ]
    assert ticket["cost_usd"] == 1.75


def test_reports_do_not_load_whole_sessions(dataset, loaded_sessions):
    from app.services import pull_requests as prs_svc
    from app.services import tickets as tickets_svc

    since, until = (T - WINDOW).date(), (T + WINDOW).date()
    with Session(dataset) as db:
        prs_svc.list_prs(db, since, until)
        tickets_svc.list_tickets(db, since, until)
        tickets_svc.ticket_detail(db, "DEMO-1")
    assert loaded_sessions == []


def export_rows(client, what, **params):
    params = {"from": (T - WINDOW).date(), "to": (T + WINDOW).date(), **params}
    response = client.get(f"/api/export/{what}", headers=ADMIN, params=params)
    assert response.status_code == 200
    return list(csv.DictReader(io.StringIO(response.text)))


def test_session_export_is_streamed(dataset, client, loaded_sessions):
    from app.services import sessions as sessions_svc

    options = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "session_summaries.terminal_type" in statement:
            options.append(context.execution_options.get("stream_results", False))

    event.listen(dataset, "before_cursor_execute", record)
    try:
        rows = export_rows(client, "sessions")
    finally:
        event.remove(dataset, "before_cursor_execute", record)
    with Session(dataset) as db:
        since, until = (T - WINDOW).date(), (T + WINDOW).date()
        listed = sessions_svc.list_sessions(db, since, until, limit=None)
    assert [r["session_id"] for r in rows] == [s["session_id"] for s in listed["sessions"]]
    assert rows[0]["session_id"] == "last-edge"
    assert rows[-1]["started_at"] == (T - WINDOW - SECOND).isoformat()
    assert options[0] is True
    assert dataset.pool.checkedout() == 0


def test_failed_session_export_releases_its_connection(dataset, client, monkeypatch):
    from app.services import sessions as sessions_svc

    def broken(row):
        raise RuntimeError("row could not be written")

    monkeypatch.setattr(sessions_svc, "_to_json", broken)
    with pytest.raises(RuntimeError):
        export_rows(client, "sessions")
    assert dataset.pool.checkedout() == 0


@pytest.fixture
def grouped(database):
    models = (
        m.SessionSummary, m.DailyUserStats, m.ScimGroupMember, m.ScimGroup, m.ScimUser,
    )
    wipe(database, *models)
    day = dt.date.today() - dt.timedelta(days=1)
    with Session(database) as db, db.begin():
        db.add(m.ScimGroup(scim_id="g1", display_name="Platform", updated_at=T))
        db.add(m.ScimGroup(scim_id="g2", display_name="Empty", updated_at=T))
        db.add(m.ScimUser(scim_id="u1", email="dana@example.org", active=True, updated_at=T))
        db.add(m.ScimGroupMember(group_scim_id="g1", user_scim_id="u1"))
        for who in ("dana", "lee"):
            email = f"{who}@example.org"
            db.add(m.DailyUserStats(date=day, user_email=email, sessions=1, cost_usd=1))
            db.add(session(who, dt.datetime.combine(day, dt.time(9)), email=email,
                           user_name=who.title()))
    yield database
    wipe(database, *models)


@pytest.mark.parametrize("what", ["users", "sessions"])
def test_export_follows_the_selected_group(grouped, client, what):
    day = dt.date.today() - dt.timedelta(days=1)

    def people(**params):
        rows = export_rows(client, what, **{"from": day, "to": day}, **params)
        return sorted(r["user_email"] for r in rows)

    assert people() == ["dana@example.org", "lee@example.org"]
    assert people(group="Platform") == ["dana@example.org"]
    assert people(group="Empty") == []
    response = client.get(
        f"/api/export/{what}", headers=ADMIN, params={"from": day, "to": day, "group": "Nope"}
    )
    assert response.status_code == 404


@pytest.mark.parametrize("path, what", [("users", "users"), ("sessions", "sessions")])
def test_export_button_sends_the_group(grouped, client, path, what):
    day = dt.date.today() - dt.timedelta(days=1)

    def serve(route):
        url = urlsplit(route.request.url)
        response = client.get(url.path + ("?" + url.query if url.query else ""), headers=ADMIN)
        route.fulfill(
            status=response.status_code,
            content_type=response.headers.get("content-type", "application/octet-stream"),
            body=response.content,
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        )
        page = browser.new_page(timezone_id="UTC")
        page.set_default_timeout(8000)
        page.route("**/*", serve)
        page.goto(f"{ORIGIN}/{path}?from={day}&to={day}&group=Platform")
        if path == "sessions":
            page.get_by_role("tab", name="History").click()
        button = page.get_by_role("button", name=re.compile("Export CSV"))
        expect(button).to_be_visible()
        with page.expect_request(f"**/api/export/{what}?*") as sent:
            button.click()
        assert parse_qs(urlsplit(sent.value.url).query)["group"] == ["Platform"]
        browser.close()


def test_latest_name_is_one_row_per_person(database):
    from app.services import users as users_svc

    wipe(database, m.SessionSummary)
    with Session(database) as db, db.begin():
        db.add_all([
            session("a1", None, email="a@example.org", user_name="Undated"),
            session("a2", T - dt.timedelta(days=900), email="a@example.org", user_name="Old"),
            session("a3", T, email="a@example.org", user_name="New"),
            session("b1", None, email="b@example.org", user_name="Only undated"),
        ])
    counts = []

    def record(conn, cursor, statement, parameters, context, executemany):
        counts.append(cursor.rowcount)

    event.listen(database, "after_cursor_execute", record)
    try:
        with Session(database) as db:
            names = users_svc._latest_names(db, ["a@example.org", "b@example.org"])
    finally:
        event.remove(database, "after_cursor_execute", record)
    assert names == {"a@example.org": ("New", T), "b@example.org": ("Only undated", None)}
    assert counts == [2]
    wipe(database, m.SessionSummary)


def test_native_totals_are_computed_once_per_role_and_range(client, monkeypatch):
    from app.services import coverage as coverage_svc

    calls = []
    real = coverage_svc.native_activity

    def counting(*args, **kwargs):
        calls.append((args[1], args[2], kwargs["admin"], kwargs["security"]))
        return real(*args, **kwargs)

    monkeypatch.setattr("app.api.me.native_activity", counting)
    today = dt.date.today()

    def get(headers, start):
        response = client.get(
            "/api/telemetry/coverage", headers=headers, params={"from": start, "to": today}
        )
        assert response.status_code == 200
        return response.json()

    for _ in range(2):
        get(MEMBER, today)
        get(ADMIN, today)
        get(MEMBER, today - dt.timedelta(days=1))
    assert calls == [
        (today, today, False, False),
        (today, today, True, False),
        (today - dt.timedelta(days=1), today, False, False),
    ]


def test_ticket_detection_reads_each_candidate_branch_once(database, monkeypatch):
    from app.services import telemetry as telemetry_svc

    wipe(database, m.SessionSummary, m.ClaudePullRequest)
    with Session(database) as db, db.begin():
        for i in range(20):
            db.add(session(f"plain{i}", T, branch="fix/tidy-up"))
            db.add(session(f"denied{i}", T, branch="fix/CVE-2026"))
    seen = []
    real = telemetry_svc.extract_keys

    def counting(text, **kwargs):
        seen.append(text)
        return real(text, **kwargs)

    monkeypatch.setattr(telemetry_svc, "extract_keys", counting)
    with Session(database) as db:
        assert telemetry_svc._has_tickets(db) is False
        assert seen == ["fix/CVE-2026"]
        db.add(session("keyed", T, branch="feature/DEMO-9"))
        db.flush()
        assert telemetry_svc._has_tickets(db) is True
        db.rollback()
    wipe(database, m.SessionSummary)


def test_cache_drops_expired_and_least_recently_used_entries():
    now = [0.0]
    live = TTLCache(clock=lambda: now[0], max_entries=3)
    for i in range(3):
        live.get_or_set(("old", i), 10, lambda: "value")
    now[0] = 11
    live.get_or_set(("new", 0), 10, lambda: "value")
    assert list(live._data) == [("new", 0)]
    live.get_or_set(("new", 1), 10, lambda: "value")
    live.get_or_set(("new", 2), 10, lambda: "value")
    assert live.get_or_set(("new", 0), 10, lambda: "recomputed") == "value"
    live.get_or_set(("new", 3), 10, lambda: "value")
    assert list(live._data) == [("new", 2), ("new", 0), ("new", 3)]


def test_cache_stays_bounded_across_threads():
    live = TTLCache(max_entries=8)
    errors = []

    def work(worker):
        try:
            for i in range(2000):
                key = (i % 32,)
                assert live.get_or_set(key, 0.0001 if i % 3 else 60, lambda k=key: k) == key
                if i % 500 == worker:
                    live.clear()
        except Exception as exc:  # surfaced on the test thread below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors and len(live._data) <= 8


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    from app.coralogix import client as coralogix

    fake = Clock()
    monkeypatch.setattr(coralogix, "time", fake)
    monkeypatch.setattr(coralogix, "_sleep", fake.sleep)
    return fake


def provider(sent, clock=None):
    def answer(request):
        sent.append(clock.now if clock else None)
        return httpx.Response(200, text="")

    return httpx.MockTransport(answer)


def ask(client, times):
    for _ in range(times):
        client.query("source spans", T, T)


def test_live_queries_wait_only_when_the_minute_is_full(clock):
    from app.coralogix import client as coralogix

    sent = []
    live = coralogix.DataPrimeClient(
        "key", "https://siem.example.org", transport=provider(sent, clock),
        min_interval=0, per_minute=28,
    )
    ask(live, 28)
    assert clock.slept == []
    clock.now += 50
    ask(live, 28)
    assert clock.slept == [10]
    assert max(sum(1 for t in sent if start <= t < start + 60) for start in sent) == 28
    # A page does not hang for most of a minute: it degrades instead.
    with pytest.raises(coralogix.CoralogixError):
        ask(live, 1)


def test_scheduled_queries_keep_their_pause(clock):
    from app.coralogix import client as coralogix

    paced = coralogix.DataPrimeClient(
        "key", "https://siem.example.org", transport=provider([], clock)
    )
    ask(paced, 3)
    assert clock.slept == [2.0, 2.0]


def test_dashboard_client_has_no_fixed_pause(database, monkeypatch):
    from app.api.deps import get_client

    monkeypatch.setattr("app.api.deps._client", None)
    live = get_client()
    assert (live._min_interval, live._per_minute) == (0, 28)


class Siem:
    def __init__(self, answer):
        self.queries = []
        self.answer = answer
        self.lock = threading.Lock()

    def reserve(self, queries):
        return contextlib.nullcontext()

    def query(self, query, start, end, **kwargs):
        with self.lock:
            self.queries.append(query)
        return self.answer(query)


def test_popular_skill_needs_a_handful_of_queries():
    from app.services import skill_flow as flow_svc

    turns = [{"prompt_id": f"00000000-0000-4000-8000-{i:012d}"} for i in range(1000)]

    def answer(query):
        if "'skill.result'" in query:
            return turns
        ids = re.findall(r"== '([0-9a-f-]{36})'", query)
        return [{"prompt_id": i, "tool_name": "Read", "calls": "1", "model": "m"} for i in ids]

    siem = Siem(answer)
    today = dt.date.today()
    result = flow_svc.skill_flow(siem, TTLCache(), 60, "review", today, today)
    assert len(siem.queries) == 7
    assert result["turns"] == 1000 and result["truncated"] is True
    values = {node["id"]: node["value"] for node in result["nodes"]}
    assert values["tool:Read"] == 100 and values["model:m"] == 100

    small = Siem(lambda q: turns[:40] if "'skill.result'" in q else [])
    result = flow_svc.skill_flow(small, TTLCache(), 60, "review", today, today)
    assert len(small.queries) == 3 and result["truncated"] is False


def interactive(clock, answer):
    from app.coralogix import client as coralogix

    return coralogix.DataPrimeClient(
        "key", "https://siem.example.org", transport=httpx.MockTransport(answer),
        min_interval=0, per_minute=28,
    )


@pytest.mark.parametrize("retry_after, requests, waits", [("60", 1, []), ("8", 3, [8, 8])])
def test_live_query_waits_within_one_budget(clock, retry_after, requests, waits):
    from app.coralogix import client as coralogix

    sent = []

    def throttled(request):
        sent.append(request)
        return httpx.Response(429, headers={"Retry-After": retry_after})

    with pytest.raises(coralogix.CoralogixError, match="HTTP 429"):
        ask(interactive(clock, throttled), 1)
    assert (len(sent), clock.slept) == (requests, waits)


def test_slot_wait_and_retry_delay_share_the_budget(clock):
    from app.coralogix import client as coralogix

    def answer(request):
        if clock.now < 1060:
            return httpx.Response(200, text="")
        return httpx.Response(429, headers={"Retry-After": "8"})

    live = interactive(clock, answer)
    ask(live, 28)
    clock.now += 45
    with pytest.raises(coralogix.CoralogixError, match="HTTP 429"):
        ask(live, 1)
    assert clock.slept == [15]


def test_refused_skill_card_costs_no_quota(clock):
    from app.coralogix import client as coralogix
    from app.services import skill_flow as flow_svc

    turns = [f"00000000-0000-4000-8000-{i:012d}" for i in range(300)]
    sent = []

    def answer(request):
        query = json.loads(request.content)["query"]
        sent.append(query)
        ids = turns if "'skill.result'" in query else []
        rows = [{"userData": json.dumps({"prompt_id": i})} for i in ids]
        return httpx.Response(200, text=json.dumps({"result": {"results": rows}}))

    live, cards = interactive(clock, answer), TTLCache(clock=clock.monotonic)

    def card(name):
        today = dt.date.today()
        return flow_svc.skill_flow(live, cards, 600, name, today, today)

    for name in ("one", "two", "three", "four"):
        assert card(name)["turns"] == 300
        clock.now += 5
    assert len(sent) == 28
    with pytest.raises(coralogix.CoralogixError):
        card("five")
    assert len(sent) == 28
    clock.now = 1060
    assert card("five")["turns"] == 300
    assert len(sent) == 35


def test_reservation_holds_room_once_and_returns_what_is_unused(clock):
    from app.coralogix import client as coralogix

    live = interactive(clock, lambda request: httpx.Response(200, text=""))
    with live.reserve(7) as held:
        ask(live, 21)
        with pytest.raises(coralogix.CoralogixError):
            ask(live, 1)
        for _ in range(3):
            live.query("source spans", T, T, reservation=held)
    ask(live, 4)
    with pytest.raises(coralogix.CoralogixError):
        ask(live, 1)
    assert clock.slept == []


def test_threads_sharing_a_client_keep_the_pause(clock, monkeypatch):
    from app.coralogix import client as coralogix

    # Time stands still, so each thread's wait shows the turn it was given.
    monkeypatch.setattr(coralogix, "_sleep", clock.slept.append)
    paced = coralogix.DataPrimeClient(
        "key", "https://siem.example.org", transport=provider([], clock)
    )
    together = threading.Barrier(6)

    def work():
        together.wait()
        ask(paced, 1)

    threads = [threading.Thread(target=work) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(clock.slept) == [2, 4, 6, 8, 10]


def test_recent_sessions_merge_repeated_starts_in_two_queries():
    from app.services import sessions as sessions_svc

    now = dt.datetime(2026, 6, 1, 18)

    def start(sid, hour, **extra):
        return {"session_id": sid, "user_email": "dana@example.org",
                "started_at": f"2026-06-01T{hour:02d}:00:00Z", **extra}

    def answer(query):
        if "choose" in query:
            return [
                start("resumed", 11, branch="later", model="unknown"),
                start("resumed", 9, branch="earlier", repo="acme/app"),
                start("resumed", 13),
                start("single", 10, model="model-z"),
            ]

        def row(op, events, model=None, **extra):
            return {"session_id": "resumed", "op": op, "model": model,
                    "events": str(events), **extra}

        return [
            row("api.request", 3, "model-a", cost_usd="10", input_tokens="7", output_tokens="1"),
            row("api.request", 1, "model-b", cost_usd="2", input_tokens="3", output_tokens="2"),
            row("tool.result", 4),
            row("user.prompt", 2),
            row("api.error", 1),
            row("session.stop", 1, last_ts="2026-06-01T10:00:00Z"),
            row("session.stop", 1, last_ts="2026-06-01T14:00:00Z"),
        ]

    siem = Siem(answer)
    rows = sessions_svc.recent_sessions(siem, TTLCache(), 60, now)["sessions"]
    assert len(siem.queries) == 2
    assert [r["session_id"] for r in rows] == ["single", "resumed"]
    assert rows[1] == {
        "session_id": "resumed", "user_email": "dana@example.org", "user_name": "",
        "repo": "acme/app", "branch": "later", "model": "model-a", "terminal_type": "",
        "started_at": "2026-06-01T09:00:00", "ended_at": "2026-06-01T14:00:00",
        "cost_usd": 12.0, "input_tokens": 10, "output_tokens": 3, "prompts": 2,
        "tool_calls": 4, "api_errors": 1,
    }


def test_abandoned_download_releases_its_connection(dataset):
    from app.api.deps import DateRange
    from app.api.export import SESSION_COLUMNS, _stream
    from app.services import sessions as sessions_svc

    def rows():
        with Session(dataset) as db:
            yield from sessions_svc.iter_sessions(db, (T - WINDOW).date(), (T + WINDOW).date())

    response = _stream(rows(), SESSION_COLUMNS, "sessions", DateRange(T.date(), T.date()), "csv")
    messages = []

    async def send(message):
        messages.append(message)
        if len(messages) == 3:  # the client leaves after the first rows
            assert dataset.pool.checkedout() == 1
            raise OSError("gone")

    async def receive():
        return {"type": "http.disconnect"}

    with pytest.raises(Exception):
        asyncio.run(response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send))
    assert dataset.pool.checkedout() == 0
