import datetime as dt
import json
import logging
import random
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager

import httpx

log = logging.getLogger(__name__)

_sleep = time.sleep

MAX_ATTEMPTS = 4
BASE_BACKOFF_SECONDS = 1.0

MAX_BACKOFF_SECONDS = 20.0

RETRY_AFTER_MAX_SECONDS = 120.0

MIN_QUERY_INTERVAL_SECONDS = 2.0

# Interactive callers skip the fixed pause and are held to a rolling minute instead,
# below the provider's 30 direct queries. A query gives up rather than wait longer in
# total, for a free slot and between retries.
LIVE_QUERIES_PER_MINUTE = 28
MAX_SLOT_WAIT_SECONDS = 20.0

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


DEFAULT_ROW_LIMIT = 50_000

class CoralogixError(Exception):
    pass


def _parse_retry_after(value: str | None) -> float | None:
    """Parse a Retry-After header value in the integer-seconds form.

    Coralogix commonly sends the seconds form. The HTTP-date form is legal
    per RFC 9110 but rare in practice for this API; when the header is
    absent or in a form we don't parse (e.g. an HTTP-date, or garbage), the
    caller falls back to the computed exponential backoff instead of
    ignoring the hint's *intent* to slow down.
    """
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return max(seconds, 0.0)


def _backoff_seconds(attempt: int, retry_after: float | None) -> float:
    """Seconds to sleep before the next attempt (1-indexed attempt just made).

    Retry-After, when present, is authoritative -- Coralogix is telling us
    exactly how long to back off, so no jitter is added there (a client
    sleeping less than instructed just gets throttled harder) and it is
    honored up to RETRY_AFTER_MAX_SECONDS rather than the much lower
    MAX_BACKOFF_SECONDS that bounds our own guesses. Otherwise use
    exponential backoff (BASE * 2**(attempt-1)) with full jitter (a random
    value in [0, computed]) to avoid a thundering herd of retries all
    firing on the same schedule.
    """
    if retry_after is not None:
        return min(retry_after, RETRY_AFTER_MAX_SECONDS)
    computed = min(BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)), MAX_BACKOFF_SECONDS)
    return random.uniform(0, computed)  # noqa: S311 -- jitter, not security-sensitive


class Reservation:
    """Requests already given room in the rolling minute but not yet sent."""

    def __init__(self, left: int) -> None:
        self.left = left


