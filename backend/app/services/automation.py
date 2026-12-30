"""Workspace reports and threshold alerts over completed UTC dates."""

import asyncio
import datetime as dt
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_serializer
from sqlalchemy import Numeric, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.integrations import reports
from app.models import AutomationDelivery as Delivery
from app.models import AutomationPreferences as Stored
from app.models import DailyUserStats, NativeObservation, RollupRun
from app.services.costs import daily_costs
from app.services.operations import budget_state

Source = Literal["cli", "logs", "metrics"]
Frequency = Literal["daily", "weekly"]
LABELS = {"cli": "CLI rollups", "logs": "native logs", "metrics": "native metrics"}
DAY = dt.timedelta(days=1)


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Source = "cli"
    monthly_budget_usd: Decimal = Field(default=Decimal(0), ge=0, le=10**9, decimal_places=2)
    warning_percent: int = Field(default=80, ge=1, le=99, strict=True)
    frequency: Frequency = "weekly"
    weekday_utc: int = Field(default=0, ge=0, le=6, strict=True)
    hour_utc: int = Field(default=9, ge=0, le=23, strict=True)
    report_email: StrictBool = False
    report_slack: StrictBool = False
    alert_email: StrictBool = False
    alert_slack: StrictBool = False

    @field_serializer("monthly_budget_usd")
    def dollars(self, value: Decimal) -> float:
        return float(value)

    def channels(self, action: Literal["report", "alert"]) -> list[str]:
        return [name for name in ("email", "slack") if getattr(self, f"{action}_{name}")]


def preferences(db: Session) -> Preferences:
    row = db.get(Stored, 1)
    if row:
        return Preferences.model_validate(row.preferences)
    return Preferences().model_copy(
        update={"monthly_budget_usd": get_settings().monthly_cli_budget_usd}
    )


def save(db: Session, prefs: Preferences) -> None:
    now = dt.datetime.now(dt.UTC)
    enabled = prefs.channels("alert") if prefs.monthly_budget_usd else []
    # Preserve activation atomically across concurrent edits. Disabling clears the
    # timestamp so re-enabling a channel starts a new opt-in period.
    values: dict = {"preferences": prefs.model_dump()}
    updates = values.copy()
    for channel in ("email", "slack"):
        key = f"alert_{channel}_since"
        values[key] = now if channel in enabled else None
        updates[key] = func.coalesce(getattr(Stored, key), now) if channel in enabled else None
    db.execute(
        insert(Stored)
        .values(id=1, **values)
        .on_conflict_do_update(index_elements=["id"], set_=updates)
    )
    db.commit()


def summary(db: Session) -> dict:
    recent = select(Delivery.__table__).order_by(Delivery.created_at.desc()).limit(20)
    return {
        "preferences": preferences(db).model_dump(),
        "configured": reports.configured_channels(),
        "deliveries": [dict(row) for row in db.execute(recent).mappings()],
    }


def measure(db: Session, source: Source, start: dt.date, end: dt.date) -> dict:
    """Exclusive end. Never infer cost from sessions, requests or other signals."""
    if source == "cli":
        stats = DailyUserStats
        sessions, users = db.execute(
            select(func.sum(stats.sessions), func.count(stats.user_email.distinct())).where(
                stats.date >= start, stats.date < end
            )
        ).one()
        # Legacy rows default missing cost to zero. A day needs positive evidence
        # of cost and a completed users rollup to count toward cost coverage.
        days = daily_costs(start, end - DAY)
        amount, covered = db.execute(
            select(
                func.round(func.sum(days.c.cost), 2),
                func.count().filter(RollupRun.status == "completed"),
            )
            .select_from(days)
            .outerjoin(RollupRun, (RollupRun.run_date == days.c.date) & (RollupRun.job == "users"))
            .where(days.c.cost > 0)
        ).one()
        activity = (
            f"Active users: {users} · Sessions: {sessions}"
            if sessions is not None
            else "Activity unavailable"
        )
        gaps = False
    else:
        obs = NativeObservation
        cost = obs.measures["cost_usd"].astext.cast(Numeric)
        amount, covered, missing, records = db.execute(
            select(
                func.sum(cost),
                func.count(obs.date.distinct()).filter(cost.is_not(None)),
                func.count().filter(obs.name.in_(("api_request", "llm_request")), cost.is_(None)),
                func.count(),
            ).where(obs.signal == source, obs.date >= start, obs.date < end)
        ).one()
        activity = f"Observations: {records}" if records else "Activity unavailable"
        gaps = bool(missing)
    expected = (end - start).days
    return dict(
        spent_usd=amount,
        covered_days=covered,
        expected_days=expected,
        partial=gaps or covered < expected,
        activity=activity,
    )


