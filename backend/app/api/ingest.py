import datetime as dt

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.auth import require_ingest_token
from app.extra_usage.parser import ExtraUsageCsvError, parse_extra_usage_csv
from app.extra_usage.service import import_extra_usage, record_budget_snapshot
from app.seats.parser import SeatCsvError, parse_members_csv
from app.seats.service import import_members
from app.services import extra_usage as extra_usage_svc
from app.services.claude_orgs import upsert_claude_org

router = APIRouter(
    prefix="/api/ingest",
    tags=["ingest"],
    dependencies=[Depends(require_ingest_token)],
)


class BudgetSnapshotRequest(BaseModel):
    org_name: str
    payload: dict


@router.post("/seats")
async def upload_seats(
    file: UploadFile,
    org_name: str = Form(),
    org_uuid: str | None = Form(default=None),
    commit: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> dict:
    if not org_name.strip():
        raise HTTPException(422, "org_name must not be empty")
    text = (await file.read()).decode("utf-8-sig")
    try:
        rows = parse_members_csv(text)
    except SeatCsvError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not rows:
        raise HTTPException(422, "empty members export refused")
    if not commit:
        return {"preview": True, "rows": len(rows), "sample": rows[:5]}
    if org_uuid is not None:
        try:
            upsert_claude_org(db, org_uuid, org_name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return import_members(db, rows, org_name=org_name, uploaded_at=dt.datetime.utcnow())


@router.post("/extra-usage")
async def upload_extra_usage(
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
        total = round(sum(row["spend_usd"] for row in rows), 2)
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


@router.post("/budget")
def budget_snapshot(body: BudgetSnapshotRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return record_budget_snapshot(
            db, body.org_name, body.payload, captured_at=dt.datetime.utcnow()
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