class DataPrimeClient:
    def __init__(
        self,
        api_key: str,
        url: str,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        min_interval: float = MIN_QUERY_INTERVAL_SECONDS,
        per_minute: int | None = None,
    ) -> None:
        self._configured = bool(api_key.strip())
        self._url = url
        self._last_request_at: float | None = None
        self._min_interval = min_interval
        self._per_minute = per_minute
        self._sent: deque[float] = deque()
        self._reserved = 0
        self._slot_lock = threading.Lock()
        self._http = httpx.Client(
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    def _pace(self) -> None:
        """Sleep just long enough to keep consecutive requests spaced apart.

        Measures time SINCE THE LAST REQUEST rather than sleeping a flat
        amount per query, so a slow query that already took longer than the
        interval costs nothing extra -- pacing must not become a per-query
        tax that adds minutes to the nightly run.
        """
        with self._slot_lock:
            now = time.monotonic()
            at = now
            if self._last_request_at is not None:
                at = max(now, self._last_request_at + self._min_interval)
            # Claimed under the lock, so threads sharing a client queue up behind each other.
            self._last_request_at = at
        if at > now:
            _sleep(at - now)

    def _take_slot(
        self, count: int, budget: float, reservation: Reservation | None = None
    ) -> float:
        """Count one request against the rolling minute, or set `count` aside in
        `reservation`. Waits at most `budget` seconds for room and returns the wait.
        """
        if self._per_minute is None:
            return 0.0
        waited = 0.0
        while True:
            with self._slot_lock:
                now = time.monotonic()
                while self._sent and now - self._sent[0] >= 60:
                    self._sent.popleft()
                excess = len(self._sent) + self._reserved + count - self._per_minute
                if excess <= 0:
                    if reservation is None:
                        self._sent.append(now)
                    else:
                        self._reserved += count
                        reservation.left += count
                    return waited
                # Reserved requests have no expiry yet, so waiting cannot free them.
                wait = (
                    self._sent[excess - 1] + 60 - now
                    if excess <= len(self._sent)
                    else float("inf")
                )
            if wait > budget - waited:
                raise CoralogixError("The telemetry query limit for this minute is used up")
            _sleep(wait)
            waited += wait

    def _use_reserved(self, reservation: Reservation | None) -> bool:
        if reservation is None:
            return False
        with self._slot_lock:
            if reservation.left == 0:
                return False
            reservation.left -= 1
            self._reserved -= 1
            self._sent.append(time.monotonic())
            return True

    @contextmanager
    def reserve(self, queries: int) -> Iterator[Reservation]:
        """Make room for `queries` requests before any is sent, or raise.

        Pass the reservation to `query`. Whatever is not used is given back.
        """
        reservation = Reservation(0)
        self._take_slot(queries, MAX_SLOT_WAIT_SECONDS, reservation)
        try:
            yield reservation
        finally:
            with self._slot_lock:
                self._reserved -= reservation.left
                reservation.left = 0

    def _post_with_retry(
        self, body: dict, reservation: Reservation | None = None
    ) -> httpx.Response:
        """POST the query body, retrying transient failures with backoff.

        Retries HTTP 429 and 5xx (RETRYABLE_STATUS_CODES) -- both indicate a
        transient server-side condition (rate limiting, momentary
        unavailability) where the same request is likely to succeed shortly.
        Any other non-200 (e.g. 400 for a malformed query) raises immediately
        with no retry: retrying a request the server has already rejected as
        invalid only burns quota and delays surfacing the real error to the
        caller.

        An interactive client (`per_minute`) also gives up as soon as the next wait
        would take the query past MAX_SLOT_WAIT_SECONDS in total.
        """
        self._pace()
        budget = float("inf") if self._per_minute is None else MAX_SLOT_WAIT_SECONDS
        last_resp: httpx.Response | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if not self._use_reserved(reservation):
                budget -= self._take_slot(1, budget)
            try:
                with self._slot_lock:
                    self._last_request_at = max(self._last_request_at, time.monotonic())
                resp = self._http.post(self._url, json=body)
            except httpx.HTTPError as exc:
                raise CoralogixError(f"DataPrime request failed: {exc}") from exc
            if resp.status_code == 200:
                return resp
            if resp.status_code not in RETRYABLE_STATUS_CODES:
                raise CoralogixError(
                    f"DataPrime query failed: HTTP {resp.status_code}: {resp.text[:500]}"
                )
            last_resp = resp
            if attempt == MAX_ATTEMPTS:
                break
            retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
            delay = _backoff_seconds(attempt, retry_after)
            if delay > budget:
                break
            budget -= delay
            log.warning(
                "DataPrime HTTP %d (attempt %d/%d), Retry-After=%s, sleeping %.1fs",
                resp.status_code, attempt, MAX_ATTEMPTS,
                retry_after if retry_after is not None else "absent", delay,
            )
            _sleep(delay)
        assert last_resp is not None  # noqa: S101 -- loop always sets it before breaking
        raise CoralogixError(
            f"DataPrime query failed after {attempt} attempts: "
            f"HTTP {last_resp.status_code}: {last_resp.text[:500]}"
        )

    def query(
        self,
        query: str,
        start: dt.datetime,
        end: dt.datetime,
        tier: str = "TIER_ARCHIVE",
        limit: int = DEFAULT_ROW_LIMIT,
        reservation: Reservation | None = None,
    ) -> list[dict]:
        if not self._configured:
            raise CoralogixError("No telemetry source configured")
        body = {
            "query": query,
            "metadata": {
                "syntax": "QUERY_SYNTAX_DATAPRIME",
                "tier": tier,
                "limit": limit,
                "startDate": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "endDate": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        }
        resp = self._post_with_retry(body, reservation)
        rows: list[dict] = []
        for line in resp.text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if obj.get("error"):
                    raise CoralogixError(
                        f"query error after {len(rows)} parsed rows: "
                        f"{json.dumps(obj['error'])[:500]}"
                    )
                for result in obj.get("result", {}).get("results", []):
                    user_data = result.get("userData", "")
                    if user_data:
                        parsed = json.loads(user_data)
                        if isinstance(parsed, dict):
                            rows.append(parsed)
            except CoralogixError:
                raise
            except (json.JSONDecodeError, TypeError, AttributeError) as exc:
                raise CoralogixError(
                    f"failed to parse DataPrime response line after {len(rows)} "
                    f"parsed rows: {exc}"
                ) from exc
        return rows
