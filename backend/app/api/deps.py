import datetime as dt

from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.cache import TTLCache, cache
from app.config import get_settings
from app.coralogix.client import LIVE_QUERIES_PER_MINUTE, DataPrimeClient
from app.db import get_db as get_db  # re-export for dependency override in tests
from app.services import groups as groups_svc

_client: DataPrimeClient | None = None


def get_client() -> DataPrimeClient:
    global _client
    if _client is None:
        s = get_settings()
        _client = DataPrimeClient(
            api_key=s.coralogix_api_key,
            url=s.coralogix_query_url,
            min_interval=0,
            per_minute=LIVE_QUERIES_PER_MINUTE,
        )
    return _client


def get_cache() -> TTLCache:
    return cache


class DateRange:
    """A validated, upper-bounded [from, to] day range.

    Two invariants every from/to endpoint needs and none should re-derive:

    1. ``from <= to`` — an inverted range silently returns an empty result set
       instead of telling the caller their query was nonsense, so reject it
       with 422 at the boundary.
    2. ``to <= today`` — rollup tables are keyed by a `date` column filled from
       telemetry, so a clock-skewed or hand-inserted future-dated row would
       otherwise be swept into "cost MTD"/"active users" style aggregates by an
       open-ended `date >= from` filter. Clamping the upper bound to today (or
       the caller's `to`, whichever is earlier) makes future rows unreachable
       through the API.
    """

    def __init__(self, from_: dt.date, to: dt.date) -> None:
        if from_ > to:
            raise HTTPException(
                422, f"'from' ({from_.isoformat()}) must not be after 'to' ({to.isoformat()})"
            )
        self.from_ = from_
        self.to = min(to, dt.date.today())


def date_range(
    from_: dt.date = Query(alias="from"),
    to: dt.date = Query(),
) -> DateRange:
    return DateRange(from_, to)


DateRangeDep = Depends(date_range)


def optional_date_range(
    from_: dt.date | None = Query(default=None, alias="from"),
    to: dt.date | None = Query(default=None),
) -> DateRange | None:
    """Like `date_range`, but for endpoints that also accept a `days` fallback.

    Returns `None` when neither `from` nor `to` is supplied (caller falls back
    to its `days`-based default). Supplying only one of the two is rejected
    with 422 rather than silently falling back to `days` — that silent
    discard of a caller's explicit input is the exact failure class this
    dependency exists to close (see overview.py).
    """
    if from_ is None and to is None:
        return None
    if from_ is None or to is None:
        raise HTTPException(
            422, "'from' and 'to' must both be supplied together, or both omitted"
        )
    return DateRange(from_, to)


OptionalDateRangeDep = Depends(optional_date_range)


def upper_bound(to: dt.date | None = None) -> dt.date:
    """Inclusive upper date bound for rollup-table queries: never past today."""
    today = dt.date.today()
    return today if to is None else min(to, today)


def group_emails(
    group: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> set[str] | None:
    """Resolve `?group=<name>` to a set of member emails, or None if absent.

    None (no param) means "no filter"; an empty set means "a real group with
    no active members". Downstream services test `is not None`.

    An unknown group is a 404, never an empty set: a typo and an empty team
    would otherwise be indistinguishable, and the silent version reads as
    "this team does nothing".
    """
    if group is None:
        return None
    try:
        return groups_svc.resolve_group_emails(db, group)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


GroupEmailsDep = Depends(group_emails)
