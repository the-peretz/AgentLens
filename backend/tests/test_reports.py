import datetime as dt
import ssl
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DailyUserStats, RollupRun


def test_complete_utc_days_and_monthly_budget(database):
    from app.integrations import reports

    now = dt.datetime(2026, 3, 3, 22, tzinfo=dt.UTC)
    with Session(database) as db:
        for ago, name in [(4, "early"), (3, "alice"), (2, "alice"), (1, "bob"), (0, "today")]:
            day = now.date() - dt.timedelta(days=ago)
            db.add(
                DailyUserStats(
                    date=day,
                    user_email=f"{name}@example.org",
                    sessions=2,
                    input_tokens=3,
                    output_tokens=2,
                    cache_read_tokens=4,
                    cache_creation_tokens=1,
                    cost_usd=4,
                    models_used={"secret": 1},
                )
            )
            db.add(
                RollupRun(
                    run_date=day,
                    job="users",
                    error="secret",
                    status="failed" if ago == 2 else "completed",
                )
            )
            db.add(RollupRun(run_date=day, job="models", status="completed"))
        body = reports.build_report(db, now, 3, Decimal(10))
        for expected in (
            "2026-02-28",
            "2026-03-02",
            "UTC",
            "Active users: 2",
            "Sessions: 6",
            "Tokens: 30",
            "Spend: $12.00",
            "Coverage: 2/3",
            "Monthly coverage: 1/2",
            "partial spend",
            "warning",
            "$8.00",
        ):
            assert expected in body
        for private in ("alice", "bob", "@", "secret"):
            assert private not in body


@pytest.fixture
def clients(database, monkeypatch):
    from app.integrations import reports

    for key, value in dict(
        SLACK_BOT_TOKEN="secret-token",
        REPORT_SLACK_CHANNEL="C012ABCD",
        REPORT_EMAIL_FROM="sender@example.org",
        REPORT_EMAIL_TO="team@example.org",
        SMTP_HOST="smtp.example.org",
        SMTP_USER="sender",
        SMTP_PASSWORD="secret",
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("SMTP_PORT", raising=False)
    slack = MagicMock()
    smtp = MagicMock()
    monkeypatch.setattr(reports, "WebApiSlackClient", slack)
    monkeypatch.setattr(reports.smtplib, "SMTP_SSL", smtp)
    return reports.main, slack, smtp


def test_preview(clients, capsys):
    main, slack, smtp = clients
    for args in ([], ["--channel", "email", "--days", "31"]):
        assert main(args) == 0
        body = capsys.readouterr().out
        assert "off" in body and "$0.00 limit" not in body
        assert "Active users: 0" in body and "secret" not in body and "@" not in body
    slack.assert_not_called()
    smtp.assert_not_called()


def test_slack_only(clients):
    main, slack, smtp = clients
    assert main(["--send", "--channel", "slack"]) == 0
    slack.assert_called_once_with("secret-token", retry=False)
    post = slack.return_value.post_message
    post.assert_called_once()
    channel, blocks, text = post.call_args.args
    assert channel == "C012ABCD" and "Coverage: 0/7" in text
    assert "secret" not in str((blocks, text)) and "@" not in str((blocks, text))
    smtp.assert_not_called()


def test_email_only(clients):
    main, slack, smtp = clients
    assert main(["--send", "--channel", "email"]) == 0
    slack.assert_not_called()
    smtp.assert_called_once()
    args, kwargs = smtp.call_args
    assert args == ("smtp.example.org", 465) and kwargs["timeout"] == 20
    context = kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    client = smtp.return_value.__enter__.return_value
    client.login.assert_called_once_with("sender", "secret")
    client.send_message.assert_called_once()
    message = client.send_message.call_args.args[0]
    assert message["To"] == "team@example.org" and message["From"] == "sender@example.org"
    assert "Coverage: 0/7" in message.get_content() and "secret" not in str(message)


@pytest.mark.parametrize(
    "args",
    [
        ["--send"],
        ["--send", "--channel", "slack", "--channel", "email"],
        ["--days", "0"],
        ["--days", "32"],
        ["--channel", "other"],
        ["--se", "--channel", "slack"],
    ],
)
def test_invalid_args(clients, args):
    main, slack, smtp = clients
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
    slack.assert_not_called()
    smtp.assert_not_called()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("REPORT_EMAIL_TO", "one@example.org,two@example.org"),
        ("REPORT_EMAIL_FROM", "one@example.org\r\nBcc: two@example.org"),
        ("REPORT_EMAIL_TO", "bad"),
        ("SMTP_PORT", "65536"),
        ("SMTP_PASSWORD", ""),
        ("REPORT_SLACK_CHANNEL", ""),
        ("SLACK_BOT_TOKEN", ""),
    ],
)
def test_invalid_config(clients, key, value, monkeypatch):
    main, slack, smtp = clients
    monkeypatch.setenv(key, value)
    assert main(["--send", "--channel", "slack" if "SLACK" in key else "email"]) == 1
    slack.assert_not_called()
    smtp.assert_not_called()


def test_demo(clients, monkeypatch):
    main, slack, smtp = clients
    monkeypatch.setattr(get_settings(), "agentlens_demo", True)
    assert main(["--send", "--channel", "slack"]) == 1
    slack.assert_not_called()
    smtp.assert_not_called()


@pytest.mark.parametrize("channel", ["slack", "email"])
def test_failure_is_private(clients, capsys, caplog, channel):
    main, slack, smtp = clients
    error = RuntimeError("secret team@example.org")
    slack.return_value.post_message.side_effect = error
    smtp.return_value.__enter__.return_value.login.side_effect = error
    assert main(["--send", "--channel", channel]) == 1
    output = str(capsys.readouterr()) + caplog.text
    assert "secret" not in output and "@" not in output
