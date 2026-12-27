from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, GroupEmailsDep, get_db
from app.middleware import REDACT_KEY_PATTERN
from app.services import users as users_svc
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("")
def list_users(
    rng: DateRange = DateRangeDep,
    sort: str = "cost_usd",
    limit: int = Query(100, ge=1, le=1000),
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
) -> dict:
    if not viewer.is_admin and REDACT_KEY_PATTERN.search(sort):
        sort = "sessions"
    try:
        return users_svc.list_users(
            db, since=rng.from_, until=rng.to, sort=sort, limit=limit, emails=emails
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{email}")
def user_detail(
    email: str,
    rng: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
) -> dict:
    result = users_svc.user_detail(db, email, since=rng.from_, until=rng.to)
    if result is None:
        raise HTTPException(404, f"no activity for {email} in range")
    return result
