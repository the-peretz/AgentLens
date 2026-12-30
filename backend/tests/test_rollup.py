"""Roll up synthetic telemetry into PostgreSQL."""

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from alembic import command
from app import models as m
from app.config import get_settings

# The query builders read the settings when imported.
with pytest.MonkeyPatch.context() as patch:
    patch.setenv("DATABASE_URL", "postgresql+psycopg://unused.invalid/unused")
    patch.setenv("PUBLIC_BASE_URL", "https://dashboard.example.org")
    patch.setenv("OIDC_ISSUER_URL", "https://login.example.org")
    patch.setenv("OIDC_EMAIL_DOMAIN", "example.org")
    patch.setenv("ADMIN_EMAILS", "admin@example.org")
    from app.coralogix import queries as q
    from app.coralogix import subagent_queries as sq
    from app.coralogix.client import CoralogixError, DataPrimeClient, ResultLimitError
    from app.rollup import __main__ as cli
    from app.rollup import aggregate as agg
    from app.rollup import runner
    from app.rollup.subagent_aggregate import fetch_request_rows
    get_settings.cache_clear()

BACKEND = Path(__file__).resolve().parents[1]
TODAY = dt.datetime.now(dt.UTC).date()


def ago(days):
    return TODAY - dt.timedelta(days=days)


class Telemetry:
    """Answers each query from `answer(query, day)`; nothing by default."""

    def __init__(self, answer=None):
        self.answer = answer or (lambda query, day: [])
        self.calls = []

    def query(self, query, start, end):
        self.calls.append((query, start.date()))
        return self.answer(query, start.date())


def rows_for(table):
    def answer(query, day):
        return table.get(query, [])

    return answer


PERSON = "dana@example.org"
USERS = {q.q_api_by_user(): [{"user_email": PERSON, "cost_usd": 4.0}]}


