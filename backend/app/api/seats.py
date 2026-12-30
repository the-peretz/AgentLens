import datetime as dt

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import DateRange, GroupEmailsDep, OptionalDateRangeDep, get_db, upper_bound
from app.config import get_settings
from app.seats.parser import SeatCsvError, parse_members_csv
from app.seats.service import import_members
from app.services import multi_seat as multi_seat_svc
from app.services import seats as seats_svc
from app.services.claude_orgs import upsert_claude_org
from app.viewer import require_admin

router = APIRouter(prefix="/api/seats", tags=["seats"])

admin_router = APIRouter(
    prefix="/api/seats",
    tags=["seats"],
    dependencies=[Depends(require_admin)],
)


@admin_router.post("/upload")
async def upload(
    file: UploadFile,
    org_name: str = Form(),
    org_uuid: str | None = Form(default=None),
    commit: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> dict:
    text = (await file.read()).decode("utf-8-sig")
    try:
        rows = parse_members_csv(text)
    except SeatCsvError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not commit:
        return {"preview": True, "rows": len(rows), "sample": rows[:5]}
    if org_uuid is not None:
        try:
            upsert_claude_org(db, org_uuid, org_name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return import_members(
        db, rows, org_name=org_name,
        uploaded_at=dt.datetime.now(dt.UTC).replace(tzinfo=None),
    )


@admin_router.get("/orgs")
def orgs(db: Session = Depends(get_db)) -> dict:
    """Org names already in use, for the upload picker.

    Admin-only alongside /upload: it is only ever consumed by the upload
    dialog, and the roster's team names are not viewer-facing data.
    """
    return {"orgs": seats_svc.known_orgs(db)}


@admin_router.get("/multi-seat")
def multi_seat_report(
    idle_days: int | None = Query(None),
    low_share_pct: float | None = Query(None),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    try:
        return multi_seat_svc.multi_seat_report(
            db, dt.datetime.now(dt.UTC).date(),
            idle_days if idle_days is not None else settings.multi_seat_idle_days,
            low_share_pct if low_share_pct is not None else settings.multi_seat_low_share_pct,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@admin_router.get("/multi-seat/{email}/timeline")
def multi_seat_user_timeline(email: str, db: Session = Depends(get_db)) -> dict:
    try:
        return multi_seat_svc.multi_seat_timeline(
            db, email, dt.datetime.now(dt.UTC).date()
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@admin_router.get("/adoption")
def adoption(
    days: int = Query(30, ge=1, le=730),
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    custom_range: DateRange | None = OptionalDateRangeDep,
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> dict:
    if month is not None:
        if custom_range is not None:
            raise HTTPException(422, "'month' cannot be combined with 'from'/'to'")
        try:
            since, until, roster_as_of = seats_svc.month_range(month)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return seats_svc.seat_adoption(
            db, since=since, until=until, emails=emails, roster_as_of=roster_as_of
        )
    if custom_range is not None:
        since = custom_range.from_
        until = custom_range.to
    else:
        until = upper_bound()
        since = until - dt.timedelta(days=days)
    return seats_svc.seat_adoption(db, since=since, until=until, emails=emails)
