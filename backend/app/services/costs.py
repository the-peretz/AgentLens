"""Claude Code cost per day, shared by every total of recorded spend."""

import datetime as dt

from sqlalchemy import Numeric, Subquery, cast, func, select, union_all

from app.models import DailyModelStats, DailyUserStats


def daily_costs(since: dt.date, until: dt.date, emails: set[str] | None = None) -> Subquery:
    """Rows of (date, cost) over the inclusive range, for SQL aggregation.

    Organisation totals (`emails is None`) need `daily_model_stats`, which also
    holds usage that arrived without a user address. Each day takes the larger
    of the two tables, so a day that only one of them has (a failed job, older
    history) still counts in full. Group totals can only use per-user rows.
    """
    tables: tuple[type[DailyUserStats] | type[DailyModelStats], ...] = (DailyUserStats,)
    if emails is None:
        tables += (DailyModelStats,)
    queries = []
    for table in tables:
        query = select(
            table.date.label("date"), func.sum(cast(table.cost_usd, Numeric)).label("cost")
        ).where(table.date >= since, table.date <= until)
        if emails is not None:
            query = query.where(DailyUserStats.user_email.in_(emails))
        queries.append(query.group_by(table.date))
    parts = union_all(*queries).subquery()
    return (
        select(parts.c.date, func.max(parts.c.cost).label("cost"))
        .group_by(parts.c.date)
        .subquery()
    )