def monthly(db: Session, prefs: Preferences, end: dt.date, start: dt.date | None = None) -> dict:
    totals = measure(db, prefs.source, start or end.replace(day=1), end)
    amount = totals.pop("spent_usd")
    totals.pop("activity")
    return dict(
        **totals,
        spent_usd=float(amount) if amount is not None else None,
        state=budget_state(amount, prefs.monthly_budget_usd, prefs.warning_percent),
    )


def spending(data: dict) -> str:
    amount = data["spent_usd"]
    cost = "unavailable" if amount is None else f"${amount:,.2f}"
    label = "partial " if data["partial"] else ""
    return (
        f"{label}spend: {cost} · Cost coverage: {data['covered_days']}/{data['expected_days']} days"
    )


def budget_line(prefs: Preferences, period: str, budget: dict) -> str:
    limit = (
        f" · Limit: ${prefs.monthly_budget_usd:,.2f} · Warning at {prefs.warning_percent}%"
        if prefs.monthly_budget_usd
        else ""
    )
    return f"Monthly budget {period}: {budget['state']}{limit}\n{spending(budget)}"


def heading(source: Source) -> str:
    settings = get_settings()
    labels = [settings.workspace_org, settings.workspace_team]
    workspace = [re.sub(r"[^\w .-]", "", part[:80]) for part in labels if part]
    return " · ".join(["AgentLens", *workspace, LABELS[source]])


def preview(db: Session, prefs: Preferences, end: dt.date) -> dict:
    start = end - (DAY if prefs.frequency == "daily" else 7 * DAY)
    totals = measure(db, prefs.source, start, end)
    budget = monthly(db, prefs, end)
    body = (
        f"{heading(prefs.source)} · {start} through {end - DAY} UTC\n"
        f"{totals['activity']}\n{spending(totals)}\n"
        f"{budget_line(prefs, end.strftime('%Y-%m'), budget)}"
    )
    return {"body": body, "budget": budget}


def dispatch(
    db: Session, now: dt.datetime, kind: str, period: str, channels: list[str], body: str
) -> None:
    for channel in channels:
        key = dict(kind=kind, period=period, channel=channel)
        claim = insert(Delivery).values(**key, created_at=now, status="pending")
        claimed = db.scalar(claim.on_conflict_do_nothing().returning(Delivery.channel))
        # Commit the slot before any network I/O, including on multiple API replicas.
        db.commit()
        if not claimed:
            continue
        try:
            if channel == "email":
                reports._email(body, subject=f"AgentLens · {kind} · {period}")
            else:
                reports._slack(body)
        except Exception:
            status = "failed"
        else:
            status = "sent"
        db.execute(update(Delivery).filter_by(**key).values(status=status))
        db.commit()


def tick(now: dt.datetime) -> None:
    if get_settings().agentlens_demo:
        return
    now = now.astimezone(dt.UTC)
    end = now.date()
    with Session(get_engine()) as db:
        row = db.get(Stored, 1)
        if not row:
            return
        prefs = Preferences.model_validate(row.preferences)
        alerts = prefs.channels("alert") if prefs.monthly_budget_usd else []
        scheduled = prefs.channels("report")
        if not alerts and not scheduled:
            return
        if end.day == 1:
            activated = {"email": row.alert_email_since, "slack": row.alert_slack_since}
            alerts = [
                channel
                for channel in alerts
                if (since := activated[channel]) and since.astimezone(dt.UTC).date() < end
            ]
        db.execute(delete(Delivery).where(Delivery.created_at < now - dt.timedelta(days=90)))
        db.commit()
        # On day one yesterday's month just closed. Keep checking for delayed rollups.
        start = (end - DAY).replace(day=1)
        if alerts:
            budget = monthly(db, prefs, end, start)
            state = budget["state"]
            if state in ("warning", "reached"):
                period = start.strftime("%Y-%m")
                body = (
                    f"{heading(prefs.source)} through {end - DAY} UTC\n"
                    f"{budget_line(prefs, period, budget)}"
                )
                dispatch(db, now, state, period, alerts, body)
        if (
            scheduled
            and now.hour == prefs.hour_utc
            and (prefs.frequency == "daily" or end.weekday() == prefs.weekday_utc)
        ):
            slot = end if prefs.frequency == "daily" else end - end.weekday() * DAY
            dispatch(
                db,
                now,
                prefs.frequency,
                slot.isoformat(),
                scheduled,
                preview(db, prefs, end)["body"],
            )


async def maintain() -> None:
    while True:
        try:
            await asyncio.to_thread(tick, dt.datetime.now(dt.UTC))
        except Exception:
            logging.getLogger(__name__).error("Workspace automation check failed")
        await asyncio.sleep(300)


@asynccontextmanager
async def scheduler(settings: Settings) -> AsyncIterator[None]:
    if settings.agentlens_demo:
        yield
        return
    task = asyncio.create_task(maintain())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
