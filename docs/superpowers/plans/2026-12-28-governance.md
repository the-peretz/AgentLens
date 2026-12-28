# Team Controls Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Support five independent device uploads, a security event history and scheduled aggregate reports.

**Architecture:** Preserve the snapshot protocol and default slot, add a separate audit table, and run a one-shot digest via the existing operator cron. No background worker inside the web server. Each task is independently testable in order.

**Tech Stack:** PostgreSQL, Alembic, FastAPI, React, Playwright, Python SMTP and Slack SDK.

---

### Task 1: Device slots

**Files** — `backend/app/models.py`, `backend/alembic/versions/c52f432739a1_device_slots.py`, `backend/app/api/collector.py`, `frontend/src/components/CollectorPanel.tsx`, `backend/tests/test_backend.py`, `backend/tests/test_dashboard.py`.

- [ ] Test two devices for one owner, distinct reports and token lifecycles, isolation across accounts, invalid slots and default behavior. Mock browser pairing and switching, verifying old token and report disappear. Run the targeted tests below and observe missing slot isolation.
- [ ] Upgrade from e923ba13ff45, adding slot with server default 1 and range check. Change primary key to owner plus slot in ORM and database. Refuse downgrade while additional slots exist. Update schema assertions and lookups. Preserve hashed tokens and reports. Use these scoping rules on GET, POST pair and DELETE.

```python
slot: int = Query(1, ge=1, le=5)
device = db.get(Device, (email, slot))
stmt = insert(Device).values(owner=email, slot=slot, **values)
db.execute(stmt.on_conflict_do_update(index_elements=[Device.owner, Device.slot], set_=values))
db.execute(delete(Device).where(Device.owner == email, Device.slot == slot))
```

- [ ] Team only, add Device 1–5 selector. Use unmodified URLs for slot 1 and append `?slot=N` otherwise. Clear old report on switch and remount stateful panel by slot. Prevent stale responses or switch during mutations. Keep snapshot endpoint token scoped and CLI unchanged.
- [ ] Build then run `cd backend && uv run --locked python -m pytest tests/test_backend.py tests/test_dashboard.py -k 'collector or pair or device or migrat or cleanup or expired' -q`. Expect green. Stage named files and commit with `git commit -m "Isolate personal uploads by device slot"`.

### Task 2: Security audit history

**Files** — `backend/app/models.py`, `backend/alembic/versions/f0ad7419c421_security_events.py`, `backend/app/audit.py`, `backend/app/main.py`, `backend/app/api/security.py`, `backend/app/retention.py`, `frontend/src/api/hooks.ts`, `frontend/src/pages/Security.tsx`, `frontend/src/components/AuditLog.tsx`, `frontend/tour/offline.ts`, `frontend/tour/check.py`, `backend/tests/test_backend.py`, `backend/tests/test_dashboard.py`.

- [ ] Test successful and rejected requests, identity handling, no sensitive payloads, security-only authorization, age pruning and UI rendering. Run `cd backend && uv run --locked python -m pytest -k audit -q` expecting red.
- [ ] Migrate after c52f432739a1. Register pure ASGI audit middleware inside IdentityBoundary after header sanitization. Record only allowlisted pairing and revoke, seats and extra-usage uploads, ingestion, SCIM mutations and export requests. Use constant actions and trusted actor or service category. Never persist arbitrary path, query text, payloads, tokens or error details. Capture status at response start and write via threadpool in independent transaction after handling, outside route sessions. Skip demo and unauthenticated boundary rejections. Log generic audit write failures without altering responses.
- [ ] Implement security-router GET /audit (inherits require_security). Apply configured UTC day retention on reads and physical pruning. Cap newest-first results at 100 using timestamp and id.

```python
stmt = select(SecurityEvent).order_by(SecurityEvent.occurred_at.desc(), SecurityEvent.id.desc()).limit(100)
return {"events": [dict(occurred_at=e.occurred_at, actor=e.actor, action=e.action, status=e.status) for e in db.scalars(stmt)]}
```

- [ ] Add a searchable recent events section on Security labelled organization-wide, independent of filters. Use existing query transport and fictional public demo events. Build both targets and run audit and tour tests. Stage named files and commit with `git commit -m "Record and show security events with retention controls"`.

### Task 3: Scheduled reports

**Files** — `backend/app/integrations/reports.py`, `backend/tests/test_reports.py`, `compose.team.yml`, `.env.example`, `scripts/jobs.crontab`, `deploy/helm/agentlens/values.yaml`, `deploy/helm/agentlens/templates/slack.yaml`.

- [ ] Use fake delivery clients and existing database fixture. Run `cd backend && uv run --locked python -m pytest tests/test_reports.py -q` before implementation expecting failure. Test window boundaries, disabled and dry runs, both delivery types, failures, no credentials or personal data in reports or error logs.
- [ ] Add a CLI `python -m app.integrations.reports --days 7` defaulting to preview. Require explicit `--send` and channel selection. For each selected channel send a single aggregate report for the last 1–31 complete UTC days. Include CLI active users, sessions, tokens, spend and history coverage plus current monthly budget status from operations_summary. No personal rows. Use existing WebApiSlackClient and Python EmailMessage with authenticated SMTP over verified TLS, timeouts and one configured private recipient or distribution address.

```python
until = now.date()
since = until - dt.timedelta(days=days)
window = (DailyUserStats.date >= since, DailyUserStats.date < until)
with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context()) as smtp:
    smtp.login(user, password)
    smtp.send_message(message)
```

- [ ] Mirror the existing opt-in UTC Helm jobs for Slack and email using `slackReport` and `emailReport` settings. Keep the existing digest and revocation jobs intact. Render each new channel as a separate job with 1–31 day validation and the same CLI as cron. Confirm `helm template demo deploy/helm/agentlens --set image=example.invalid/test:local` omits both, then pass `--set slackReport.enabled=true,emailReport.enabled=true` to verify two jobs.
- [ ] Expose team environment settings, disabled by default. Provide commented weekly cron examples for each delivery with independent exit status. Never send real messages or modify running schedules. Run tests expecting green. Stage named files and commit with `git commit -m "Add opt-in scheduled Slack and email reports"`.

### Integration

- [ ] Update `docs/self-hosting.md`, `collector/README.md` and `README.md`. Verify both builds sequentially using `npm --prefix frontend run build` and `npm --prefix frontend run build:tour`, then full `cd backend && uv run --locked python -m pytest -q` and `backend/.venv/bin/python frontend/tour/check.py`. Expect all checks green.
