import datetime as dt
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.integrations import reports
from app.models import DailyUserStats, NativeObservation, RollupRun

URL = "/api/admin/automation"
ORIGIN = "https://dashboard.example.org"
DEFAULTS = dict(
    source="cli",
    monthly_budget_usd=100,
    warning_percent=80,
    frequency="weekly",
    weekday_utc=0,
    hour_utc=9,
    report_email=False,
    report_slack=False,
    alert_email=False,
    alert_slack=False,
)


@pytest.fixture
def client(database, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("MONTHLY_CLI_BUDGET_USD", "100")
    monkeypatch.setenv("EXTENSION_ID", "a" * 32)
    for key in ("REPORT_SLACK_CHANNEL", "SMTP_HOST"):
        monkeypatch.delenv(key, raising=False)
    for name in ("_email", "_slack"):
        monkeypatch.setattr(reports, name, Mock())
    get_settings.cache_clear()
    yield TestClient(
        create_app(),
        base_url=ORIGIN,
        client=("127.0.0.1", 3000),
        headers={"X-Forwarded-Email": "admin@example.org", "Origin": ORIGIN},
    )
    get_settings.cache_clear()


def clean(database):
    with database.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE automation_preferences, automation_deliveries, "
                "daily_user_stats, daily_native_observations, rollup_runs"
            )
        )


def configure(monkeypatch):
    for key, value in dict(
        REPORT_SLACK_CHANNEL="C1234",
        SLACK_BOT_TOKEN="secret",
        REPORT_EMAIL_FROM="from@example.org",
        REPORT_EMAIL_TO="to@example.org",
        SMTP_USER="test",
        SMTP_PASSWORD="secret",
        SMTP_PORT="465",
        SMTP_HOST="smtp.example.org",
    ).items():
        monkeypatch.setenv(key, value)


def test_access(client, monkeypatch):
    user = {"X-Forwarded-Email": "user@example.org"}
    for path in (URL, URL + "/preview"):
        assert client.get(path, headers=user).status_code == 403
    assert client.put(URL, headers=user, json=DEFAULTS).status_code == 403
    for origin in ["https://example.org", "chrome-extension://" + "a" * 32]:
        assert client.put(URL, headers={"Origin": origin}, json=DEFAULTS).status_code == 403
    assert client.put(URL, headers={"Content-Type": "text/plain"}, content="{}").status_code == 415
    monkeypatch.setenv("AGENTLENS_DEMO", "true")
    monkeypatch.delenv("EXTENSION_ID")
    get_settings.cache_clear()
    from app.main import create_app

    demo = TestClient(create_app(), base_url="http://localhost")
    for path in (URL, URL + "/preview"):
        assert demo.get(path).status_code == 403
    assert demo.put(URL, json=DEFAULTS).status_code == 403


def test_preferences(client, database, monkeypatch):
    clean(database)
    assert client.get(URL).json()["preferences"] == DEFAULTS
    for k, v in dict(
        source="all",
        frequency="never",
        weekday_utc=7,
        hour_utc=24,
        monthly_budget_usd=-1,
        warning_percent=100,
        alert_email=True,
        report_slack=True,
        report_email="false",
        destination="bad",
    ).items():
        assert client.put(URL, json={**DEFAULTS, k: v}).status_code == 422
    for amount in [1.001, 1e12]:
        assert client.put(URL, json=dict(DEFAULTS, monthly_budget_usd=amount)).status_code == 422
    configure(monkeypatch)
    prefs = dict(DEFAULTS, warning_percent=70, monthly_budget_usd=25, alert_slack=True)
    assert client.put(URL, json=prefs).is_success
    result = client.get(URL)
    assert result.json()["preferences"] == prefs
    assert result.json()["configured"] == {"email": True, "slack": True}
    assert (
        "secret" not in result.text
        and "example.org" not in result.text
        and "C1234" not in result.text
    )
    budget = client.get("/api/overview/operations").json()["budget"]
    assert budget["limit_usd"] == 25 and budget["warning_percent"] == 70
    monkeypatch.setenv("REPORT_EMAIL_TO", "bad")
    assert client.put(URL, json=dict(prefs, report_email=True)).status_code == 422


def native(db, day, signal, measures, i):
    db.add(
        NativeObservation(
            date=day,
            occurred_at=dt.datetime.combine(day, dt.time.min, dt.UTC),
            signal=signal,
            fingerprint=str(i),
            measures=measures,
            name="api_request" if signal == "logs" else "cost.usage",
        )
    )


def test_preview(client, database, monkeypatch):
    clean(database)
    configure(monkeypatch)
    assert client.put(URL, json=dict(DEFAULTS, report_slack=True)).is_success
    today = dt.datetime.now(dt.UTC).date()
    yesterday = today - dt.timedelta(days=1)
    path = URL + "/preview?source=logs&frequency=daily"
    assert "unavailable" in client.get(path).json()["body"]
    with Session(database) as db, db.begin():
        native(db, yesterday, "logs", {"requests": 1}, 1)
        native(db, yesterday, "metrics", {"cost_usd": 77}, 2)
        native(db, today, "logs", {"cost_usd": 99}, 3)
    result = client.get(path).json()
    assert "unavailable" in result["body"] and result["budget"]["spent_usd"] is None
    with Session(database) as db, db.begin():
        native(db, yesterday, "logs", {"cost_usd": 0}, 4)
    result = client.get(path).json()
    assert "$0.00" in result["body"] and "partial" in result["body"]
    assert "$77.00" in client.get(URL + "/preview?source=metrics").json()["body"]
    assert client.get(URL).json()["preferences"]["source"] == "cli"
    assert not reports._slack.called and not reports._email.called


