"""Cost totals, seat verdicts and Slack messages built from stored daily data."""

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import models as m

DAY = dt.timedelta(days=1)
ALICE, BOB = "alice@example.org", "bob@example.org"


@pytest.fixture
def db(database):
    with database.begin() as conn:
        names = ", ".join(table.name for table in m.Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {names} CASCADE"))
    with Session(database) as session:
        yield session


def user_cost(day, cost, email=ALICE, **kw):
    return m.DailyUserStats(date=day, user_email=email, cost_usd=cost, **kw)


def model_cost(day, cost, model="claude-sonnet-4-6"):
    return m.DailyModelStats(date=day, model=model, cost_usd=cost)


def completed(day, job="users"):
    return m.RollupRun(run_date=day, job=job, status="completed")


def unattributed_month(db, today):
    """$520 recorded yesterday, $500 of it without a user address."""
    day = today - DAY
    db.add_all([user_cost(day, 20), model_cost(day, 520), completed(day), completed(day, "models")])
    db.flush()


def test_cost_totals_include_unattributed_usage(db):
    from app.integrations import reports
    from app.integrations.slack.digest import build_digest
    from app.services.automation import measure
    from app.services.operations import operations_summary
    from app.services.overview import overview_stats

    now = dt.datetime.now(dt.UTC).replace(year=2031, month=5, day=20)
    today = now.date()
    day = today - DAY
    unattributed_month(db, today)

    budget = operations_summary(db, now, Decimal(400))["budget"]
    assert (budget["spent_usd"], budget["state"]) == (520.0, "reached")

    measured = measure(db, "cli", today.replace(day=1), today)
    assert (float(measured["spent_usd"]), measured["covered_days"]) == (520.0, 1)

    report = reports.build_report(db, now, 7, Decimal(400))
    assert "Spend: $520.00" in report and "reached · partial spend $520.00" in report

    _, digest = build_digest(db, until=day, sections={"cost": True, "adoption": False})
    assert "This window: $520.00" in digest

    stats = overview_stats(db, day - 6 * DAY, day)
    assert stats["cost_trend"] == [{"date": day.isoformat(), "cost_usd": 520.0}]
    group = overview_stats(db, day - 6 * DAY, day, emails={ALICE})
    assert group["cost_trend"] == [{"date": day.isoformat(), "cost_usd": 20.0}]


def test_overview_active_users_include_until_in_rolling_windows(db):
    from app.services.overview import overview_stats

    until = dt.date(2031, 5, 20)
    since = until - 30 * DAY
    for ago in (30, 29, 7, 6, 0):
        db.add(user_cost(until - ago * DAY, 1, f"user{ago}@example.org", sessions=1))
    db.flush()

    kpis = overview_stats(db, since, until)["kpis"]
    assert (kpis["active_users_7d"], kpis["active_users_30d"]) == (2, 4)
    emails = {f"user{ago}@example.org" for ago in (30, 29, 7, 6)}
    group = overview_stats(db, since, until, emails=emails)["kpis"]
    assert (group["active_users_7d"], group["active_users_30d"]) == (1, 3)
    empty = overview_stats(db, since, until, emails=set())["kpis"]
    assert (empty["active_users_7d"], empty["active_users_30d"]) == (0, 0)


def test_overview_month_totals(db, monkeypatch):
    from app.services import overview
    from app.services.overview import overview_stats

    class Today(dt.date):
        @classmethod
        def today(cls):
            return dt.date(2031, 5, 15)

    monkeypatch.setattr(overview, "dt", SimpleNamespace(date=Today, timedelta=dt.timedelta))
    today = Today.today()
    month = today.replace(day=1)
    previous = dt.date(2031, 4, 1)  # first day: inside any same-length comparison window
    db.add_all(
        [user_cost(month, 20), model_cost(month, 520), user_cost(previous, 1),
         model_cost(previous, 4)]
    )
    db.flush()
    kpis = overview_stats(db, previous, today)["kpis"]
    assert (kpis["cost_mtd"], kpis["cost_prev_month"]) == (520.0, 4.0)
    group = overview_stats(db, previous, today, emails={ALICE})["kpis"]
    assert (group["cost_mtd"], group["cost_prev_month"]) == (20.0, 1.0)
    empty = overview_stats(db, previous, today, emails=set())["kpis"]
    assert (empty["cost_mtd"], empty["cost_prev_month"]) == (0.0, 0.0)


def test_day_missing_from_either_table_still_counts(db):
    from app.services.operations import operations_summary

    now = dt.datetime(2031, 5, 20, tzinfo=dt.UTC)
    first = now.date().replace(day=1)
    db.add_all(
        [
            user_cost(first, 10),  # no model rows: older history or a failed job
            model_cost(first + DAY, 7),  # nothing attributed to a user
            user_cost(first + 2 * DAY, 9),  # usage without a model name
            model_cost(first + 2 * DAY, 4),
        ]
    )
    db.flush()
    assert operations_summary(db, now, Decimal(0))["budget"]["spent_usd"] == 26.0


def test_demo_data_totals_agree(db):
    from app import demo

    now = dt.datetime(2031, 5, 20)
    members = demo._roster(db, now)
    summary = demo.defaultdict(demo.Counter)
    for age in (3, 2, 1):
        demo._day(db, now.date() - age * DAY, members, summary, {})
    db.flush()
    totals = [
        dict(db.execute(select(t.date, func.sum(t.cost_usd)).group_by(t.date)).all())
        for t in (m.DailyUserStats, m.DailyModelStats)
    ]
    assert totals[0] == pytest.approx(totals[1])
    db.rollback()


def test_digest_compares_equal_complete_windows(db, monkeypatch):
    from app.integrations.slack import __main__ as cli

    today = dt.datetime.now(dt.UTC).date()
    for ago in range(1, 30):
        db.add(user_cost(today - ago * DAY, 100, sessions=1))
    db.add(m.SlackDigestConfig(channel="C1", cron="0 14 * * 1", enabled=True, sections={}))
    db.commit()
    client = Mock()
    monkeypatch.setattr(cli, "_engine", lambda: db.get_bind())
    monkeypatch.setattr(cli, "_client", lambda token: client)
    monkeypatch.setenv("SLACK_BOT_TOKEN", "secret")
    assert cli.main([]) == 0
    fallback = client.post_message.call_args.args[2]
    assert "This window: $700.00 · Previous window: $700.00" in fallback
    assert "(+0.0%)" in fallback
    assert f"{today - 7 * DAY} → {today - DAY}" in fallback


@pytest.mark.parametrize("ends_ago", [0, 1])
def test_findings_previous_window_matches_completed_days(ends_ago):
    from app.services.findings import _prev_window

    today = dt.datetime.now(dt.UTC).date()
    since, until = today - 7 * DAY, today - ends_ago * DAY
    previous = _prev_window(since, until)
    assert previous == (since - 7 * DAY, since - DAY)


@pytest.mark.parametrize(
    "error", ["connection failed: name resolution " + "x" * 400, "<503>\n" + "&" * 3000],
    ids=["long", "markup"]
)
def test_rollup_alert_fits_slack_when_every_job_fails(db, error):
    from app.integrations.slack.alerts import maybe_alert_rollup_failures
    from app.rollup.runner import JOBS

    for job in JOBS:
        for ago in (1, 2):
            run_date = dt.date(2031, 5, 20) - ago * DAY
            db.add(m.RollupRun(run_date=run_date, job=job, status="failed", error=error))
    db.commit()
    client = Mock()
    assert maybe_alert_rollup_failures(db, client, "C1") == sorted(JOBS)
    _, blocks, _ = client.post_message.call_args.args
    texts = [block["text"]["text"] for block in blocks]
    assert len(blocks) <= 50 and all(len(t) <= 3000 for t in texts)
    joined = "\n".join(texts)
    assert all(f"*{job}*" in joined for job in JOBS)
    assert joined.count("Latest error") == 1 and "<503>" not in joined


def test_rollup_alert_splits_many_different_errors(db):
    from app.integrations.slack.alerts import maybe_alert_rollup_failures

    for number in range(30):
        for ago in (1, 2):
            run_date = dt.date(2031, 5, 20) - ago * DAY
            db.add(
                m.RollupRun(
                    run_date=run_date, job=f"job_{number:02}", status="failed",
                    error=f"{number} " + "y" * 500,
                )
            )
    db.commit()
    client = Mock()
    maybe_alert_rollup_failures(db, client, "C1")
    _, blocks, _ = client.post_message.call_args.args
    texts = [block["text"]["text"] for block in blocks]
    assert 1 < len(blocks) <= 50 and all(len(t) <= 3000 for t in texts)
    assert all(f"*job_{number:02}*" in "".join(texts) for number in range(30))


def roster(db, team, uploaded_at, *rows):
    from app.seats.service import import_members

    import_members(
        db,
        [
            {"email": email, "name": "", "role": "member", "status": status, "seat_tier": tier}
            for email, tier, status in rows
        ],
        team,
        uploaded_at,
    )


def two_teams_with_usage(db, history_days):
    """Alice works on Alpha and has never used the seat on Beta."""
    last = dt.date(2031, 5, 20)
    now = dt.datetime.combine(last, dt.time())
    for number, team in enumerate(("Alpha", "Beta"), 1):
        db.add(m.ClaudeOrg(org_uuid=f"org-{number}", team_name=team, updated_at=now))
        roster(db, team, now, (ALICE, "premium", "active"))
    for ago in range(history_days):
        day = last - ago * DAY
        db.add(
            m.DailyOrgUsage(
                date=day, user_email=ALICE, org_id="org-1", requests=5, cost_usd=1,
                first_ts=now, last_ts=now,
            )
        )
    db.commit()
    return last


@pytest.mark.parametrize("history_days", [3, 20, 21, 90])
def test_second_seat_verdict_needs_enough_history(db, history_days):
    from app.services.multi_seat import multi_seat_report

    last = two_teams_with_usage(db, history_days)
    report = multi_seat_report(db, last, 21, 5)
    second = next(s for s in report["people"][0]["seats"] if s["role"] == "second")
    assert report["history_days"] == history_days
    if history_days < 21:
        assert second["verdict"] is None and f"{history_days} days" in second["reason"]
        assert report["summary"]["removable"] == 0
        assert report["summary"]["recoverable_usd_month"] == 0
    else:
        assert second["verdict"] == "remove_never_used"
        assert second["reason"] == f"no usage in the last {history_days} days"


def test_retention_keeps_each_teams_live_roster(db, monkeypatch):
    from app import retention
    from app.seats.teams import all_current_teams

    monkeypatch.setattr(retention, "get_engine", lambda: db.get_bind())
    old = dt.datetime.now(dt.UTC).replace(tzinfo=None) - 40 * DAY
    roster(db, "Alpha", old - DAY, (ALICE, "premium", "active"), (BOB, "premium", "active"))
    roster(db, "Beta", old, ("cara@example.org", "standard", "active"))
    retention.prune(30)
    assert set(all_current_teams(db)) == {ALICE, BOB, "cara@example.org"}
    roster(db, "Alpha", old + 40 * DAY, (ALICE, "premium", "active"))
    retention.prune(30)
    assert set(db.scalars(select(m.OrgMember.email))) == {ALICE, "cara@example.org"}
    # The superseded Alpha upload is expired history and goes.
    alpha = db.scalars(
        select(m.MemberSnapshot.email).where(m.MemberSnapshot.org_name == "Alpha")
    ).all()
    assert alpha == [ALICE]


def test_upload_removes_members_whose_older_uploads_are_gone(db):
    now = dt.datetime(2031, 5, 20)
    roster(db, "Alpha", now - 40 * DAY, (ALICE, "premium", "active"), (BOB, "premium", "active"))
    db.query(m.MemberSnapshot).delete()
    db.commit()
    roster(db, "Alpha", now, (ALICE, "premium", "active"))
    assert db.scalars(select(m.OrgMember.email)).all() == [ALICE]


def test_pending_invite_does_not_replace_active_seat(db):
    from app.services.seats import seat_adoption

    now = dt.datetime(2031, 5, 20)
    roster(db, "Alpha", now, (ALICE, "standard", "active"))
    roster(db, "Beta", now, (ALICE, "premium", "pending"))
    summary = seat_adoption(db, now.date() - 7 * DAY, now.date())["summary"]
    assert (summary["total_seats"], summary["standard_seats"]) == (1, 1)
    assert summary["seat_cost_usd"] == 25
    member = db.scalars(select(m.OrgMember)).one()
    assert (member.status, member.seat_tier, member.org_name) == ("active", "standard", "Alpha")


@pytest.mark.parametrize("history_days", [21, 25, 28])
def test_short_history_does_not_announce_the_same_seat_again(db, history_days):
    """A retention window trims history, so earlier comparison days have even less of it."""
    from app.services.multi_seat import multi_seat_report, new_removable_seats

    last = two_teams_with_usage(db, history_days)
    report = multi_seat_report(db, last, 21, 5)
    second = next(s for s in report["people"][0]["seats"] if s["role"] == "second")
    assert (second["verdict"], second["is_new"]) == ("remove_never_used", False)
    assert new_removable_seats(db, last, 21, 5) == []  # daily
    assert new_removable_seats(db, last, 21, 5, since=last - 7 * DAY) == []  # weekly digest


def test_seat_that_turns_idle_is_announced_with_short_history(db):
    from app.services.multi_seat import multi_seat_report, new_removable_seats

    last = two_teams_with_usage(db, 25)
    used = last - 22 * DAY
    stamp = dt.datetime.combine(used, dt.time())
    db.add(
        m.DailyOrgUsage(
            date=used, user_email=ALICE, org_id="org-2", requests=5, cost_usd=20,
            first_ts=stamp, last_ts=stamp,
        )
    )
    db.commit()
    report = multi_seat_report(db, last, 21, 5)
    second = next(s for s in report["people"][0]["seats"] if s["role"] == "second")
    assert (second["verdict"], second["is_new"]) == ("remove_idle", True)
    for since in (None, last - 7 * DAY):
        seats = new_removable_seats(db, last, 21, 5, since=since)
        assert [seat["org_id"] for seat in seats] == ["org-2"]
