"""`/api/subagents*` -- thin adapters over app.services.subagents.

The exact JSON shape of each route is documented in that module's docstring.
Cost keys (`cost_usd`) are nulled for non-admins by CostRedactionMiddleware;
there is deliberately no `require_security`-style gate: this is usage data of
the same sensitivity as the Users tab, not tool content.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, GroupEmailsDep, get_db
from app.services import subagents as subagents_svc

router = APIRouter(prefix="/api/subagents", tags=["subagents"])


@router.get("")
def overview(
    rng: DateRange = DateRangeDep,
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return subagents_svc.subagent_overview(db, since=rng.from_, until=rng.to, emails=emails)


@router.get("/types/{subagent_type:path}")
def type_detail(
    subagent_type: str,
    rng: DateRange = DateRangeDep,
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return subagents_svc.subagent_type_detail(
            db, subagent_type, since=rng.from_, until=rng.to, emails=emails
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/users/{email}")
def user_detail(
    email: str,
    rng: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return subagents_svc.subagent_user_detail(db, email, since=rng.from_, until=rng.to)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
