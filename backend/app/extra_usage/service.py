import datetime as dt
import json

from sqlalchemy.orm import Session

from app.models import ExtraUsageBudgetSnapshot, ExtraUsageRow, ExtraUsageUpload


def record_budget_snapshot(
    db: Session, org_name: str, payload: dict, captured_at: dt.datetime
) -> dict:
    """Validate and append one claude.ai overage budget snapshot."""
    org_name = org_name.strip().lower()
    if not org_name:
        raise ValueError("org_name must not be empty")
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    if payload.get("limit_type") != "organization":
        raise ValueError("limit_type must be organization")
    for field in ("used_credits", "period", "currency", "is_enabled", "out_of_credits"):
        if field not in payload:
            raise ValueError(f"{field} is required")
    used = payload["used_credits"]
    if isinstance(used, bool) or not isinstance(used, int):
        raise ValueError("used_credits must be an integer")
    limit = payload.get("monthly_credit_limit")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)):
        raise ValueError("monthly_credit_limit must be an integer or null")
    for field in ("period", "currency"):
        if not isinstance(payload[field], str):
            raise ValueError(f"{field} must be a string")
    for field in ("is_enabled", "out_of_credits"):
        if not isinstance(payload[field], bool):
            raise ValueError(f"{field} must be a boolean")
    snapshot = ExtraUsageBudgetSnapshot(
        org_name=org_name,
        captured_at=captured_at,
        period=payload["period"],
        currency=payload["currency"],
        used_credits=used,
        monthly_credit_limit=limit,
        is_enabled=payload["is_enabled"],
        out_of_credits=payload["out_of_credits"],
        raw=json.dumps(payload),
    )
    db.add(snapshot)
    db.commit()
    return {
        "id": snapshot.id,
        "org_name": org_name,
        "captured_at": captured_at.isoformat(),
        "used_credits": used,
        "monthly_credit_limit": limit,
        "period": payload["period"],
    }


def import_extra_usage(
    db: Session,
    rows: list[dict],
    org_name: str,
    uploaded_at: dt.datetime,
    window_days: int | None = None,
    month: dt.date | None = None,
) -> dict:
    """Persist one extra-usage CSV as a new snapshot upload.

    Exactly one of `window_days` (a trailing 30/60/90-day export) or `month`
    (the first day of the calendar month a start_date/end_date export covers)
    must be given.

    Append-only: a re-upload of the same (org_name, window_days) creates a
    new ExtraUsageUpload with a higher id; readers resolve the latest upload
    per (org, window) so old snapshots are superseded, never destroyed.
    """
    if (window_days is None) == (month is None):
        raise ValueError("exactly one of window_days or month is required")
    if month is not None:
        if month.day != 1:
            raise ValueError("month must be the first day of a month")
        if month > uploaded_at.date():
            raise ValueError("month must not be in the future")
    org_name = org_name.strip().lower()
    if not org_name:
        raise ValueError("org_name must not be empty")
    upload = ExtraUsageUpload(
        org_name=org_name,
        window_days=window_days,
        month=month,
        uploaded_at=uploaded_at,
        row_count=len(rows),
    )
    db.add(upload)
    db.flush()  # assign upload.id before the rows reference it
    for row in rows:
        db.add(ExtraUsageRow(upload_id=upload.id, **row))
    db.commit()
    return {
        "upload_id": upload.id,
        "rows": len(rows),
        "org_name": org_name,
        "window_days": window_days,
        "month": month.strftime("%Y-%m") if month else None,
    }