@pytest.fixture
def db(database):
    tables = ", ".join(m.Base.metadata.tables)
    with database.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables}"))
    with Session(database, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def run_cli(db, monkeypatch):
    """Run the command line against `telemetry`, with alerts and pacing recorded."""
    monkeypatch.setenv("CORALOGIX_API_KEY", "test-key")
    monkeypatch.setenv("ROLLUP_BACKFILL_DELAY_SECONDS", "7")
    get_settings.cache_clear()
    sleeps, alerts = [], []
    monkeypatch.setattr(runner, "_sleep", sleeps.append)
    monkeypatch.setattr(cli, "_alert_if_configured", alerts.append)

    def run(telemetry, *argv):
        monkeypatch.setattr(cli, "DataPrimeClient", lambda **_: telemetry)
        sleeps.clear()
        alerts.clear()
        db.commit()
        code = cli.main(list(argv))
        db.expire_all()
        return code

    run.sleeps, run.alerts = sleeps, alerts
    yield run
    get_settings.cache_clear()


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def status(db, day, job):
    return db.scalar(
        select(m.RollupRun.status).where(m.RollupRun.run_date == day, m.RollupRun.job == job)
    )


# Empty answers


def stored_row(model, day):
    values = {"date": day}
    for column in model.__table__.columns:
        if column.name in values or column.name == "id":
            continue
        kind = column.type.python_type
        values[column.name] = {
            str: "x", int: 1, float: 1.0, bool: False, dict: {},
            dt.date: day, dt.datetime: dt.datetime.combine(day, dt.time()),
        }[kind]
    return model(**values)


DATED = [
    mapper.class_ for mapper in m.Base.registry.mappers
    if "date" in mapper.local_table.columns
    and not mapper.local_table.name.startswith(("daily_native", "daily_otlp"))
]


def test_empty_answers_never_replace_stored_rows(db):
    day = ago(40)
    db.add_all(stored_row(model, day) for model in DATED)
    db.commit()

    runner.rollup_date(db, Telemetry(), day)

    assert {model.__name__: count(db, model) for model in DATED} == {
        model.__name__: 1 for model in DATED
    }
    failed = runner.failed_jobs_on_days(db, [day])[day]
    assert set(failed) == set(runner.JOBS) - {"sessions", "pull_requests"}
    errors = db.scalars(select(m.RollupRun.error).where(m.RollupRun.status == "failed"))
    assert all("--allow-empty" in error for error in errors)


def test_allow_empty_replaces_stored_rows(db, run_cli):
    day = ago(2)
    runner.rollup_date(db, Telemetry(rows_for(USERS)), day)
    args = ("--date", day.isoformat(), "--only", "users")

    assert run_cli(Telemetry(), *args) == 1
    assert count(db, m.DailyUserStats) == 1
    assert run_cli(Telemetry(), *args, "--allow-empty") == 0
    assert count(db, m.DailyUserStats) == 0


def test_empty_day_without_stored_rows_completes(db):
    day = ago(2)
    runner.rollup_date(db, Telemetry(), day)
    runner.rollup_date(db, Telemetry(), day)
    assert day in runner.completed_days(db)
    assert runner.failed_jobs_on_days(db, [day]) == {}


def test_partly_failed_day_is_completed_by_the_next_backfill(db):
    def broken(query, day):
        if query == q.q_models_daily():
            raise CoralogixError("unavailable")
        return USERS.get(query, [])

    runner.backfill(db, Telemetry(broken), 1, inter_day_delay_seconds=0)
    assert status(db, ago(1), "models") == "failed"

    runner.backfill(db, Telemetry(rows_for(USERS)), 1, inter_day_delay_seconds=0)
    assert ago(1) in runner.completed_days(db)
    assert count(db, m.DailyUserStats) == 1


def test_retry_failed_runs_only_the_recorded_jobs(db, run_cli):
    days = [ago(3), ago(2), ago(1)]
    for day in days:
        runner.rollup_date(db, Telemetry(rows_for(USERS)), day)
    runner._record_run(db, ago(3), "models", "failed", 0, "boom")
    runner._record_run(db, ago(1), "tools", "failed", 0, "boom")
    runner._record_run(db, ago(1), "retired_job", "failed", 0, "boom")
    telemetry = Telemetry()

    assert run_cli(telemetry, "--backfill", "3", "--retry-failed") == 0

    assert telemetry.calls == [(q.q_models_daily(), ago(3)), (q.q_tool_results(), ago(1))]
    assert run_cli.sleeps == [7]
    assert len(run_cli.alerts) == 1
    assert count(db, m.DailyUserStats) == 3


def test_retry_failed_reports_jobs_that_fail_again(db, run_cli):
    runner._record_run(db, ago(1), "models", "failed", 0, "boom")

    def broken(query, day):
        raise CoralogixError("unavailable")

    args = ("--backfill", "3", "--retry-failed")
    assert run_cli(Telemetry(broken), *args) == 1
    assert len(run_cli.alerts) == 1
    assert run_cli(Telemetry(), *args) == 0
    nothing = Telemetry()
    assert run_cli(nothing, *args) == 0
    assert nothing.calls == [] and run_cli.alerts == []


# Command line


@pytest.mark.parametrize("offset", [0, 1])
def test_unfinished_days_are_refused(run_cli, capsys, offset):
    telemetry = Telemetry()
    with pytest.raises(SystemExit) as refused:
        run_cli(telemetry, "--date", (TODAY + dt.timedelta(days=offset)).isoformat())
    assert refused.value.code == 2
    assert "not over yet" in capsys.readouterr().err
    assert telemetry.calls == []


def test_only_one_rollup_runs_at_a_time(database, run_cli, caplog):
    args = ("--date", ago(1).isoformat(), "--only", "users")
    lock = text("SELECT pg_try_advisory_lock(:key)")
    key = {"key": cli.ROLLUP_LOCK_KEY}
    telemetry = Telemetry(rows_for(USERS))

    with database.connect().execution_options(isolation_level="AUTOCOMMIT") as other:
        assert other.scalar(lock, key)
        assert run_cli(telemetry, *args) == 1
        assert telemetry.calls == []
        assert "Another rollup is running" in caplog.text
        other.execute(text("SELECT pg_advisory_unlock(:key)"), key)

    def second_run(query, day):
        # Still held after the rollup has committed earlier jobs.
        if query == q.q_models_daily():
            with database.connect().execution_options(isolation_level="AUTOCOMMIT") as other:
                assert not other.scalar(lock, key)
        return []

    assert run_cli(Telemetry(second_run), "--date", ago(1).isoformat()) == 0
    assert run_cli(telemetry, *args) == 0


# Telemetry answers


def test_spellings_of_one_address_are_added_up():
    spellings = ["Dana@Example.org", "dana@example.org"]

    def both(**values):
        return [{"user_email": email, **values} for email in spellings]

    [row] = agg.merge_user_daily(
        ago(1),
        api_rows=[{"user_email": spellings[0], "cost_usd": 40, "input_tokens": 5},
                  {"user_email": spellings[1], "cost_usd": 2, "input_tokens": 1}],
        session_rows=both(sessions=1),
        prompt_rows=both(prompts=2),
        tool_rows=both(tool_calls=3),
        subagent_rows=both(subagents=4),
        error_rows=both(api_errors=5),
        model_rows=both(model="claude-sonnet-4-5", requests=6),
    )
    assert row["cost_usd"] == 42 and row["input_tokens"] == 6
    assert [row[k] for k in ("sessions", "prompts", "tool_calls", "subagents", "api_errors")] == [
        2, 4, 6, 8, 10
    ]
    assert row["models_used"] == {"claude-sonnet-4-5": 12}


def awkward_row(day):
    long = "x\x00" + "y" * 700
    start = f"{day.isoformat()}T10:00:00Z"
    names = (
        "user_name model repo branch terminal_type skill_name plugin file_path transport "
        "tool_name mcp_tool_name mcp_server_name server_name hook_name hook_event plugin_name "
        "plugin_scope enabled_via marketplace_name org_id subagent_type prompt_id title "
        "head_branch base_branch github_login source"
    ).split()
    return {
        **dict.fromkeys(names, long),
        "user_email": "Z\x00" + "z" * 400 + "@example.org",
        "session_id": "s" * 200,
        "pr_url": "https://github.com/acme/a\x00pp/pull/1",
        "status": "connected", "metric": "claude_code.commit.count", "total": 1,
        "memory_type": "", "requests": 1, "events": 1, "calls": 1,
        "started_at": start, "created_at": start, "ts": start,
        "start_ts": start, "end_ts": start, "first_ts": start, "last_ts": start,
    }


def test_awkward_client_values_do_not_fail_a_job(db):
    day = ago(2)

    def answer(query, _):
        row = awkward_row(day)
        normal = {**row, "user_email": PERSON, "model": "claude-sonnet-4-5", "session_id": "ok"}
        # A second value that only differs past the column width, and a null beside a blank.
        twin = {**row, "model": row["model"] + "2", "repo": row["repo"] + "2",
                "file_path": row["file_path"] + "2", "memory_type": None}
        return [row, normal, twin]

    runner.rollup_date(db, Telemetry(answer), day)

    failed = db.execute(
        select(m.RollupRun.job, m.RollupRun.error).where(m.RollupRun.status == "failed")
    ).all()
    assert failed == []
    assert count(db, m.SessionSummary) == 2


def client_for(body="", headers=None, **options):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, text=body, headers=headers or {})
    )
    return DataPrimeClient("key", "https://api.example.org", transport=transport, **options)


