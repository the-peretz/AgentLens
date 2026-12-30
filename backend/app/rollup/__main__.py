import argparse
import datetime as dt
import logging
import os
import sys

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.coralogix.client import DataPrimeClient
from app.db import get_engine
from app.integrations.slack.alerts import maybe_alert_rollup_failures
from app.integrations.slack.client import WebApiSlackClient
from app.models import SlackDigestConfig
from app.rollup.runner import (
    JOBS,
    backfill,
    completed_days,
    failed_jobs_on_days,
    rerun_jobs,
    rollup_date,
    utc_today,
)

log = logging.getLogger(__name__)

# PostgreSQL advisory lock held by a running rollup. Distinct from the history
# cleanup's key: the two may run side by side.
ROLLUP_LOCK_KEY = 473180252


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
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help=(
            "Let an empty telemetry result replace rows already stored for a day. "
            "Without it such a job fails and the stored rows are kept. Use it only "
            "when you know the day really holds nothing: it cannot be undone."
        ),
    )
    args = parser.parse_args(argv)

    if args.date and args.date >= utc_today():
        parser.error(f"--date must be before today (UTC): {utc_today()} is not over yet")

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
    client = DataPrimeClient(
        api_key=settings.coralogix_api_key,
        url=settings.coralogix_query_url,
        fail_on_limit_warnings=True,
    )
    # A connection of its own: the lock lasts as long as it does, whatever the
    # rollup commits.
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as lock:
        if not lock.scalar(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": ROLLUP_LOCK_KEY}
        ):
            log.error("Another rollup is running; nothing was done. Retry when it finishes.")
            return 1
        try:
            return _run(args, only, client)
        finally:
            # Unlock rather than only close: the connection goes back to the
            # pool, and a closed one is released by the server a moment later.
            try:
                lock.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": ROLLUP_LOCK_KEY})
            except DBAPIError:
                # A dropped connection has already released the lock.
                log.warning("could not release the rollup lock", exc_info=True)
                lock.invalidate()


def _retry_failed(session: Session, client: DataPrimeClient, args: argparse.Namespace) -> int:
    """Re-run the (day, job) pairs recorded failed among the target days."""
    if args.date:
        target_days = [args.date]
    else:
        today = utc_today()
        target_days = [today - dt.timedelta(days=o) for o in range(args.backfill, 0, -1)]
    failed_map = failed_jobs_on_days(session, target_days)
    phantom = sorted({j for jobs in failed_map.values() for j in jobs} - set(JOBS))
    if phantom:
        log.warning(
            "--retry-failed: ignoring %d job(s) no longer in the job table: %s",
            len(phantom), ", ".join(phantom),
        )
    jobs_by_day = {
        day: known
        for day, jobs in failed_map.items()
        if (known := [j for j in JOBS if j in jobs])
    }
    if not jobs_by_day:
        log.info("--retry-failed: no failed jobs recorded, nothing to do")
        return 0
    still_failed = rerun_jobs(session, client, jobs_by_day, allow_empty=args.allow_empty)
    if still_failed:
        detail = ", ".join(
            f"{d.isoformat()} ({', '.join(jobs)})" for d, jobs in sorted(still_failed.items())
        )
        log.error("retry had failed jobs on %d day(s): %s", len(still_failed), detail)
    _alert_if_configured(session)
    return 1 if still_failed else 0


def _run(args: argparse.Namespace, only: list[str] | None, client: DataPrimeClient) -> int:
    session = sessionmaker(bind=get_engine(), expire_on_commit=False)()
    try:
        if args.retry_failed:
            return _retry_failed(session, client, args)
        if args.date:
            counts = rollup_date(
                session, client, args.date, only=only, allow_empty=args.allow_empty
            )
            print(counts)
            selected = set(only) if only else set(JOBS)
            failed = sorted(selected - set(counts))
            if failed:
                log.error("rollup for %s had failed jobs: %s", args.date, ", ".join(failed))
                _alert_if_configured(session)
                return 1
            _alert_if_configured(session)
            return 0
        refused: dict[dt.date, list[str]] = {}
        processed = backfill(
            session,
            client,
            args.backfill,
            force=args.force or only is not None,
            only=only,
            allow_empty=args.allow_empty,
            refused=refused,
        )
        if only is None:
            missing = _missing_days(session, args.backfill, utc_today())
            if missing:
                log.error(
                    "backfill left %d day(s) incomplete: %s",
                    len(missing),
                    ", ".join(d.isoformat() for d in missing),
                )
                _alert_if_configured(session)
                return 1
        failed_jobs = failed_jobs_on_days(session, processed)
        for day, jobs in refused.items():
            failed_jobs[day] = sorted({*failed_jobs.get(day, []), *jobs})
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
