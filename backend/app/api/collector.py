"""The browser owns pairing and reads. A device may only replace its snapshot."""
import datetime as dt
import hashlib
import re
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.config import get_settings
from app.models import CollectorDevice as Device
from app.retention import trim
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api/collector")
Db = Annotated[Session, Depends(get_db)]
Count = Annotated[int, Field(ge=0, le=2**53 - 1)]


class Daily(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    date: dt.date
    provider: Literal["Claude Code", "Codex", "Cursor"]
    model: Literal["hidden"]
    records: Count
    input_tokens: Count
    output_tokens: Count


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1]
    daily: list[Daily] = Field(min_length=1, max_length=270)


def owner(viewer: Viewer = Depends(get_viewer)) -> str:
    if not viewer.email or get_settings().agentlens_demo:
        raise HTTPException(403, "Team sign-in required")
    return viewer.email


Owner = Annotated[str, Depends(owner)]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/pair")
def pair(email: Owner, db: Db, slot: int = Query(1, ge=1, le=5)):
    token = "al_device_" + secrets.token_urlsafe(32)
    expires = dt.datetime.now(dt.UTC) + dt.timedelta(days=90)
    values = dict(token_hash=digest(token), expires_at=expires, report=None, updated_at=None)
    stmt = insert(Device).values(owner=email, slot=slot, **values)
    db.execute(stmt.on_conflict_do_update(index_elements=[Device.owner, Device.slot], set_=values))
    db.commit()
    return {"token": token, "expires_at": expires}


@router.delete("")
def revoke(email: Owner, db: Db, slot: int = Query(1, ge=1, le=5)):
    db.execute(delete(Device).where(Device.owner == email, Device.slot == slot))
    db.commit()
    return {"paired": False}


@router.get("")
def read(email: Owner, db: Db, slot: int = Query(1, ge=1, le=5)):
    db.execute(delete(Device).where(Device.expires_at <= func.now()))
    db.commit()
    device = db.get(Device, (email, slot))
    if not device:
        return {"paired": False}
    return {"paired": True, "report": trim(device.report, get_settings().retention_days), "updated_at": device.updated_at,
            "expires_at": device.expires_at}


def authenticate(request: Request, db: Db) -> str:
    headers = request.headers.getlist("authorization")
    if len(headers) == 1 and re.fullmatch(r"Bearer al_device_[\w-]{43}", headers[0], re.ASCII):
        key = digest(headers[0][7:])
        if db.scalar(select(Device.token_hash).where(
            Device.token_hash == key, Device.expires_at > func.now()
        )):
            return key
    raise HTTPException(401, "Invalid or expired device credential")


async def payload(request: Request) -> Snapshot:
    try:
        report = Snapshot.model_validate_json(await request.body())
    except ValidationError:
        raise HTTPException(422, "Invalid daily report") from None
    today = dt.datetime.now(dt.UTC).date()
    days = {(row.date, row.provider) for row in report.daily}
    if len(days) != len(report.daily) or any(not 0 <= (today - day).days < 90 for day, _ in days):
        raise HTTPException(422, "Duplicate or out-of-window daily report")
    return report


@router.post("/snapshot")
def upload(db: Db, key: str = Depends(authenticate), report: Snapshot = Depends(payload)):
    # Check again on write so a concurrent revoke or rotation wins.
    snapshot = trim(report.model_dump(mode="json"), get_settings().retention_days)
    stmt = update(Device).where(
        Device.token_hash == key, Device.expires_at > func.now()
    ).values(updated_at=func.now() if snapshot else None, report=snapshot)
    if not db.execute(stmt.returning(Device.owner)).scalar_one_or_none():
        raise HTTPException(401, "Device revoked")
    db.commit()
    return {"accepted": True}
