import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.costs import daily_costs
from app.services.multi_seat import new_removable_seats, report_data_through
from app.services.seats import seat_adoption
from app.services.users import list_users


def _included(sections: dict[str, bool] | None, key: str) -> bool:
    if not sections:
        return True
    return sections.get(key, True)


def _window(until: dt.date, days: int) -> tuple[dt.date, dt.date]:
    """The inclusive window of exactly `days` dates ending on `until`."""
    return until - dt.timedelta(days=days - 1), until


def _previous_window(until: dt.date, days: int) -> tuple[dt.date, dt.date]:
    return _window(until - dt.timedelta(days=days), days)


def _window_cost(db: Session, since: dt.date, until: dt.date) -> float:
    daily = daily_costs(since, until)
    return float(db.execute(select(func.coalesce(func.sum(daily.c.cost), 0))).scalar_one())


def _cost_section(db: Session, until: dt.date, days: int) -> dict:
    current_cost = _window_cost(db, *_window(until, days))
    prev_cost = _window_cost(db, *_previous_window(until, days))

    if prev_cost == 0:
        delta_text = "no prior-period baseline"
    else:
        pct = (current_cost - prev_cost) / prev_cost * 100
        direction = "up" if pct >= 0 else "down"
        delta_text = f"{direction} {abs(pct):.1f}% ({pct:+.1f}%) vs the previous window"

    text = (
        f"*Cost trend*\nThis window: *${current_cost:,.2f}* · "
        f"Previous window: ${prev_cost:,.2f}\n{delta_text}"
    )
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _top_users_section(db: Session, until: dt.date, days: int) -> dict:
    result = list_users(db, *_window(until, days), sort="cost_usd", limit=5)
    users = result["users"]
    if not users:
        lines = ["_no user activity in this window_"]
    else:
        lines = [
            f"{u['user_name'] or u['user_email']} ({u['user_email']}) · "
            f"{u['sessions']} sessions · ${u['cost_usd']:,.2f}"
            for u in users
        ]
    text = "*Top users*\n" + "\n".join(lines)
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _adoption_section(db: Session, until: dt.date, days: int) -> dict:
    current = seat_adoption(db, *_window(until, days))
    previous = seat_adoption(db, *_previous_window(until, days))

    cur_summary = current["summary"]
    prev_summary = previous["summary"]

    prev_sessions = {m["email"]: m["sessions"] for m in previous["members"]}
    cur_sessions = {m["email"]: m["sessions"] for m in current["members"]}
    newly_active = sum(
        1
        for email, sessions in cur_sessions.items()
        if sessions > 0 and prev_sessions.get(email, 0) == 0
    )
    went_idle = sum(
        1
        for email, sessions in prev_sessions.items()
        if sessions > 0 and cur_sessions.get(email, 0) == 0
    )

    rate_now = cur_summary["adoption_rate"]
    rate_prev = prev_summary["adoption_rate"]
    if prev_summary["total_seats"] == 0:
        rate_text = "no prior-period baseline"
    else:
        rate_text = f"{rate_now:.1%} now vs {rate_prev:.1%} previously"

    text = (
        f"*Adoption movers*\n"
        f"Active seats: *{cur_summary['active_seats']}/{cur_summary['total_seats']}* "
        f"({rate_text})\n"
        f"Newly active: {newly_active} · Went idle: {went_idle}"
    )
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _multi_seat_section(db: Session, until: dt.date, days: int = 7) -> dict | None:
    settings = get_settings()
    data_through = report_data_through(db)
    ref = min(until, data_through) if data_through else until
    candidates = new_removable_seats(
        db, until, settings.multi_seat_idle_days, settings.multi_seat_low_share_pct,
        since=ref - dt.timedelta(days=days),
    )
    if not candidates:
        return None
    entries = [
        f"{seat['email']} ({seat['team_name']}, {_seat_verdict_label(seat)})"
        for seat in candidates
    ]
    text = (
        f"🪑 {len(candidates)} second seat(s) became removable: "
        f"{', '.join(entries)} · <{settings.public_base_url.rstrip('/')}/seats|View seats>"
    )
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _seat_verdict_label(seat: dict) -> str:
    if seat["verdict"] == "remove_never_used":
        return "never used"
    if seat["verdict"] == "remove_idle":
        return f"idle since {seat['last_used']}"
    return f"at {seat['share_pct']:.1f}% of usage"


def build_digest(
    db: Session,
    until: dt.date,
    days: int = 7,
    sections: dict[str, bool] | None = None,
) -> tuple[list[dict], str]:
    """Build the weekly digest as (Block Kit blocks, plain-text fallback).

    `until` is the last date included: pass a completed day, since rollups do
    not cover the current one.
    """
    since, _ = _window(until, days)
    header_text = f"AgentLens weekly digest · {since.isoformat()} → {until.isoformat()}"
    blocks: list[dict] = [{"type": "header", "text": {"type": "plain_text", "text": header_text}}]

    if _included(sections, "cost"):
        blocks.append(_cost_section(db, until, days))
        blocks.append({"type": "divider"})
    if _included(sections, "top_users"):
        blocks.append(_top_users_section(db, until, days))
        blocks.append({"type": "divider"})
    if _included(sections, "adoption"):
        blocks.append(_adoption_section(db, until, days))
        blocks.append({"type": "divider"})
    if get_settings().multi_seat_digest_enabled and _included(sections, "multi_seat"):
        section = _multi_seat_section(db, until, days)
        if section is not None:
            blocks.append(section)
            blocks.append({"type": "divider"})

    if blocks and blocks[-1]["type"] == "divider":
        blocks.pop()

    fallback_lines = [header_text]
    for block in blocks:
        if block["type"] == "section":
            fallback_lines.append(block["text"]["text"].replace("*", "").replace("\n", " | "))
    fallback = "\n".join(fallback_lines)

    return blocks, fallback
