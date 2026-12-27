import datetime as dt

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.extra_usage.parser import ExtraUsageCsvError, parse_extra_usage_csv
from app.extra_usage.service import import_extra_usage, record_budget_snapshot
from app.services import extra_usage as extra_usage_svc
from app.services.extra_usage import WINDOWS
from app.viewer import require_admin

router = APIRouter(
    prefix="/api/extra-usage",
    tags=["extra-usage"],
    dependencies=[Depends(require_admin)],
)


class BudgetSnapshotRequest(BaseModel):
    org_name: str
    payload: dict


@router.post("/budget")
def budget_snapshot(body: BudgetSnapshotRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return record_budget_snapshot(
            db, body.org_name, body.payload, captured_at=dt.datetime.utcnow()
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("")
def report(
    days: int | None = Query(None),
    month: str | None = Query(None),
    org: str | None = Query(None),
    db: Session = Depends(get_db),
) -> dict:
    """One 30/60/90-day window (`days`, default 30) or one calendar month
    (`month=YYYY-MM`) -- never both."""
    if month is not None:
        if days is not None:
            raise HTTPException(422, "pass either days or month, not both")
        try:
            start = extra_usage_svc.parse_month(month)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return extra_usage_svc.monthly_report(db, month=start, org_name=org)
    days = 30 if days is None else days
    if days not in WINDOWS:
        raise HTTPException(422, f"days must be one of {sorted(WINDOWS)}")
    return extra_usage_svc.extra_usage_report(db, window_days=days, org_name=org)


@router.get("/months")
def months(db: Session = Depends(get_db)) -> dict:
    """Every month with data, oldest first, with per-team spend totals."""
    return extra_usage_svc.months_overview(db)


@router.get("/orgs")
def orgs(db: Session = Depends(get_db)) -> dict:
    """Team names already uploaded, for the upload picker.

    Admin-only by virtue of the router-level dependency, like every other
    route here.
    """
    return {"orgs": extra_usage_svc.known_orgs(db)}


@router.post("/upload")
async def upload(
    file: UploadFile,
    org_name: str = Form(),
    window_days: int | None = Form(default=None),
    month: str | None = Form(default=None),
    commit: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> dict:
    try:
        window_days, month_start = extra_usage_svc.upload_period(window_days, month)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not org_name.strip():
        raise HTTPException(422, "org_name must not be empty")
    text = (await file.read()).decode("utf-8-sig")
    try:
        rows = parse_extra_usage_csv(text)
    except ExtraUsageCsvError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not commit:
        total = round(sum(r["spend_usd"] for r in rows), 2)
        return {
            "preview": True,
            "rows": len(rows),
            "total_spend_usd": total,
            "sample": rows[:5],
        }
    return import_extra_usage(
        db,
        rows,
        org_name=org_name,
        window_days=window_days,
        month=month_start,
        uploaded_at=dt.datetime.utcnow(),
    )
