from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, GroupEmailsDep, get_db
from app.middleware import REDACT_KEY_PATTERN
from app.services import tickets as tickets_svc
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


@router.get("")
def list_tickets(
    rng: DateRange = DateRangeDep,
    user: str | None = None,
    repo: str | None = None,
    sort: str = "cost_usd",
    limit: int = Query(500, ge=1, le=1000),
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
) -> dict:
    if not viewer.is_admin and REDACT_KEY_PATTERN.search(sort):
        sort = "last_activity_at"
    try:
        return tickets_svc.list_tickets(
            db,
            since=rng.from_,
            until=rng.to,
            user=user,
            repo=repo,
            emails=emails,
            sort=sort,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{key}")
def ticket_detail(key: str, db: Session = Depends(get_db)) -> dict:
    try:
        result = tickets_svc.ticket_detail(db, key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "unknown ticket")
    return result
