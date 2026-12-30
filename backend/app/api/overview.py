import datetime as dt
import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import (
    DateRange,
    GroupEmailsDep,
    OptionalDateRangeDep,
    get_cache,
    get_client,
    get_db,
    upper_bound,
)
from app.cache import TTLCache
from app.config import get_settings
from app.coralogix.client import CoralogixError, DataPrimeClient
from app.services import overview as overview_svc
from app.services.automation import preferences
from app.services.operations import operations_summary
from app.viewer import Viewer, get_viewer, require_admin

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/overview", tags=["overview"])


@router.get("")
def overview(
    days: int = Query(30, ge=1, le=730),
    custom_range: DateRange | None = OptionalDateRangeDep,
    emails: set[str] | None = GroupEmailsDep,
    viewer: Viewer = Depends(get_viewer),
    db: Session = Depends(get_db),
) -> dict:
    today = dt.date.today()
    if custom_range is not None:
        since = custom_range.from_
        until = custom_range.to
    else:
        since = today - dt.timedelta(days=days)
        until = upper_bound()
    return overview_svc.overview_stats(
        db, since=since, until=until, emails=emails, by_cost=viewer.is_admin
    )


@router.get("/today")
def overview_today(
    client: DataPrimeClient = Depends(get_client),
    live_cache: TTLCache = Depends(get_cache),
) -> dict:
    if get_settings().agentlens_demo:
        from app.demo import demo_today
        return demo_today()
    ttl = get_settings().cache_ttl_live_seconds
    now = dt.datetime.utcnow()

    try:
        return overview_svc.overview_today(client, live_cache, ttl, now)
    except CoralogixError:
        log.warning("overview/today degraded: Coralogix unavailable", exc_info=True)
        return {
            "active_users": None,
            "sessions": None,
            "cost_usd": None,
            "as_of": now.isoformat() + "Z",
            "live_unavailable": True,
        }


@router.get("/operations", dependencies=[Depends(require_admin)])
def operations(db: Session = Depends(get_db)) -> dict:
    prefs = preferences(db)
    now = dt.datetime.now(dt.UTC)
    if prefs.source == "cli":
        return operations_summary(db, now, prefs.monthly_budget_usd, prefs.warning_percent)
    return operations_summary(db, now, get_settings().monthly_cli_budget_usd)
