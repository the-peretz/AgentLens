import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.config import get_settings
from app.integrations import reports
from app.services import automation
from app.services.diagnostics import diagnostics_summary
from app.viewer import Viewer, get_viewer


def require_workspace_admin(viewer: Viewer = Depends(get_viewer)) -> None:
    if not viewer.is_admin or get_settings().agentlens_demo:
        raise HTTPException(403, "Self-hosted admin only")


router = APIRouter(
    prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_workspace_admin)]
)


@router.get("/diagnostics")
def diagnostics(db: Session = Depends(get_db)) -> dict:
    return diagnostics_summary(db, get_settings())


@router.get("/automation")
def automation_summary(db: Session = Depends(get_db)) -> dict:
    return automation.summary(db)


def require_json_origin(request: Request) -> None:
    if request.headers.getlist("origin") != [get_settings().public_base_url]:
        raise HTTPException(403, "Invalid origin")
    media = request.headers.getlist("content-type")
    if len(media) != 1 or media[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")


@router.put("/automation", dependencies=[Depends(require_json_origin)])
def update_automation(prefs: automation.Preferences, db: Session = Depends(get_db)) -> dict:
    configured = reports.configured_channels()
    if any(not configured[c] for c in prefs.channels("report") + prefs.channels("alert")):
        raise HTTPException(422, "Selected delivery channel is not configured")
    automation.save(db, prefs)
    return automation.summary(db)


@router.get("/automation/preview")
def automation_preview(
    source: automation.Source | None = None,
    frequency: automation.Frequency | None = None,
    monthly_budget_usd: Decimal | None = Query(None, ge=0, le=10**9, decimal_places=2),
    warning_percent: int | None = Query(None, ge=1, le=99),
    db: Session = Depends(get_db),
) -> dict:
    prefs = automation.preferences(db)
    if source is not None:
        prefs.source = source
    if frequency is not None:
        prefs.frequency = frequency
    if monthly_budget_usd is not None:
        prefs.monthly_budget_usd = monthly_budget_usd
    if warning_percent is not None:
        prefs.warning_percent = warning_percent
    return automation.preview(db, prefs, dt.datetime.now(dt.UTC).date())
