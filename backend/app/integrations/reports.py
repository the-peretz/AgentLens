"""Preview aggregate CLI activity or explicitly send it to one configured destination."""

import argparse
import datetime as dt
import os
import re
import smtplib
import ssl
import sys
from decimal import Decimal
from email.headerregistry import Address
from email.message import EmailMessage

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.integrations.slack.client import WebApiSlackClient
from app.models import DailyUserStats, RollupRun
from app.services.costs import daily_costs
from app.services.operations import operations_summary


def build_report(db: Session, now: dt.datetime, days: int, limit: Decimal) -> str:
    now = now.astimezone(dt.UTC)
    until = now.date()
    since = until - dt.timedelta(days=days)
    stats = DailyUserStats
    users, sessions, tokens = db.execute(
        select(
            func.count(stats.user_email.distinct()),
            func.sum(stats.sessions),
            func.sum(stats.input_tokens)
            + func.sum(stats.output_tokens)
            + func.sum(stats.cache_read_tokens)
            + func.sum(stats.cache_creation_tokens),
        ).where(stats.date >= since, stats.date < until)
    ).one()
    daily = daily_costs(since, until - dt.timedelta(days=1))
    spend = db.scalar(select(func.round(func.sum(daily.c.cost), 2)))
    completed = db.scalar(
        select(func.count())
        .select_from(RollupRun)
        .where(
            RollupRun.job == "users",
            RollupRun.status == "completed",
            RollupRun.run_date >= since,
            RollupRun.run_date < until,
        )
    )
    summary = operations_summary(db, now, limit)
    budget = summary["budget"]
    covered = summary["completed_days"]
    expected = summary["expected_days"]
    label = "partial spend" if covered < expected else "spend"
    cap = f", ${limit:.2f} limit" if limit else ""
    return (
        f"AgentLens CLI activity · {since} through {until - dt.timedelta(days=1)} UTC\n"
        f"Active users: {users}\nSessions: {sessions or 0}\n"
        f"Tokens: {tokens or 0} (including cache reads and writes)\n"
        f"Spend: ${spend or 0:.2f}\nCoverage: {completed}/{days} days rolled up\n"
        f"Monthly CLI budget ({until:%Y-%m}): {budget['state']} · "
        f"{label} ${budget['spent_usd']:.2f}{cap}\n"
        f"Monthly coverage: {covered}/{expected} days rolled up"
    )


def _required(name: str) -> str:
    value = os.environ[name]
    if not value.strip() or not value.isprintable():
        raise ValueError(name)
    return value


def _address(name: str) -> Address:
    value = _required(name)
    address = Address(addr_spec=value)
    if (
        not address.username
        or address.addr_spec != value
        or not value.isascii()
        or not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", address.domain)
    ):
        raise ValueError(name)
    return address


def _email_message() -> EmailMessage:
    message = EmailMessage()
    message["From"] = _address("REPORT_EMAIL_FROM")
    message["To"] = _address("REPORT_EMAIL_TO")
    return message


def _smtp_port() -> int:
    _required("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "465"))
    if not 1 <= port <= 65535:
        raise ValueError("SMTP_PORT")
    _required("SMTP_USER")
    _required("SMTP_PASSWORD")
    return port


def _email(body: str, *, subject: str = "AgentLens CLI activity report") -> None:
    message = _email_message()
    message["Subject"] = subject
    message.set_content(body)
    port = _smtp_port()
    host = _required("SMTP_HOST")
    user = _required("SMTP_USER")
    password = _required("SMTP_PASSWORD")
    with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context()) as smtp:
        smtp.login(user, password)
        smtp.send_message(message)


def _slack_channel() -> str:
    channel = _required("REPORT_SLACK_CHANNEL")
    if not re.fullmatch(r"[CG][A-Z0-9]+", channel):
        raise ValueError("REPORT_SLACK_CHANNEL")
    _required("SLACK_BOT_TOKEN")
    return channel


def configured_channels() -> dict[str, bool]:
    configured = {}
    for name, validate in (
        ("email", lambda: (_email_message(), _smtp_port())),
        ("slack", _slack_channel),
    ):
        try:
            validate()
        except Exception:
            configured[name] = False
        else:
            configured[name] = True
    return configured


def _slack(body: str) -> None:
    channel = _slack_channel()
    client = WebApiSlackClient(_required("SLACK_BOT_TOKEN"), retry=False)
    blocks = [{"type": "section", "text": {"type": "plain_text", "text": body}}]
    client.post_message(channel, blocks, body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--days", type=int, default=7, help="Complete UTC days (1–31)")
    parser.add_argument("--send", action="store_true", help="Send instead of printing a preview")
    parser.add_argument("--channel", action="append", choices=("slack", "email"))
    args = parser.parse_args(argv)
    if not 1 <= args.days <= 31:
        parser.error("--days must be between 1 and 31")
    if args.channel and len(args.channel) > 1:
        parser.error("choose only one --channel")
    if args.send and not args.channel:
        parser.error("--send requires --channel")
    try:
        settings = get_settings()
        if args.send and settings.agentlens_demo:
            print("Report delivery is disabled in demo mode.", file=sys.stderr)
            return 1
        with Session(get_engine()) as db:
            body = build_report(
                db, dt.datetime.now(dt.UTC), args.days, settings.monthly_cli_budget_usd
            )
        if not args.send:
            print(body)
        elif args.channel[0] == "slack":
            _slack(body)
        else:
            _email(body)
    except Exception:
        # Database and transport exceptions may contain credentials or addresses.
        print("Report failed. Check database and delivery settings.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
