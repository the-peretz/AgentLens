import datetime as dt
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, GroupEmailsDep, get_db
from app.audit import ACTIONS, SCIM_ACTIONS
from app.config import get_settings
from app.models import SecurityEvent
from app.retention import cutoff
from app.services import security as security_svc
from app.services import security_findings as findings_svc
from app.viewer import require_security

router = APIRouter(
    prefix="/api/security",
    tags=["security"],
    dependencies=[Depends(require_security)],
)


@router.get("/inventory")
def inventory(
    rng: DateRange = DateRangeDep,
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return security_svc.inventory(db, since=rng.from_, until=rng.to, emails=emails)


@router.get("/users/{email}")
def user_detail(
    email: str,
    rng: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return security_svc.user_security_detail(db, email, since=rng.from_, until=rng.to)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/identity")
def identity(db: Session = Depends(get_db)) -> dict[str, Any]:
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    return security_svc.identity_mismatches(db, now=now)


@router.get("/board")
def board(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict[str, Any]:
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    return findings_svc.security_board(db, until=rng.to, now=now)


@router.get("/audit")
def audit(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=10_000_000),
    action: str | None = Query(None, max_length=64),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    event = SecurityEvent
    stmt = select(event.occurred_at, event.actor, event.action, event.status)
    days = get_settings().retention_days
    if days:
        first = dt.datetime.combine(cutoff(days), dt.time.min, dt.UTC)
        stmt = stmt.where(event.occurred_at >= first)
    if action:
        stmt = stmt.where(event.action == action)
    stmt = stmt.order_by(event.occurred_at.desc(), event.id.desc())
    rows = db.execute(stmt.offset(offset).limit(limit + 1)).mappings().all()
    return {
        "events": [dict(row) for row in rows[:limit]],
        "has_more": len(rows) > limit,
        "actions": sorted({*ACTIONS.values(), *SCIM_ACTIONS.values()}),
    }