def result_line(row):
    return json.dumps({"result": {"results": [{"userData": json.dumps(row)}]}})


@pytest.mark.parametrize("name", ["NumberOfResultsLimit", "BytesScannedLimit"])
@pytest.mark.parametrize("form", ["header", "line"])
def test_limit_warnings(name, form):
    body = result_line({"user_email": PERSON})
    headers = {}
    if form == "header":
        headers["Warning"] = f'299 - "{name}Warning"'
    else:
        key = name[0].lower() + name[1:] + "Warning"
        body += "\n" + json.dumps({"warning": {key: {}}})
    window = (dt.datetime(2030, 1, 1), dt.datetime(2030, 1, 2))

    with pytest.raises(CoralogixError, match=name):
        client_for(body, headers, fail_on_limit_warnings=True).query("q", *window)
    # Live views show what arrived.
    assert client_for(body, headers).query("q", *window) == [{"user_email": PERSON}]


def test_other_warnings_are_accepted():
    body = json.dumps({"warning": {"compileWarning": {"warningMessage": "limit"}}})
    strict = client_for(body, fail_on_limit_warnings=True)
    assert strict.query("q", dt.datetime(2030, 1, 1), dt.datetime(2030, 1, 2)) == []


@pytest.mark.parametrize(
    "job, query",
    [("skill_tokens", q.q_api_by_turn()), ("sessions", q.q_session_tools()),
     ("session_breakdown", q.q_session_model_usage()), ("org_switches", q.q_org_usage()),
     ("subagents", sq.q_subagent_starts())],
    ids=["skill_tokens", "sessions", "session_breakdown", "org_switches", "subagents"],
)
def test_answer_at_the_row_cap_is_refused(db, job, query):
    day = ago(2)
    full = [{}] * runner.DEFAULT_ROW_LIMIT
    runner.rollup_date(db, Telemetry(rows_for({query: full})), day, only=[job])
    assert status(db, day, job) == "failed"


