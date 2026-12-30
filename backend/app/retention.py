"""Opt-in PostgreSQL history cleanup for team deployments."""
import asyncio
import datetime as dt
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import models as m
from app.cache import cache
from app.config import Settings
from app.db import get_engine

log = logging.getLogger(__name__)


def cutoff(days: int) -> dt.date:
    return dt.datetime.now(dt.UTC).date() - dt.timedelta(days=days - 1)


def diagnostics_days(days: int) -> int:
    return min(days or 7, 7)


def trim(report: dict | None, days: int) -> dict | None:
    if not report or not days:
        return report
    first = cutoff(days).isoformat()
    rows = [row for row in report["daily"] if row["date"] >= first]
    return {"version": 1, "daily": rows} if rows else None


def prune(days: int) -> None:
    if days <= 0:
        return
    first = cutoff(days)
    diagnostics_first = cutoff(diagnostics_days(days))
    midnight = dt.datetime.combine(first, dt.time.min)
    with Session(get_engine()) as db, db.begin():
        if not db.scalar(text("SELECT pg_try_advisory_xact_lock(473180251)")):
            return
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.execute(text("SET LOCAL statement_timeout = '120s'"))
        for table in m.Base.metadata.tables.values():
            if table.name.startswith("daily_") or table.name in {
                "session_model_usage", "session_activity", "org_switches"
            }:
                start = diagnostics_first if table is m.OtlpDiagnostic.__table__ else first
                db.execute(delete(table).where(table.c.date < start))
        db.execute(delete(m.SecurityEvent).where(
            m.SecurityEvent.occurred_at < midnight.replace(tzinfo=dt.UTC)
        ))
        db.execute(delete(m.RollupRun).where(m.RollupRun.run_date < first))
        end = func.coalesce(m.SessionSummary.ended_at, m.SessionSummary.started_at)
        db.execute(delete(m.SessionSummary).where(end < midnight))
        db.execute(delete(m.ClaudePullRequest).where(m.ClaudePullRequest.created_at < midnight))
        # Each team's latest upload is its live roster, however old it is.
        snapshot = m.MemberSnapshot
        latest = select(func.max(snapshot.id)).group_by(snapshot.org_name)
        live = select(snapshot.upload_id).where(snapshot.id.in_(latest))
        db.execute(
            delete(snapshot).where(
                snapshot.uploaded_at < midnight, snapshot.upload_id.not_in(live)
            )
        )
        budget = m.ExtraUsageBudgetSnapshot
        db.execute(delete(budget).where(budget.captured_at < midnight))
        upload = m.ExtraUsageUpload
        expired = select(upload.id).where(upload.uploaded_at < midnight)
        db.execute(delete(m.ExtraUsageRow).where(m.ExtraUsageRow.upload_id.in_(expired)))
        db.execute(delete(upload).where(upload.uploaded_at < midnight))
        device = m.CollectorDevice
        db.execute(delete(device).where(device.expires_at <= func.now()))
        reports = select(device).where(device.report.is_not(None)).with_for_update()
        for item in db.scalars(reports.execution_options(yield_per=100)):
            item.report = trim(item.report, days)
            if item.report is None:
                item.updated_at = None
    cache.clear()
    log.info("History cleanup completed for dates before %s UTC", first)


async def maintain(days: int) -> None:
    while True:
        try:
            await asyncio.to_thread(prune, days)
        except Exception as exc:
            # Avoid logging database parameters or personal data.
            log.error("History cleanup failed (%s). Retrying in one hour.", type(exc).__name__)
            await asyncio.sleep(3600)
            continue
        now = dt.datetime.now(dt.UTC)
        tomorrow = now.date() + dt.timedelta(days=1)
        await asyncio.sleep(
            (dt.datetime.combine(tomorrow, dt.time.min, dt.UTC) - now).total_seconds()
        )


@asynccontextmanager
async def retention(settings: Settings) -> AsyncIterator[None]:
    if settings.agentlens_demo or not settings.retention_days:
        yield
        return
    task = asyncio.create_task(maintain(settings.retention_days))
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
