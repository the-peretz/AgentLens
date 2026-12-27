import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_cache, get_client, get_db
from app.cache import TTLCache
from app.config import get_settings
from app.coralogix.client import CoralogixError, DataPrimeClient
from app.services import analytics as analytics_svc
from app.services import skill_flow as skill_flow_svc

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/skills")
def skills(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict:
    return analytics_svc.skills(db, since=rng.from_, until=rng.to)


@router.get("/skills/{skill_name}")
def skill_detail(
    skill_name: str, rng: DateRange = DateRangeDep, db: Session = Depends(get_db)
) -> dict:
    result = analytics_svc.skill_detail(db, skill_name, since=rng.from_, until=rng.to)
    if result is None:
        raise HTTPException(404, f"no data for skill {skill_name}")
    return result


@router.get("/skills/{skill_name}/flow")
def skill_flow(
    skill_name: str,
    rng: DateRange = DateRangeDep,
    client: DataPrimeClient = Depends(get_client),
    live_cache: TTLCache = Depends(get_cache),
) -> dict:
    if get_settings().agentlens_demo:
        from app.demo import demo_flow
        return demo_flow(skill_name, rng.from_, rng.to)
    ttl = get_settings().cache_ttl_slow_seconds
    try:
        result = skill_flow_svc.skill_flow(
            client,
            live_cache,
            ttl,
            skill_name,
            since=rng.from_,
            until=rng.to,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except CoralogixError as exc:
        log.warning("skill flow unavailable: Coralogix error", exc_info=True)
        raise HTTPException(503, "skill flow unavailable: Coralogix error") from exc
    if result is None:
        raise HTTPException(404, f"no flow data for skill {skill_name}")
    return result


@router.get("/repos")
def repos(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict:
    return analytics_svc.repos(db, since=rng.from_, until=rng.to)


@router.get("/repos/{repo:path}")
def repo_detail(
    repo: str, rng: DateRange = DateRangeDep, db: Session = Depends(get_db)
) -> dict:
    return analytics_svc.repo_detail(db, repo, since=rng.from_, until=rng.to)


@router.get("/context")
def context(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict:
    return analytics_svc.context_files(db, since=rng.from_, until=rng.to)


@router.get("/impact")
def impact(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict:
    return analytics_svc.impact(db, since=rng.from_, until=rng.to)


@router.get("/mcp")
def mcp(rng: DateRange = DateRangeDep, db: Session = Depends(get_db)) -> dict:
    return analytics_svc.mcp_health(db, since=rng.from_, until=rng.to)


@router.get("/mcp/{server:path}")
def mcp_detail(
    server: str, rng: DateRange = DateRangeDep, db: Session = Depends(get_db)
) -> dict:
    return analytics_svc.mcp_detail(db, server, since=rng.from_, until=rng.to)
