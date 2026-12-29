import datetime as dt
from decimal import Decimal

from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.orm import Session

from app.models import CollectorDevice, DailyUserStats, RollupRun


def budget_state(amount: Decimal | None, limit: Decimal, warning_percent: int) -> str:
    if not limit:
        return "off"
    if amount is None:
        return "unknown"
    if amount >= limit:
        return "reached"
    if amount >= limit * warning_percent / 100:
        return "warning"
    return "normal"


def operations_summary(
    db: Session, now: dt.datetime, limit: Decimal, warning_percent: int = 80
) -> dict:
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
    # Legacy rows default missing costs to zero. Match Workspace's positive-cost evidence.
    measured = db.execute(
        select(func.round(total, 2)).where(
            DailyUserStats.date >= first, DailyUserStats.date < today, DailyUserStats.cost_usd > 0
        )
    ).scalar_one()
    amount = measured if measured is not None else Decimal(0)
    budget = {
        "spent_usd": float(amount),
        "limit_usd": float(limit),
        "state": budget_state(amount, limit, warning_percent),
    }
    if measured is None:
        budget["measured"] = False
    if warning_percent != 80:
        budget["warning_percent"] = warning_percent

    return {
        "as_of": now.isoformat(),
        "last_rollup": last.isoformat() if last else None,
        "completed_days": completed,
        "expected_days": today.day - 1,
        "failed_days": failed,
        "collectors": {"recent": recent, "stale": stale, "waiting": waiting},
        "budget": budget,
    }
