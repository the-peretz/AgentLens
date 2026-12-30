import argparse
import datetime as dt
import logging
import os
import sys

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.db import get_engine
from app.integrations.slack.client import SlackClient, WebApiSlackClient
from app.integrations.slack.digest import build_digest
from app.models import SlackDigestConfig

log = logging.getLogger(__name__)


def _engine() -> Engine:
    return get_engine()


def _client(token: str) -> SlackClient:
    return WebApiSlackClient(token)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Slack weekly digest")
    parser.add_argument("--dry-run", action="store_true", help="Print blocks, send nothing")
    parser.add_argument("--days", type=int, default=7, help="Window length in days")
    args = parser.parse_args(argv)

    session = sessionmaker(bind=_engine(), expire_on_commit=False)()
    try:
        config = session.execute(select(SlackDigestConfig)).scalars().first()
        if config is None:
            log.info("no slack_digest_config row; nothing to send")
            return 0
        if not config.enabled:
            log.info("slack_digest_config is disabled; nothing to send")
            return 0

        # The last completed UTC day: today has no rollup yet.
        until = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)
        blocks, fallback = build_digest(
            session, until=until, days=args.days, sections=config.sections
        )

        if args.dry_run:
            print(blocks)
            print(fallback)
            return 0

        token = os.environ.get("SLACK_BOT_TOKEN", "")
        if not token:
            log.error("SLACK_BOT_TOKEN is unset or empty; cannot send digest")
            return 1

        client = _client(token)
        try:
            client.post_message(config.channel, blocks, fallback)
        except RuntimeError:
            log.exception("failed to send slack digest")
            return 1

        config.last_sent_at = dt.datetime.now(dt.UTC).replace(tzinfo=None)
        session.commit()
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
