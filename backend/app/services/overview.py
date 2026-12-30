import datetime as dt

from sqlalchemy import Integer, distinct, func, select
from sqlalchemy.orm import Session

from app.cache import TTLCache
from app.coralogix import queries as q
from app.coralogix.client import DataPrimeClient
from app.models import (
    DailyCoworkUserStats,
    DailyModelStats,
    DailySkillStats,
    DailyUserStats,
    RollupRun,
)
from app.rollup.aggregate import _num
from app.services.costs import daily_costs
from app.services.skills_agg import totals_by


def overview_stats(
    db: Session,
    since: dt.date,
    until: dt.date,
    emails: set[str] | None = None,
    *,
    by_cost: bool = True,
) -> dict:
    """Aggregate overview KPIs, trends, and top models/skills over a date range.

    `emails` optionally constrains every per-user aggregate to one identity provider
    group's members. `None` means "no filter"; an EMPTY SET means "a real
    group with no members" and must yield zeros/empties. Test `is not None`,
    never truthiness -- `if emails:` collapses the two and returns the
    company-wide view under a group label.

    Cost totals follow `daily_costs`: company-wide they include usage without a
    user address, under a group filter they are per-user sums.

    `total_requests` and `top_models` read `DailyModelStats`, which has no
    `user_email` column, so they cannot be scoped by this filter. Rather than
    silently return them company-wide inside an otherwise group-scoped
    payload (the exact confidently-wrong-number failure this feature exists
    to prevent), OMIT both keys entirely from the response when `emails is
    not None`: `kpis` has no `total_requests` key and there is no top-level
    `top_models` key. A caller cannot render a number it never received. The
    unfiltered path (`emails is None`) is unchanged.

    Token KPIs (`input_tokens`/`output_tokens`/`cache_read_tokens`/
    `cache_creation_tokens` and their `cli_`/`desktop_` splits) combine
    DailyUserStats (CLI) and DailyCoworkUserStats (Desktop/Cowork), both of
    which have `user_email`, so both ARE scopable and are always present in
    `kpis` -- including under a group filter -- unlike `total_requests`.
    """
    today = dt.date.today()
    user_filter = [DailyUserStats.user_email.in_(emails)] if emails is not None else []
    skill_filter = [DailySkillStats.user_email.in_(emails)] if emails is not None else []
    cowork_filter = (
        [DailyCoworkUserStats.user_email.in_(emails)] if emails is not None else []
    )
    week_ago = until - dt.timedelta(days=7)
    month_start = today.replace(day=1)
    prev_month_end = month_start - dt.timedelta(days=1)
    prev_month_start = prev_month_end.replace(day=1)
    # Compare like with like: as many days of the previous month as are rolled up
    # in this one. Rollups can lag, so yesterday may still be missing. This is
    # company-wide, whatever the group filter. A quiet day has a run record but
    # no rows; data seeded without run records has only the rows.
    last_possible = min(until, today - dt.timedelta(days=1))
    last_run = db.scalar(
        select(func.max(RollupRun.run_date)).where(
            RollupRun.job == "users",
            RollupRun.status == "completed",
            RollupRun.run_date <= last_possible,
        )
    )
    last_data = db.scalar(
        select(func.max(DailyUserStats.date)).where(DailyUserStats.date <= last_possible)
    )
    last_rolled_up = max(filter(None, (last_run, last_data)), default=prev_month_end)
    days_completed = (last_rolled_up - month_start).days + 1
    prev_month_end = min(
        prev_month_end, prev_month_start + dt.timedelta(days=days_completed - 1)
    )

    def active_since(d: dt.date) -> int:
        return db.execute(
            select(func.count(distinct(DailyUserStats.user_email))).where(
                DailyUserStats.date >= d, DailyUserStats.date <= until,
                DailyUserStats.sessions > 0,
                *user_filter,
            )
        ).scalar_one()

    def cost_between(first: dt.date, last: dt.date) -> float:
        days = daily_costs(first, last, emails)
        return float(db.execute(select(func.coalesce(func.sum(days.c.cost), 0))).scalar_one())

    cost_mtd = cost_between(month_start, until)
    cost_prev = cost_between(prev_month_start, prev_month_end)
    total_sessions = db.execute(
        select(func.coalesce(func.sum(DailyUserStats.sessions), 0)).where(
            DailyUserStats.date >= since, DailyUserStats.date <= until, *user_filter
        )
    ).scalar_one()
    total_subagents = db.execute(
        select(func.coalesce(func.sum(DailyUserStats.subagents), 0)).where(
            DailyUserStats.date >= since, DailyUserStats.date <= until, *user_filter
        )
    ).scalar_one()
    total_requests = (
        None
        if emails is not None
        else db.execute(
            select(func.coalesce(func.sum(DailyModelStats.requests), 0)).where(
                DailyModelStats.date >= since, DailyModelStats.date <= until
            )
        ).scalar_one()
    )

    cli_input, cli_output, cli_cache_read, cli_cache_creation = db.execute(
        select(
            func.coalesce(func.sum(DailyUserStats.input_tokens), 0),
            func.coalesce(func.sum(DailyUserStats.output_tokens), 0),
            func.coalesce(func.sum(DailyUserStats.cache_read_tokens), 0),
            func.coalesce(func.sum(DailyUserStats.cache_creation_tokens), 0),
        ).where(DailyUserStats.date >= since, DailyUserStats.date <= until, *user_filter)
    ).one()
    desktop_input, desktop_output, desktop_cache_read, desktop_cache_creation = db.execute(
        select(
            func.coalesce(func.sum(DailyCoworkUserStats.input_tokens), 0),
            func.coalesce(func.sum(DailyCoworkUserStats.output_tokens), 0),
            func.coalesce(func.sum(DailyCoworkUserStats.cache_read_tokens), 0),
            func.coalesce(func.sum(DailyCoworkUserStats.cache_creation_tokens), 0),
        ).where(
            DailyCoworkUserStats.date >= since, DailyCoworkUserStats.date <= until,
            *cowork_filter,
        )
    ).one()

    days = daily_costs(since, until, emails)
    cost_trend = [
        {"date": d.isoformat(), "cost_usd": float(c)}
        for d, c in db.execute(select(days.c.date, days.c.cost).order_by(days.c.date))
    ]
    error_trend = [
        {"date": d.isoformat(), "api_errors": int(e)}
        for d, e in db.execute(
            select(DailyUserStats.date, func.sum(DailyUserStats.api_errors).cast(Integer))
            .where(DailyUserStats.date >= since, DailyUserStats.date <= until, *user_filter)
            .group_by(DailyUserStats.date)
            .order_by(DailyUserStats.date)
        )
    ]
    top_models = (
        None
        if emails is not None
        else [
            {"model": m, "cost_usd": float(c), "requests": int(r)}
            for m, c, r in db.execute(
                select(
                    DailyModelStats.model,
                    func.sum(DailyModelStats.cost_usd),
                    func.sum(DailyModelStats.requests),
                )
                .where(DailyModelStats.date >= since, DailyModelStats.date <= until)
                .group_by(DailyModelStats.model)
                .order_by(
                    # Viewers who do not see amounts get the order of request counts.
                    func.sum(
                        DailyModelStats.cost_usd if by_cost else DailyModelStats.requests
                    ).desc(),
                    DailyModelStats.model,
                )
                .limit(10)
            )
        ]
    )
    top_skills = [
        {"skill_name": name, "invocations": n}
        for name, n in sorted(
            totals_by(
                db,
                "skill_name",
                DailySkillStats.date >= since,
                DailySkillStats.date <= until,
                *skill_filter,
            ).items(),
            key=lambda kv: kv[1],
            reverse=True,
        )[:10]
    ]
    kpis = {
        "active_users_7d": active_since(week_ago),
        "active_users_30d": active_since(until - dt.timedelta(days=30)),
        "cost_mtd": float(cost_mtd),
        "cost_mtd_month": month_start.isoformat() if until >= month_start else None,
        "cost_prev_month": float(cost_prev),
        "total_sessions": int(total_sessions),
        "total_subagents": int(total_subagents),
        "cli_input_tokens": int(cli_input),
        "cli_output_tokens": int(cli_output),
        "desktop_input_tokens": int(desktop_input),
        "desktop_output_tokens": int(desktop_output),
        "input_tokens": int(cli_input) + int(desktop_input),
        "output_tokens": int(cli_output) + int(desktop_output),
        "cache_read_tokens": int(cli_cache_read) + int(desktop_cache_read),
        "cache_creation_tokens": int(cli_cache_creation) + int(desktop_cache_creation),
    }
    result = {
        "kpis": kpis,
        "cost_trend": cost_trend,
        "error_trend": error_trend,
        "top_skills": top_skills,
    }
    if emails is None:
        assert total_requests is not None
        assert top_models is not None
        kpis["total_requests"] = int(total_requests)
        result["top_models"] = top_models
    return result


def overview_today(
    client: DataPrimeClient, live_cache: TTLCache, ttl: int, now: dt.datetime
) -> dict:
    """Raises CoralogixError; caller degrades to a nulled/`live_unavailable` payload."""
    start = dt.datetime(now.year, now.month, now.day)

    def fetch() -> dict:
        sessions = client.query(q.q_sessions_by_user(), start, now, tier="TIER_ARCHIVE")
        api = client.query(q.q_api_by_user(), start, now, tier="TIER_ARCHIVE")
        return {
            "active_users": len({r.get("user_email") for r in sessions if r.get("user_email")}),
            "sessions": int(sum(_num(r.get("sessions")) for r in sessions)),
            "cost_usd": round(sum(_num(r.get("cost_usd")) for r in api), 4),
            "as_of": now.isoformat() + "Z",
            "live_unavailable": False,
        }

    return live_cache.get_or_set(("overview_today", start.date().isoformat()), ttl, fetch)
