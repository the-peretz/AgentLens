"""Pure builders for the `subagents` rollup job.

Day boundaries. Launches are counted for starts inside [day, day+1) so they sum
to `daily_user_stats.subagents`. A subagent started shortly before midnight is
still *running* after it, so the start/stop fetch is padded: starts reach
`NO_STOP_WINDOW_MINUTES` back (those carry-over launches are never counted,
they only provide attribution windows for the new day's requests) and stops
reach a day forward (so a launch just before midnight still finds its stop).

Attribution. An api.request carrying `claude.subagent.id` is attributed
exactly. Otherwise the request is matched to subagent windows of its own
session: inside exactly one window -> that type, inside several ->
'(ambiguous)', inside none -> '(main loop)'. A window is [start, stop], or
[start, start + NO_STOP_WINDOW_MINUTES] when no stop span was seen. A request
without the tag is NEVER treated as proven main loop (older clients do not
emit it), so everything inferred is labelled 'estimated'. Known blind spot: a
main-loop request issued while a subagent runs (background subagents) lands in
that subagent's window.
"""

import datetime as dt
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from app.coralogix import subagent_queries as sq
from app.coralogix.client import DEFAULT_ROW_LIMIT, ResultLimitError
from app.coralogix.queries import safe_session_id
from app.rollup.aggregate import Row, _clamp, _email, _int, _num, _parse_ts

log = logging.getLogger(__name__)

NO_STOP_WINDOW_MINUTES = 30

MAIN_LOOP = "(main loop)"
AMBIGUOUS = "(ambiguous)"
UNKNOWN = "(unknown)"
EXACT = "exact"
ESTIMATED = "estimated"

_TYPE_MAX = 200
_REPO_MAX = 300
_MODEL_MAX = 100


@dataclass
class Launch:
    session_id: str
    email: str
    repo: str
    subagent_id: str
    subagent_type: str
    start: dt.datetime
    stop: dt.datetime | None

    @property
    def window_end(self) -> dt.datetime:
        if self.stop is not None and self.stop >= self.start:
            return self.stop
        return self.start + dt.timedelta(minutes=NO_STOP_WINDOW_MINUTES)

    @property
    def duration_ms(self) -> int | None:
        if self.stop is None:
            return None
        return max(0, int((self.stop - self.start).total_seconds() * 1000))


def _text(value: object) -> str:
    return _clamp(str(value or "").strip(), 1000)


def build_launches(start_rows: list[Row], stop_rows: list[Row]) -> list[Launch]:
    """One Launch per `subagent.start` span; every start span is a launch.

    Duplicate start spans are not collapsed, so launches keep equalling
    `daily_user_stats.subagents` (a plain count of the same spans). A stop is
    matched on (session, subagent id); the earliest stop wins and an orphan
    stop (no start seen) creates nothing.
    """
    stops: dict[tuple[str, str], tuple[dt.datetime, str]] = {}
    for r in stop_rows:
        sid, aid, ts = _text(r.get("session_id")), _text(r.get("subagent_id")), _parse_ts(
            r.get("ts")
        )
        if not sid or not aid or ts is None:
            continue
        known = stops.get((sid, aid))
        if known is None or ts < known[0]:
            stops[(sid, aid)] = (ts, _text(r.get("subagent_type")))

    launches: list[Launch] = []
    for r in start_rows:
        session, email, ts = _text(r.get("session_id")), _email(r), _parse_ts(r.get("ts"))
        if not session or not email or ts is None:
            continue
        aid = _text(r.get("subagent_id"))
        stop_ts, stop_type = stops.get((session, aid), (None, "")) if aid else (None, "")
        typ = _text(r.get("subagent_type")) or stop_type or UNKNOWN
        launches.append(
            Launch(
                session_id=session,
                email=email,
                repo=_clamp(_text(r.get("repo")), _REPO_MAX),
                subagent_id=aid,
                subagent_type=_clamp(typ, _TYPE_MAX),
                start=ts,
                stop=stop_ts,
            )
        )
    return launches


