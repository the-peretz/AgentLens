import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, GroupEmailsDep, get_cache, get_client, get_db
from app.cache import TTLCache
from app.config import get_settings
from app.coralogix.client import CoralogixError, DataPrimeClient
from app.services import sessions as sessions_svc

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.get("")
def list_sessions(
    rng: DateRange = DateRangeDep,
    user: str | None = None,
    repo: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
    emails: set[str] | None = GroupEmailsDep,
    db: Session = Depends(get_db),
) -> dict:
    return sessions_svc.list_sessions(
        db, since=rng.from_, until=rng.to, user=user, repo=repo, limit=limit, emails=emails
    )


@router.get("/recent")
def recent_sessions(
    limit: int = Query(100, ge=1, le=1000),
    client: DataPrimeClient = Depends(get_client),
    live_cache: TTLCache = Depends(get_cache),
) -> dict:
    now = dt.datetime.utcnow()
    if get_settings().agentlens_demo:
        from app.demo import demo_recent
        return {"sessions": demo_recent(now)[:limit], "as_of": now.isoformat()+"Z", "live_unavailable": False}
    try:
        return sessions_svc.recent_sessions(
            client, live_cache, get_settings().cache_ttl_live_seconds, now, limit=limit
        )
    except CoralogixError:
        log.warning("sessions/recent degraded: Coralogix unavailable", exc_info=True)
        return {
            "sessions": [],
            "as_of": now.isoformat() + "Z",
            "live_unavailable": True,
        }


@router.get("/{session_id}")
def session_detail(
    session_id: str,
    db: Session = Depends(get_db),
    client: DataPrimeClient = Depends(get_client),
    live_cache: TTLCache = Depends(get_cache),
) -> dict:
    now = dt.datetime.utcnow()
    if get_settings().agentlens_demo:
        from app.demo import demo_recent, demo_spans
        summary = sessions_svc.session_summary(db, session_id) or next(
            (s for s in demo_recent(now) if s["session_id"] == session_id), None
        )
        if not summary:
            raise HTTPException(404, "Unknown session")
        return {"summary": summary, "spans": demo_spans(summary), "live_unavailable": False}
    try:
        spans = sessions_svc.session_spans(
            client, live_cache, get_settings().cache_ttl_slow_seconds, session_id, now
        )
        live_unavailable = False
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except CoralogixError:
        log.warning("Session spans unavailable because Coralogix could not be reached")
        spans = []
        live_unavailable = True

    summary = sessions_svc.session_summary(db, session_id)

    if summary is None and not spans:
        raise HTTPException(404, f"unknown session {session_id}")
    return {
        "summary": summary,
        "spans": spans,
        "live_unavailable": live_unavailable,
    }