def test_ticks(client, database, monkeypatch):
    from app.services.automation import tick

    clean(database)
    configure(monkeypatch)
    prefs = dict(DEFAULTS, alert_slack=True, report_email=True, warning_percent=75)
    assert client.put(URL, json=prefs).is_success
    now = dt.datetime(2030, 1, 28, 8, tzinfo=dt.UTC)
    tick(now)
    assert not reports._email.called and not reports._slack.called
    with Session(database) as db, db.begin():
        for day, cost in [(27, 75), (31, 25)]:
            date = now.date().replace(day=day)
            db.add(DailyUserStats(date=date, user_email="private@example.org", cost_usd=cost))
            db.add(RollupRun(run_date=date, job="users", status="completed"))
    tick(now)
    assert not reports._email.called and reports._slack.call_count == 1
    assert "warning" in reports._slack.call_args.args[0]
    tick(now.replace(hour=9))
    tick(now.replace(hour=9, minute=15))
    assert reports._email.call_count == 1 and reports._slack.call_count == 1
    body = reports._email.call_args.args[0]
    assert "$75.00" in body and "private" not in body
    reports._slack.side_effect = RuntimeError("secret")
    tick(now.replace(day=31, hour=9))
    assert reports._slack.call_count == 1 and reports._email.call_count == 1
    rollover = now.replace(month=2, day=1, hour=0)
    tick(rollover)
    tick(rollover)
    assert reports._slack.call_count == 2
    response = client.get(URL)
    last = response.json()["deliveries"][0]
    assert last["kind"] == "reached" and last["period"] == "2030-01" and last["status"] == "failed"
    assert "secret" not in response.text
    assert client.put(URL, json=DEFAULTS).is_success
    tick(rollover.replace(day=4, hour=9))
    assert reports._email.call_count == 1


def test_cli_cost_unavailable(client, database):
    clean(database)
    day = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)
    with Session(database) as db, db.begin():
        db.add(DailyUserStats(date=day, user_email="private@example.org", sessions=7))
        db.add(RollupRun(run_date=day, job="users", status="completed"))
    report = client.get(URL + "/preview?frequency=daily").json()
    assert report["budget"]["spent_usd"] is None
    assert "Sessions: 7" in report["body"] and "$0.00" not in report["body"]


def test_daily_native(client, database, monkeypatch):
    from app.services.automation import tick

    clean(database)
    configure(monkeypatch)
    monkeypatch.setattr(get_settings(), "workspace_org", "Acme")
    monkeypatch.setattr(get_settings(), "workspace_team", "Research")
    monkeypatch.setattr(get_settings(), "workspace_members", "admin@example.org")
    prefs = dict(DEFAULTS, source="metrics", frequency="daily", report_slack=True, alert_email=True)
    assert client.put(URL, json=prefs).is_success
    now = dt.datetime(2030, 2, 8, 11, tzinfo=dt.timezone(dt.timedelta(hours=2)))
    with Session(database) as db, db.begin():
        native(db, now.date() - dt.timedelta(days=1), "metrics", {"cost_usd": 80}, 1)
        native(db, now.date() - dt.timedelta(days=1), "logs", {"cost_usd": 35}, 2)
    tick(now)
    tick(now)
    assert reports._email.call_count == reports._slack.call_count == 1
    assert "warning" in reports._email.call_args.args[0]
    body = reports._slack.call_args.args[0]
    assert "Acme" in body and "Research" in body and "$80.00" in body
    tick(now + dt.timedelta(days=1))
    assert reports._email.call_count == 1 and reports._slack.call_count == 2


def test_delayed_rollup_after_first_day_settings_change(client, database, monkeypatch):
    from app.services import automation

    clean(database)
    configure(monkeypatch)
    clock = Mock(wraps=dt, UTC=dt.UTC, timedelta=dt.timedelta)
    monkeypatch.setattr(automation, "dt", clock)
    rollover = dt.datetime(2030, 2, 1, tzinfo=dt.UTC)
    yesterday = rollover - dt.timedelta(days=1)
    clock.datetime.now.return_value = yesterday
    prefs = dict(DEFAULTS, alert_email=True)
    assert client.put(URL, json=prefs).is_success
    automation.tick(rollover)
    assert not reports._email.called

    clock.datetime.now.return_value = rollover
    assert client.put(URL, json=dict(prefs, report_email=True, hour_utc=12)).is_success
    assert client.put(
        URL, json=dict(prefs, report_email=True, hour_utc=12, alert_slack=True)
    ).is_success
    with Session(database) as db, db.begin():
        db.add(DailyUserStats(date=yesterday.date(), user_email="user@example.org", cost_usd=99))
        db.add(RollupRun(run_date=yesterday.date(), job="users", status="completed"))
    automation.tick(rollover.replace(hour=2))
    assert reports._email.call_count == 1
    assert "2030-01" in reports._email.call_args.args[0]
    assert not reports._slack.called
