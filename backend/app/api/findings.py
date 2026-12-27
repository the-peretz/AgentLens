from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_db
from app.services import findings as findings_svc
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api", tags=["findings"])

@router.get("/findings")
def findings(
    rng: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
) -> dict:
    payload = findings_svc.compute_findings(db, since=rng.from_, until=rng.to)
    if viewer.is_admin:
        return payload
    return findings_svc.withhold_cost_findings(payload)