def build_stop_index(day: dt.date, stop_rows: list[Row]) -> tuple[dict[str, str], set[str]]:
    """What stop spans alone say: (subagent id -> type, sessions with a stop in `day`).

    A session whose `subagent.start` spans are missing (stops can outnumber
    starts) still has tagged api.requests. The id->type map lets those requests
    be attributed exactly, and the session ids put the session into the request
    fetch even though no start named it.
    """
    types: dict[str, str] = {}
    sessions: set[str] = set()
    for r in stop_rows:
        aid, sid, ts = _text(r.get("subagent_id")), _text(r.get("session_id")), _parse_ts(
            r.get("ts")
        )
        if aid and _text(r.get("subagent_type")):
            types.setdefault(aid, _clamp(_text(r.get("subagent_type")), _TYPE_MAX))
        if sid and ts is not None and ts.date() == day:
            sessions.add(sid)
    return types, sessions


def build_subagent_daily(day: dt.date, launches: list[Launch]) -> tuple[list[Row], list[Row]]:
    """(daily_subagent_stats rows, daily_subagent_session_stats rows) for `day`."""
    per_key: dict[tuple[str, str, str], dict] = {}
    per_session: dict[tuple[str, str], dict] = {}
    first_repo: dict[tuple[str, str], tuple[dt.datetime, str]] = {}
    for launch in sorted((x for x in launches if x.start.date() == day), key=lambda x: x.start):
        key = (launch.email, launch.subagent_type, launch.repo)
        row = per_key.setdefault(
            key,
            {"date": day, "user_email": key[0], "subagent_type": key[1], "repo": key[2],
             "launches": 0, "completed": 0, "total_duration_ms": 0, "_sessions": set()},
        )
        row["launches"] += 1
        row["_sessions"].add(launch.session_id)
        duration = launch.duration_ms
        if duration is not None:
            row["completed"] += 1
            row["total_duration_ms"] += duration
        first_repo.setdefault((launch.email, launch.session_id), (launch.start, launch.repo))
        repo = first_repo[(launch.email, launch.session_id)][1]
        srow = per_session.setdefault(
            (launch.email, repo),
            {"date": day, "user_email": launch.email, "repo": repo,
             "launches": 0, "_sessions": set()},
        )
        srow["launches"] += 1
        srow["_sessions"].add(launch.session_id)
    def finish(r: dict) -> Row:
        out = {k: v for k, v in r.items() if k != "_sessions"}
        out["sessions"] = len(r["_sessions"])
        return out

    return [finish(r) for r in per_key.values()], [finish(r) for r in per_session.values()]


def _classify(
    request: Row, by_id: dict[str, str], windows: dict[str, list[Launch]]
) -> tuple[str, str]:
    """(subagent type or pseudo type, attribution) for one api.request row."""
    aid = _text(request.get("subagent_id"))
    if aid:
        return by_id.get(aid, UNKNOWN), EXACT
    ts = _parse_ts(request.get("ts"))
    if ts is None:
        return MAIN_LOOP, ESTIMATED
    hits = [
        launch for launch in windows.get(_text(request.get("session_id")), [])
        if launch.start <= ts <= launch.window_end
    ]
    if not hits:
        return MAIN_LOOP, ESTIMATED
    return (hits[0].subagent_type if len(hits) == 1 else AMBIGUOUS), ESTIMATED


