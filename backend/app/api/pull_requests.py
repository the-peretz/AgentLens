import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import DateRange, DateRangeDep, get_db
from app.middleware import REDACT_KEY_PATTERN
from app.services import pull_requests as pull_requests_svc
from app.viewer import Viewer, get_viewer

router = APIRouter(prefix="/api/pull-requests", tags=["pull-requests"])

_PR_URL_RE = re.compile(r"^(https://github\.com/)([^/\s]+)/([^/\s]+)(/pull/\d+)$")


def _canonical_url(url: str) -> str:
    """Stored URLs have owner/repo lowercased (see rollup.build_pull_requests),
    so a link copied from GitHub with its original casing must be folded the
    same way before lookup. Anything that isn't a github pull URL passes
    through and simply won't be found."""
    match = _PR_URL_RE.match(url.strip())
    if match is None:
        return url
    prefix, owner, name, tail = match.groups()
    return f"{prefix}{owner.lower()}/{name.lower()}{tail}"


@router.get("")
def list_pull_requests(
    rng: DateRange = DateRangeDep,
    user: str | None = None,
    repo: str | None = None,
    sort: str = "created_at",
    limit: int = Query(500, ge=1, le=1000),
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
) -> dict:
    if not viewer.is_admin and REDACT_KEY_PATTERN.search(sort):
        sort = "created_at"
    try:
        payload = pull_requests_svc.list_prs(
            db,
            since=rng.from_,
            until=rng.to,
            user=user,
            repo=repo,
            sort=sort,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not viewer.is_admin:
        payload.pop("top_by_cost", None)
    return payload


@router.get("/detail")
def pull_request_detail(
    url: str,
    db: Session = Depends(get_db),
) -> dict:
    result = pull_requests_svc.pr_detail(db, _canonical_url(url))
    if result is None:
        raise HTTPException(404, "unknown pull request")
    return result


@router.get("/search")
def search_pull_requests(
    rng: DateRange = DateRangeDep,
    q: str = Query("", max_length=300),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=500),
    db: Session = Depends(get_db),
) -> dict:
    return pull_requests_svc.search_prs(
        db, since=rng.from_, until=rng.to, q=q, offset=offset, limit=limit
    )
