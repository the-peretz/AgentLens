import datetime as dt
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, GroupEmailsDep, get_db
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
def audit(db: Session = Depends(get_db)) -> dict[str, Any]:
    event = SecurityEvent
    stmt = select(event.occurred_at, event.actor, event.action, event.status)
    days = get_settings().retention_days
    if days:
        first = dt.datetime.combine(cutoff(days), dt.time.min, dt.UTC)
        stmt = stmt.where(event.occurred_at >= first)
    stmt = stmt.order_by(event.occurred_at.desc(), event.id.desc()).limit(100)
    return {"events": [dict(row) for row in db.execute(stmt).mappings()]}
