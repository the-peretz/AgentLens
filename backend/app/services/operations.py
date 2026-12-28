import datetime as dt
from decimal import Decimal

from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.orm import Session

from app.models import CollectorDevice, DailyUserStats, RollupRun


def operations_summary(db: Session, now: dt.datetime, limit: Decimal) -> dict:
    today = now.date()
    first = today.replace(day=1)
    successful = RollupRun.status == "completed"
    this_month = RollupRun.run_date >= first
    last, completed, failed = db.execute(
        select(
            func.max(RollupRun.run_date).filter(successful),
            func.count().filter(this_month, successful),
            func.count().filter(this_month, RollupRun.status == "failed"),
        ).where(RollupRun.job == "users", RollupRun.run_date < today)
    ).one()

    cutoff = now - dt.timedelta(hours=24)
    recent, stale, waiting = db.execute(
        select(
            func.count().filter(CollectorDevice.updated_at >= cutoff),
            func.count().filter(CollectorDevice.updated_at < cutoff),
            func.count().filter(CollectorDevice.updated_at.is_(None)),
        ).where(CollectorDevice.expires_at > now)
    ).one()

    total = func.sum(cast(DailyUserStats.cost_usd, Numeric))
    amount = db.execute(
        select(func.round(func.coalesce(total, 0), 2)).where(
            DailyUserStats.date >= first, DailyUserStats.date < today
        )
    ).scalar_one()
    if not limit:
        level = "off"
    elif amount >= limit:
        level = "reached"
    elif amount >= limit * Decimal("0.8"):
        level = "warning"
    else:
        level = "normal"

    return {
        "as_of": now.isoformat(),
        "last_rollup": last.isoformat() if last else None,
        "completed_days": completed,
        "expected_days": today.day - 1,
        "failed_days": failed,
        "collectors": {"recent": recent, "stale": stale, "waiting": waiting},
        "budget": {"spent_usd": float(amount), "limit_usd": float(limit), "state": level},
    }
