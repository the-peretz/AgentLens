import argparse
import datetime as dt
import logging
import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.coralogix.client import DataPrimeClient
from app.db import get_engine
from app.integrations.slack.alerts import maybe_alert_rollup_failures
from app.integrations.slack.client import WebApiSlackClient
from app.models import SlackDigestConfig
from app.rollup.runner import JOBS, backfill, completed_days, failed_jobs_on_days, rollup_date

log = logging.getLogger(__name__)


def _missing_days(db: Session, days: int, today: dt.date) -> list[dt.date]:
    """Days in the backfill range that do not have every job completed."""
    done = completed_days(db)
    return [
        day
        for day in (today - dt.timedelta(days=o) for o in range(days, 0, -1))
        if day not in done
    ]


_SECRET_PLACEHOLDER = "REPLACE_ME"


def _alert_if_configured(session: Session) -> None:
    """Fire the rollup-failure alert hook when a Slack channel is configured.

    Skips silently when there is no slack_digest_config row, no
    SLACK_BOT_TOKEN (or only the REPLACE_ME placeholder), or the row is
    disabled -- none of those are errors, they
    are just "alerting isn't set up yet." maybe_alert_rollup_failures itself
    never raises, but this wrapper is defensive about everything upstream of
    that call too (config lookup, client construction) so a problem here can
    never affect the rollup's own exit code.
    """
    try:
        config = session.execute(select(SlackDigestConfig)).scalars().first()
        if config is None or not config.enabled:
            return
        token = os.environ.get("SLACK_BOT_TOKEN", "").strip()
        if not token or token == _SECRET_PLACEHOLDER:
            return
        client = WebApiSlackClient(token)
        maybe_alert_rollup_failures(session, client, config.channel)
    except Exception:  # noqa: BLE001 -- must never affect the rollup's exit code
        log.exception("rollup-failure alert hook failed")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Coralogix -> Postgres rollup")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--date", type=dt.date.fromisoformat, help="Roll up one day (YYYY-MM-DD)")
    group.add_argument("--backfill", type=int, help="Roll up the last N days (skips completed)")
    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "With --backfill, ignore the completed-day skip and re-roll EVERY "
            "job (~33 queries/day) for every day in range, including days "
            "_COMPLETION_JOBS already treats as complete -- this is how you "
            "re-populate cowork_* history after a prior cowork failure. Not "
            "scoped to cowork-failed days alone, so a large --backfill "
            "--force can trip Coralogix rate limits same as any large "
            "backfill. Ignored with --date, which always rolls up the single "
            "day requested regardless of completion status."
        ),
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--only",
        help=(
            "Comma-separated job names to run, instead of the whole table. "
            "Repairing a partial failure this way costs a proportional number "
            "of Coralogix queries rather than the ~35 a full day issues. "
            "Implies --force: the completed-day skip is filtered through "
            "_COMPLETION_JOBS, so a day whose cowork_* jobs failed still reads "
            "as complete and would otherwise be skipped -- which is exactly "
            "the case this flag exists to repair. An unknown job name is a "
            "usage error, never a silent no-op."
        ),
    )
    selection.add_argument(
        "--retry-failed",
        action="store_true",
        help=(
            "Re-run exactly the jobs recorded `failed` in rollup_runs for the "
            "target day(s). This is the repair path after a partial failure -- "
            "without it an operator must read the log and hand-type job names "
            "into --only. Exits 0 when nothing is recorded failed."
        ),
    )
    args = parser.parse_args(argv)

    only: list[str] | None = None
    if args.only is not None:
        only = [name.strip() for name in args.only.split(",") if name.strip()]
        if not only:
            parser.error("--only requires at least one job name")
        unknown = [name for name in only if name not in set(JOBS)]
        if unknown:
            parser.error(f"unknown job name(s): {', '.join(unknown)}")

    settings = get_settings()
    if settings.retention_days:
        from app.retention import cutoff

        if args.date and args.date < cutoff(settings.retention_days):
            parser.error("Requested date is outside RETENTION_DAYS")
        if args.backfill:
            args.backfill = min(args.backfill, settings.retention_days - 1)
            if args.backfill == 0:
                log.info("No completed days in the retention window")
                return 0
    if not settings.coralogix_api_key.strip():
        parser.error("Configure CORALOGIX_API_KEY before running rollups")
    client = DataPrimeClient(api_key=settings.coralogix_api_key, url=settings.coralogix_query_url)
    session = sessionmaker(bind=get_engine(), expire_on_commit=False)()
    try:
        if args.retry_failed:
            if args.date:
                target_days = [args.date]
            else:
                today = dt.date.today()
                target_days = [
                    today - dt.timedelta(days=o) for o in range(args.backfill, 0, -1)
                ]
            failed_map = failed_jobs_on_days(session, target_days)
            only = sorted({job for jobs in failed_map.values() for job in jobs})
            phantom = [j for j in only if j not in set(JOBS)]
            if phantom:
                log.warning(
                    "--retry-failed: ignoring %d job(s) no longer in the job table: %s",
                    len(phantom), ", ".join(phantom),
                )
                only = [j for j in only if j in set(JOBS)]
            if not only:
                log.info("--retry-failed: no failed jobs recorded, nothing to do")
                return 0
            log.info("--retry-failed: re-running %s", ", ".join(only))
        if args.date:
            counts = rollup_date(session, client, args.date, only=only)
            print(counts)
            selected = set(only) if only else set(JOBS)
            failed = sorted(selected - set(counts))
            if failed:
                log.error("rollup for %s had failed jobs: %s", args.date, ", ".join(failed))
                _alert_if_configured(session)
                return 1
            _alert_if_configured(session)
            return 0
        processed = backfill(
            session, client, args.backfill, force=args.force or only is not None, only=only
        )
        if only is None:
            missing = _missing_days(session, args.backfill, dt.date.today())
            if missing:
                log.error(
                    "backfill left %d day(s) incomplete: %s",
                    len(missing),
                    ", ".join(d.isoformat() for d in missing),
                )
                _alert_if_configured(session)
                return 1
        failed_jobs = failed_jobs_on_days(session, processed)
        if only is not None:
            selected = set(only)
            failed_jobs = {
                day: [j for j in jobs if j in selected] for day, jobs in failed_jobs.items()
            }
            failed_jobs = {day: jobs for day, jobs in failed_jobs.items() if jobs}
        if failed_jobs:
            detail = ", ".join(
                f"{d.isoformat()} ({', '.join(jobs)})" for d, jobs in sorted(failed_jobs.items())
            )
            log.error(
                "backfill had failed jobs on %d day(s): %s", len(failed_jobs), detail
            )
            _alert_if_configured(session)
            return 1
        _alert_if_configured(session)
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
