import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_cache, get_db
from app.cache import TTLCache
from app.config import get_settings
from app.services.coverage import native_activity
from app.services.telemetry import available_signals
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api", tags=["me"])


@router.get("/me")
def me(viewer: Viewer = Depends(get_viewer)) -> dict:
    return {
        "email": viewer.email,
        "demo": get_settings().agentlens_demo,
        "is_admin": viewer.is_admin,
        "is_security": viewer.is_security,
    }


@router.get("/telemetry")
def telemetry(
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
    cache: TTLCache = Depends(get_cache),
) -> list[str]:
    return cache.get_or_set(
        ("telemetry", viewer.is_security, viewer.is_admin),
        60,
        lambda: available_signals(db, security=viewer.is_security, admin=viewer.is_admin),
    )


@router.get("/telemetry/coverage")
def coverage(
    dates: DateRange = DateRangeDep,
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
    cache: TTLCache = Depends(get_cache),
) -> dict:
    settings = get_settings()
    # Summing every record is slow. The key holds all that changes the answer,
    # including both roles (they see different records) and today's date.
    native = cache.get_or_set(
        ("native", viewer.is_admin, viewer.is_security, dates.from_, dates.to, dt.date.today()),
        60,
        lambda: native_activity(
            db, dates.from_, dates.to, admin=viewer.is_admin, security=viewer.is_security
        ),
    )
    return {
        "receiver_enabled": bool(settings.otlp_bearer_token.strip())
        and not settings.agentlens_demo,
        "custom_signals": telemetry(db, viewer, cache),
        "native": native,
    }
