from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_db
from app.services import usage as usage_svc

router = APIRouter(prefix="/api/usage", tags=["usage"])


@router.get("")
def usage_series(
    rng: DateRange = DateRangeDep,
    group_by: Literal["model", "user"] = "model",
    db: Session = Depends(get_db),
) -> dict:
    return usage_svc.usage_series(db, since=rng.from_, until=rng.to, group_by=group_by)
