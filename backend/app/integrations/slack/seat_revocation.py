"""Daily security channel post: people identity provider deactivated who still hold a Claude seat.

Run as `python -m app.integrations.slack.seat_revocation [--dry-run]`. Nothing
is written to the database after the Slack post; the list repeats daily until
the next seat sync shows the seats gone.
"""

import argparse
import datetime as dt
import logging
import os
import sys

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_engine
from app.integrations.slack.client import SlackClient, WebApiSlackClient
from app.seats.teams import TeamMembership
from app.services.seat_revocation import (
    NOT_SYNCING_AFTER,
    RevocationReport,
    TeamSync,
    build_revocation_report,
)

log = logging.getLogger(__name__)

PLACEHOLDER_TOKEN = "REPLACE_ME"

MAX_SECTION_TEXT = 3000
MAX_BLOCKS = 50


def _escape(text: str) -> str:
    """Make a user-supplied value safe inside mrkdwn.

    `&` goes first so the entities added for `<` and `>` are not re-escaped.
    Newlines would break the one-line-per-person layout.
    """
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", " ")
    )


def _pack(lines: list[str], max_sections: int) -> tuple[list[str], int]:
    """Greedily pack whole lines into section texts of at most MAX_SECTION_TEXT.

    Returns the section texts and how many trailing lines did not fit within
    `max_sections`. A single line is never split across sections.
    """
    texts: list[str] = []
    current: list[str] = []
    for index, line in enumerate(lines):
        if not current or len("\n".join([*current, line])) <= MAX_SECTION_TEXT:
            current.append(line)
            continue
        if len(texts) + 1 >= max_sections:
            texts.append("\n".join(current))
            return texts, len(lines) - index
        texts.append("\n".join(current))
        current = [line]
    if current:
        texts.append("\n".join(current))
    return texts, 0


def _engine() -> Engine:
    return get_engine()


def _client(token: str) -> SlackClient:
    return WebApiSlackClient(token, retry=False)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def _label(team: TeamMembership) -> str:
    return "pending invite" if team.status == "pending" else team.seat_tier


def _team_list(teams: list[TeamMembership], stale: dict[str, TeamSync]) -> str:
    seen: set[tuple[str, str]] = set()
    parts: list[str] = []
    for team in teams:
        label = _label(team)
        if (team.org_name, label) in seen:
            continue
        seen.add((team.org_name, label))
        part = f"{_escape(team.org_name)} ({_escape(label)})"
        if team.org_name in stale:
            synced = stale[team.org_name].uploaded_at.strftime("%Y-%m-%d")
            part += f" (not synced since {synced})"
        parts.append(part)
    return ", ".join(parts)


def _days_phrase(deactivated_at: dt.datetime | None, now: dt.datetime) -> str:
    if deactivated_at is None:
        return "deactivated before tracking began"
    days = (now - deactivated_at).days
    return "deactivated 1 day ago" if days == 1 else f"deactivated {days} days ago"


def _stale_line(team: TeamSync, now: dt.datetime) -> str:
    line = (
        f":hourglass: Seat data may be out of date — {_escape(team.org_name)} last synced "
        f"{team.uploaded_at.strftime('%Y-%m-%d %H:%M')} UTC"
    )
    if team.uploaded_at < now - NOT_SYNCING_AFTER:
        line += " — not syncing, check the extension mapping"
    return line


def build_message(
    report: RevocationReport, *, now: dt.datetime
) -> tuple[list[dict], str] | None:
    """(blocks, fallback_text), or None when there is nothing to post."""
    if not report.outstanding:
        return None

    n = len(report.outstanding)
    header = (
        f":warning: Claude licenses to remove — {n} {'person' if n == 1 else 'people'} "
        f"deactivated in identity provider still {'holds' if n == 1 else 'hold'} a seat"
    )
    blocks: list[dict] = [{"type": "header", "text": {"type": "plain_text", "text": header}}]

    if report.stale:
        stale_texts, _ = _pack(
            [_stale_line(team, now) for team in report.stale], max_sections=MAX_BLOCKS - 4
        )
        blocks.extend(
            {"type": "section", "text": {"type": "mrkdwn", "text": text}} for text in stale_texts
        )

    stale_by_org = {team.org_name: team for team in report.stale}
    person_lines = [
        f"• {_escape(person.email)} · {_team_list(person.teams, stale_by_org)} · "
        f"{_days_phrase(person.deactivated_at, now)}"
        for person in report.outstanding
    ]
    person_texts, unpacked = _pack(person_lines, max_sections=MAX_BLOCKS - len(blocks) - 2)
    blocks.extend(
        {"type": "section", "text": {"type": "mrkdwn", "text": text}} for text in person_texts
    )
    if unpacked:
        overflow = (
            f"…and {unpacked} more not shown (Slack message size limit)."
        )
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": overflow}]})

    footer = (
        "Remove them in the claude.ai admin console. This list repeats daily until the "
        "next seat sync shows them gone."
    )
    if report.roster:
        oldest = min(team.uploaded_at for team in report.roster)
        footer += f" Seat data as of {oldest.strftime('%Y-%m-%d %H:%M')} UTC."
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": footer}]})

    return blocks, header


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Daily seat-revocation Slack message")
    parser.add_argument("--dry-run", action="store_true", help="Print the message, send nothing")
    args = parser.parse_args(argv)

    session: Session = sessionmaker(bind=_engine(), expire_on_commit=False)()
    try:
        now = _now()
        report = build_revocation_report(session, now=now)
        message = build_message(report, now=now)

        if args.dry_run:
            if message is None:
                print("nothing to send")
            else:
                blocks, fallback = message
                print(blocks)
                print(fallback)
            return 0

        token = os.environ.get("SLACK_BOT_TOKEN", "").strip()
        if token in ("", PLACEHOLDER_TOKEN):
            log.error("SLACK_BOT_TOKEN is unset or a placeholder; cannot post the message")
            return 1
        channel = os.environ.get("SEAT_REVOCATION_CHANNEL", "").strip()
        if not channel:
            log.error("SEAT_REVOCATION_CHANNEL is unset or empty; cannot post the message")
            return 1

        if message is None:
            log.info("no outstanding seats")
            return 0

        blocks, fallback = message
        try:
            _client(token).post_message(channel, blocks, fallback)
        except RuntimeError:
            log.exception("failed to send seat-revocation message")
            return 1
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