def test_subagent_requests_split_on_a_result_limit():
    def run(query):
        if "'aaaaaaaa'" in query and "'bbbbbbbb'" in query:
            raise ResultLimitError("cut")
        return [{"query": query}]

    assert len(fetch_request_rows(run, ["aaaaaaaa", "bbbbbbbb"])) == 2


# Sessions that span days


def resumed_session(query, day):
    """One session with the same activity on each day it is asked about."""
    sid = {"session_id": "resumed"}
    return {
        q.q_session_meta(): [{**sid, "user_email": PERSON,
                              "started_at": f"{day.isoformat()}T09:00:00Z"}],
        q.q_session_model_usage(): [{**sid, "model": "claude-sonnet-4-5", "cost_usd": 10}],
        q.q_session_prompts(): [{**sid, "prompts": 20}],
        q.q_session_tools(): [{**sid, "tool_calls": 100}],
        q.q_session_errors(): [{**sid, "api_errors": 2}],
    }.get(query, [])


def counters(db, sid="resumed"):
    s = db.get(m.SessionSummary, sid, populate_existing=True)
    return s.cost_usd, s.prompts, s.tool_calls, s.api_errors


def test_counters_add_up_over_every_day_of_a_session(db):
    jobs = ["sessions", "session_breakdown"]
    for age in (9, 6, 3):
        runner.rollup_date(db, Telemetry(resumed_session), ago(age), only=jobs)
    assert counters(db) == (30, 60, 300, 6)

    # Re-running a day counts it once.
    runner.rollup_date(db, Telemetry(resumed_session), ago(6), only=jobs)
    assert counters(db) == (30, 60, 300, 6)


def test_stored_counters_are_not_lowered(db):
    db.add(m.SessionSummary(session_id="resumed", user_email=PERSON,
                            prompts=50, tool_calls=50, api_errors=9))
    db.commit()
    runner.rollup_date(db, Telemetry(resumed_session), ago(3), only=["session_breakdown"])
    assert counters(db) == (10, 50, 100, 9)


def test_session_counts_migration(database, db):
    config = Config(str(BACKEND / "alembic.ini"))
    index = "ix_session_summaries_user_email_started_at"
    db.add(m.SessionSummary(session_id="old", user_email=PERSON, prompts=5))
    switch = {"date": ago(2), "user_email": PERSON, "ts": dt.datetime(2030, 1, 1),
              "from_org": "a", "to_org": "b", "limit_driven": False}
    db.add_all([m.OrgSwitch(**switch), m.OrgSwitch(**switch),
                m.OrgSwitch(**{**switch, "to_org": "c"})])
    db.commit()
    db.close()
    try:
        command.downgrade(config, "040_automation")
        schema = inspect(database)
        assert "daily_session_counts" not in schema.get_table_names()
        assert index not in {i["name"] for i in schema.get_indexes("session_summaries")}
    finally:
        command.upgrade(config, "head")

    assert count(db, m.OrgSwitch) == 2
    assert db.get(m.SessionSummary, "old").prompts == 5
    with database.connect() as connection:
        definition = connection.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = :name"), {"name": index}
        )
    assert "(user_email, started_at DESC NULLS LAST)" in definition
