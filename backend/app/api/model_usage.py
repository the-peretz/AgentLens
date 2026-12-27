from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_db
from app.services import model_usage as svc

router = APIRouter(prefix="/api/model-usage", tags=["model-usage"])


@router.get("/mix")
def model_mix(
    rng: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
) -> dict:
    result = svc.user_model_mix(db, since=rng.from_, until=rng.to)
    consistency = svc.user_model_consistency(db, since=rng.from_, until=rng.to)
    for row in result["users"]:
        row["consistency"] = consistency.get(row["user_email"])
    return result


@router.get("/user/{email}")
def user_models(
    email: str,
    rng: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
) -> dict:
    return {
        "daily": svc.user_model_daily(db, email, since=rng.from_, until=rng.to),
        "sessions": svc.user_session_models(db, email, since=rng.from_, until=rng.to),
    }
