"""HTTP adapter for Claude Desktop (Cowork) telemetry.

Thin by convention: DateRange validation and HTTPException translation only.
All query logic lives in app/services/cowork.py, which MCP tools and exports
also call. This module must not construct SQLAlchemy select statements.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_db
from app.services import cowork as svc
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api/cowork", tags=["cowork"])


def _translate(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/overview")
def overview(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return svc.cowork_overview(db, rng.from_, rng.to)
    except ValueError as exc:
        raise _translate(exc) from exc


@router.get("/users")
def users(
    rng: DateRange = DateRangeDep,
    viewer: Viewer = Depends(get_viewer),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    try:
        return svc.cowork_users(db, rng.from_, rng.to, by_cost=viewer.is_admin)
    except ValueError as exc:
        raise _translate(exc) from exc


@router.get("/models")
def models(
    rng: DateRange = DateRangeDep,
    viewer: Viewer = Depends(get_viewer),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    try:
        return svc.cowork_models(db, rng.from_, rng.to, by_cost=viewer.is_admin)
    except ValueError as exc:
        raise _translate(exc) from exc


@router.get("/tools")
def tools(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        return svc.cowork_tools(db, rng.from_, rng.to)
    except ValueError as exc:
        raise _translate(exc) from exc


@router.get("/hooks")
def hooks(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        return svc.cowork_hooks(db, rng.from_, rng.to)
    except ValueError as exc:
        raise _translate(exc) from exc


@router.get("/plugins")
def plugins(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        return svc.cowork_plugins(db, rng.from_, rng.to)
    except ValueError as exc:
        raise _translate(exc) from exc


@router.get("/mcp")
def mcp(
    rng: DateRange = DateRangeDep,
    viewer: Viewer = Depends(get_viewer),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return svc.cowork_mcp(db, rng.from_, rng.to, by_cost=viewer.is_admin)
    except ValueError as exc:
        raise _translate(exc) from exc
