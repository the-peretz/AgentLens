import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.slack.client import SlackClient
from app.integrations.slack.seat_revocation import MAX_BLOCKS, _escape, _pack
from app.models import RollupRun

log = logging.getLogger(__name__)

FAILURE_THRESHOLD = 2
MAX_ERROR_TEXT = 200


def consecutive_failures(db: Session, job: str) -> int:
    """Trailing count of status=='failed' rows for `job`, newest run_date
    first. "Trailing" means the streak from the most recent run backwards --
    a success anywhere in that streak resets the count to 0. A naive total
    count of failed rows (ignoring order) would wrongly alert on a job that
    failed twice long ago but has since recovered.
    """
    rows = db.execute(
        select(RollupRun.status)
        .where(RollupRun.job == job)
        .order_by(RollupRun.run_date.desc())
    ).scalars().all()

    streak = 0
    for status in rows:
        if status != "failed":
            break
        streak += 1
    return streak


def _latest_error(db: Session, job: str) -> str:
    row = db.execute(
        select(RollupRun.error)
        .where(RollupRun.job == job, RollupRun.status == "failed")
        .order_by(RollupRun.run_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    return row or ""


def _short(error: str) -> str:
    text = " ".join(error.split()) or "(none recorded)"
    if len(text) > MAX_ERROR_TEXT:
        text = text[: MAX_ERROR_TEXT - 1] + "…"
    return _escape(text)


def maybe_alert_rollup_failures(
    db: Session,
    client: SlackClient,
    channel: str,
    threshold: int = FAILURE_THRESHOLD,
) -> list[str]:
    """Check every distinct job in rollup_runs for a trailing failure streak
    at or above `threshold`, and if any qualify, send ONE Slack message
    listing every failing job with its streak length and latest error text.
    Jobs with the same streak and error share a line.

    One message, not one per job: N simultaneous failures usually share one
    root cause, and N messages is a pager storm.

    Never raises -- a Slack outage must never propagate into the rollup's
    exit code, which must reflect only the rollup itself.
    """
    try:
        jobs = db.execute(select(RollupRun.job).distinct()).scalars().all()

        failing: list[tuple[str, int, str]] = []
        for job in sorted(jobs):
            streak = consecutive_failures(db, job)
            if streak >= threshold:
                failing.append((job, streak, _latest_error(db, job)))

        if not failing:
            return []

        groups: dict[tuple[int, str], list[str]] = {}
        for job, streak, error in failing:
            groups.setdefault((streak, _short(error)), []).append(job)
        lines = ["Rollup jobs failing repeatedly:"] + [
            f"{', '.join(f'*{job}*' for job in names)}: {streak} consecutive failures. "
            f"Latest error: {error}"
            for (streak, error), names in groups.items()
        ]
        sections, unpacked = _pack(lines, max_sections=MAX_BLOCKS - 1)
        if unpacked:
            sections.append(f"…and {unpacked} more not shown (Slack message size limit).")
        blocks = [
            {"type": "section", "text": {"type": "mrkdwn", "text": section}}
            for section in sections
        ]
        text = "\n".join(sections)

        client.post_message(channel, blocks, text)
        return [job for job, _streak, _error in failing]
    except Exception:  # noqa: BLE001 -- a Slack outage must never propagate
        log.exception("failed to send rollup-failure alert")
        return []