def build_subagent_model_daily(
    day: dt.date,
    launches: list[Launch],
    request_rows: list[Row],
    day_model_rows: list[Row],
    stop_types: dict[str, str] | None = None,
) -> list[Row]:
    """daily_subagent_model_stats rows for `day`.

    `request_rows` cover only sessions that launched subagents, so the
    per-user rows are NOT the whole fleet. The remainder against `day_model_rows`
    (the fleet-wide per-model totals) is written as user_email '' '(main loop)'
    rows, so a day's rows sum back to daily_model_stats. A model whose
    attributed totals already reach the fleet total gets no remainder row
    (clamped at zero, never negative).
    """
    by_id = dict(stop_types or {})
    by_id.update({x.subagent_id: x.subagent_type for x in launches if x.subagent_id})
    windows: dict[str, list[Launch]] = defaultdict(list)
    session_email: dict[str, str] = {}
    seen_windows: set[tuple[str, str]] = set()
    for launch in launches:
        session_email.setdefault(launch.session_id, launch.email)
        if launch.subagent_id:
            if (launch.session_id, launch.subagent_id) in seen_windows:
                continue
            seen_windows.add((launch.session_id, launch.subagent_id))
        windows[launch.session_id].append(launch)

    merged: dict[tuple[str, str, str, str], Row] = {}
    for r in request_rows:
        email = _email(r) or session_email.get(_text(r.get("session_id")), "")
        if not email:
            continue
        typ, attribution = _classify(r, by_id, windows)
        model = _clamp(_text(r.get("model")) or "unknown", _MODEL_MAX)
        row = merged.setdefault(
            (email, typ, model, attribution),
            {"date": day, "user_email": email, "subagent_type": typ, "model": model,
             "attribution": attribution, "requests": 0, "cost_usd": 0.0,
             "input_tokens": 0, "output_tokens": 0},
        )
        row["requests"] += 1
        row["cost_usd"] += _num(r.get("cost_usd"))
        row["input_tokens"] += _int(r.get("input_tokens"))
        row["output_tokens"] += _int(r.get("output_tokens"))

    attributed: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for row in merged.values():
        a = attributed[row["model"]]
        a[0] += row["requests"]
        a[1] += row["cost_usd"]
        a[2] += row["input_tokens"]
        a[3] += row["output_tokens"]

    remainder: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for r in day_model_rows:
        model = _clamp(_text(r.get("model")) or "unknown", _MODEL_MAX)
        total = remainder[model]
        total[0] += _num(r.get("requests"))
        total[1] += _num(r.get("cost_usd"))
        total[2] += _num(r.get("input_tokens"))
        total[3] += _num(r.get("output_tokens"))
    for model, total in remainder.items():
        a = attributed.get(model, [0.0, 0.0, 0.0, 0.0])
        requests = int(total[0] - a[0])
        if requests <= 0:
            continue
        merged[("", MAIN_LOOP, model, ESTIMATED)] = {
            "date": day, "user_email": "", "subagent_type": MAIN_LOOP, "model": model,
            "attribution": ESTIMATED, "requests": requests,
            "cost_usd": max(0.0, total[1] - a[1]),
            "input_tokens": max(0, int(total[2] - a[2])),
            "output_tokens": max(0, int(total[3] - a[3])),
        }
    return list(merged.values())


def fetch_request_rows(
    run: Callable[[str], list[Row]],
    session_ids: list[str],
    row_limit: int = DEFAULT_ROW_LIMIT,
) -> list[Row]:
    """api.request rows for `session_ids`, batched, never silently truncated.

    A batch that hits the row cap is split in half and retried (a heavy session
    can have thousands of requests); a single session at the cap raises, since
    the day would otherwise be stored partial.
    """
    valid: list[str] = []
    for sid in sorted(set(session_ids)):
        try:
            if sid != sid.strip():
                raise ValueError(sid)
            valid.append(safe_session_id(sid))
        except ValueError:
            log.warning("skipping subagent session with invalid id %r", sid[:40])
    out: list[Row] = []

    def fetch(batch: list[str]) -> None:
        try:
            rows = run(sq.q_subagent_requests(batch))
        except ResultLimitError:
            if len(batch) == 1:
                raise
        else:
            if len(rows) < row_limit:
                out.extend(rows)
                return
        if len(batch) == 1:
            raise RuntimeError(
                f"subagent requests for one session returned {len(rows)} rows, "
                f"at the {row_limit}-row cap; refusing a truncated day"
            )
        mid = len(batch) // 2
        fetch(batch[:mid])
        fetch(batch[mid:])

    for i in range(0, len(valid), sq.SESSION_BATCH):
        fetch(valid[i : i + sq.SESSION_BATCH])
    return out
