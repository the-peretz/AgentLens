"""Shared de-double-counting for `daily_skill_stats` reads.

A single skill invocation can be recorded twice in `daily_skill_stats`:

* once as a `skill.invoke` span → `source='slash_command'` (emitted by the
  slash-command hook when the user types `/foo`), and
* once as a `skill.result` span → `source='tool_invocation'` (emitted when the
  skill body actually runs as a tool).

Those are two observations of the *same* invocation path, not two invocations,
so `SUM(invocations)` over both sources double-counts every slash-invoked
skill (5 real invocations of a slash skill land as 5 + 5 = 10).

The rule used everywhere skills are read is **max across sources**, not a sum
and not "pick one source":

* `tool_invocation` alone would drop slash invocations that never produced a
  result span (crash, abort, skill that only registers a hook),
* `slash_command` alone would drop skills invoked directly as a tool by the
  model (never slash-typed),
* the max is the tightest lower bound available from these two partial views
  and never exceeds the true count.

**Grain matters.** The two sources describe the same invocation only within one
(skill, user, day). So the max is taken per (skill, user, date) cell and the
results are summed *after* that. Note `plugin` is NOT part of that key: the
sources resolve it independently (slash rows typically carry plugin='', tool
rows the real name), so keying on it would split the cell and reopen the very
double-count this module prevents — it is a resolved display value instead.
Maxing post-aggregate totals (i.e. letting SQL `SUM` across users first)
undercounts whenever different users reach a skill through different sources:
100 slash-only invocations by a@x plus 100 tool-only by b@x are 200 real
invocations, but `max(100, 100)` reports 100. For the same reason `users` is the
distinct *union* of emails across sources, never a max of per-source counts —
one slash-only user plus two tool-only users is 3 users, not 2.

`successes` and `avg_duration_ms` are NOT maxed: they are read from the
`tool_invocation` source alone (the only one with a real success/duration
signal), scaled to the winning invocation count. Maxing successes would take
the slash source's `successes == invocations` optimism and erase every failure
the tool source actually observed.

Per-source numbers stay available to callers via the `sources` breakdown so the
loss of detail is presentational only.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailySkillStats

TOOL_SOURCE = "tool_invocation"


def _collapse_one_grain(by_source: dict[str, dict]) -> dict:
    """Collapse one (skill, user, date) cell's per-source observations.

    Returns ``{"invocations", "successes", "avg_duration_ms"}`` for the cell.
    """
    best = max(by_source.values(), key=lambda s: s["invocations"])
    invocations = int(best["invocations"])
    signal = by_source.get(TOOL_SOURCE, best)
    signal_inv = int(signal["invocations"])
    if signal_inv and signal_inv != invocations:
        successes = min(round(int(signal["successes"]) * invocations / signal_inv), invocations)
    else:
        successes = min(int(signal["successes"]), invocations)
    return {
        "invocations": invocations,
        "successes": successes,
        "avg_duration_ms": float(signal["avg_duration_ms"]),
    }


def _cells(
    db: Session, *filters: Any
) -> dict[tuple[str, str, Any], dict[str, dict]]:
    """Per-source rows grouped by (skill_name, user_email, date).

    `plugin` is deliberately NOT part of the key. The two sources resolve it
    independently — `q_skill_invokes` (slash) usually has no
    `claude.skill.plugin` tag at all while `q_skill_results` (tool) carries the
    real plugin name, and `build_skill_daily` resolves it per source with a
    "first non-empty wins" rule — so the same real invocation routinely lands as
    a slash row with plugin='' and a tool row with plugin='example-skills'.
    Keying on plugin would split that cell in two, and the max-across-sources
    rule would never fire: 5 real invocations would report 10 again, which is
    the exact double-count this module exists to prevent.

    Plugin is instead carried per source and resolved for display as the first
    non-empty value across the cell's sources, mirroring `build_skill_daily`.
    """
    rows = db.execute(
        select(
            DailySkillStats.skill_name,
            DailySkillStats.plugin,
            DailySkillStats.user_email,
            DailySkillStats.date,
            DailySkillStats.source,
            DailySkillStats.invocations,
            DailySkillStats.successes,
            DailySkillStats.avg_duration_ms,
        ).where(*filters)
    ).all()
    cells: dict[tuple[str, str, Any], dict[str, dict]] = {}
    for name, plugin, email, date, source, inv, succ, dur in rows:
        cells.setdefault((name, email, date), {})[source] = {
            "invocations": int(inv),
            "successes": int(succ),
            "avg_duration_ms": float(dur or 0.0),
            "plugin": str(plugin or ""),
        }
    return cells


def _resolve_plugin(by_source: dict[str, dict]) -> str:
    """First non-empty plugin across a cell's sources (see `_cells`).

    Prefers TOOL_SOURCE, which is the source that actually carries the
    `claude.skill.plugin` tag; falls back to any other source that happens to
    have resolved a qualified name.
    """
    tool = by_source.get(TOOL_SOURCE, {}).get("plugin", "")
    if tool:
        return str(tool)
    for s in by_source.values():
        if s.get("plugin"):
            return str(s["plugin"])
    return ""


def skill_rows(db: Session, *filters: Any) -> list[dict]:
    """One row per skill_name, de-double-counted across sources.

    Collapses each (skill, user, date) cell first (max across sources), then
    sums the collapsed cells across users and days. `plugin` is a resolved
    display value, not part of any key — see `_cells`.
    """
    merged: dict[str, dict] = {}
    for (name, email, _date), by_source in _cells(db, *filters).items():
        m = merged.setdefault(
            name,
            {
                "skill_name": name,
                "plugin": "",
                "invocations": 0,
                "successes": 0,
                "_dur_weighted": 0.0,
                "_users": set(),
                "sources": {},
            },
        )
        cell = _collapse_one_grain(by_source)
        m["invocations"] += cell["invocations"]
        m["successes"] += cell["successes"]
        m["_dur_weighted"] += cell["avg_duration_ms"] * cell["invocations"]
        m["_users"].add(email)
        if not m["plugin"]:
            m["plugin"] = _resolve_plugin(by_source)
        for source, s in by_source.items():
            agg = m["sources"].setdefault(source, {"invocations": 0, "successes": 0})
            agg["invocations"] += s["invocations"]
            agg["successes"] += s["successes"]
    out: list[dict] = []
    for m in merged.values():
        inv = int(m["invocations"])
        m["users"] = len(m.pop("_users"))
        m["avg_duration_ms"] = (m.pop("_dur_weighted") / inv) if inv else 0.0
        m["success_rate"] = round(int(m["successes"]) / inv, 4) if inv else 0.0
        out.append(m)
    out.sort(key=lambda r: int(r["invocations"]), reverse=True)
    return out


def totals_by(db: Session, key: str, *filters: Any) -> dict[Any, int]:
    """De-double-counted invocation totals keyed by `key`.

    `key` is one of ``"skill_name"``, ``"user_email"`` or ``"date"``. Cells are
    collapsed at (skill, user, date) grain first, then summed into the requested
    key — so e.g. a per-date total still adds up every user's collapsed count
    rather than maxing across users.
    """
    index = {"skill_name": 0, "user_email": 1, "date": 2}[key]
    totals: dict[Any, int] = {}
    for cell_key, by_source in _cells(db, *filters).items():
        bucket = cell_key[index]
        totals[bucket] = totals.get(bucket, 0) + _collapse_one_grain(by_source)["invocations"]
    return totals
