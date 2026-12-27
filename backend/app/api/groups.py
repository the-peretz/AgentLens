"""Group listing. Thin adapter -- no `select(`."""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, upper_bound
from app.services import groups as groups_svc
from app.viewer import Viewer, require_admin

router = APIRouter(prefix="/api/groups", tags=["groups"])


@router.get("")
def get_groups(db: Session = Depends(get_db)) -> dict:
    return {"groups": groups_svc.list_groups(db)}


@router.get("/reconcile")
def reconcile(
    days: int = Query(30, ge=1, le=730),
    db: Session = Depends(get_db),
    _: Viewer = Depends(require_admin),
) -> dict:
    until = upper_bound()
    since = until - dt.timedelta(days=days)
    return groups_svc.reconcile_groups(db, since=since, until=until)
