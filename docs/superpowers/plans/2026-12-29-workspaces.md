# AgentLens v0.4.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let self-hosters onboard independent teams, diagnose incoming data and schedule measured budget alerts and reports.

**Architecture:** Use a dedicated Compose project per tenant and one admin console per deployment. Store controls, diagnostic counters and delivery claims in PostgreSQL. Existing SMTP and Slack adapters deliver opt-in summaries with an in-process scheduler.

**Tech Stack:** Python, Compose, FastAPI, Alembic, PostgreSQL, React, Playwright.

---

Use the existing checkout dependencies. From the worktree run the following for each named test file, substituting its name. Use a single foreground runner with a 210 second timeout.

```sh
cd backend
export DOCKER_HOST="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"
export PLAYWRIGHT_CHROMIUM_EXECUTABLE="$HOME/Library/Caches/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-mac-arm64/chrome-headless-shell"
python3 -c 'import subprocess as s,sys;s.run(["../../../backend/.venv/bin/python","-m","pytest","-q",sys.argv[1]],timeout=210,check=True)' tests/test_workspace.py
```

### Task 1 — Setup wizard and tenant provisioning

- [x] Create backend/tests/test_workspace.py for two teams in one org and another organization, invalid identifiers, duplicate public host/port (allow shared email domain), secret isolation, no overwrites and ambient env conflicts. Run it and expect missing launcher.
- [x] Create scripts/workspace.py using argparse and getpass. Support interactive init, list and scoped Compose actions. Generate private ignored settings per organization/team using scripts/init-team.py logic, prompt for HTTPS origin, port, admin, provider/domain and credentials, optional OTLP. Give every tenant an unambiguous project, independent network, DB, cookie, tokens, login and volumes. Validate identity and refuse collisions before startup. Enforce explicit WORKSPACE_MEMBERS for named workspaces in backend/app/boundary.py and backend/app/mcp/oauth/{provider,upstream}.py, including pending exchanges and grants. Keep scripts/team compatible. Exclude credentials via .gitignore. Never print secrets.
- [x] In compose.team.yml use `127.0.0.1:${AGENTLENS_PORT:-4180}:4180`, pass workspace identity to API and add defaulted fields in backend/app/config.py. Invoke Compose with explicit -p, --env-file, -f and sanitized environment. Use a dry config check in tests with synthetic secrets, verify separate named volumes. Document commands and reverse proxy/IdP isolation in docs/workspaces.md.
- [x] Rerun tests expecting pass and commit named files with `git commit -m 'Provision isolated organization and team workspaces'`.

### Task 2 — Admin telemetry diagnostics

- [x] Create backend/tests/test_diagnostics.py. Check admin-only GET /api/admin/diagnostics, deny demo, bad format, partial rejection, success, missing fields, stale signal and no secrets. Run and expect missing endpoint.
- [x] Add backend/alembic/versions/040_diagnostics.py and backend/app/models.py bounded counters per signal and UTC date. In backend/app/api/otlp.py and backend/app/otlp.py track authenticated accepted exports and partial or malformed input with safe categories, arrival timestamps and counts. Use PostgreSQL upsert. Keep payloads and credentials out. Prune counters on writes after seven days even when retention is disabled, and respect shorter TTLs in backend/app/retention.py.
- [x] Implement in backend/app/api/admin.py and backend/app/services/diagnostics.py, register in backend/app/main.py. Return workspace identity, safe configuration flags and setup steps, per-signal freshness, missing expected measures over trailing seven UTC days and actionable issues, plus rollup/collector health using existing services. Distinguish configured from observed. Use `if not viewer.is_admin or settings.agentlens_demo: raise HTTPException(403)`.
- [x] Rerun diagnostics and test_otlp.py, expect pass. Commit with `git commit -m 'Expose admin telemetry health and safe rejection counters'`.

### Task 3 — Budget alerts and scheduled reports

- [x] Add backend/tests/test_automation.py for role, demo, origin, validation, persistence, no data, thresholds, UTC boundaries including final day spend, disabled channels, duplicate ticks, transport errors and preview. Run expecting missing API.
- [x] Add backend/alembic/versions/040_automation.py after diagnostics and backend/app/models.py for singleton preferences and unique delivery slots. Implement GET/PUT /api/admin/automation and GET /api/admin/automation/preview in backend/app/api/admin.py. Enforce admin, team mode, JSON and same origin on mutations, bounded monthly USD and warning %, daily/weekly UTC hour and weekday, independent email/Slack toggles for alerts and reports. Validate configured channels without exposing destinations or credentials. Default all off with existing environment budget fallback.
- [x] Implement backend/app/services/automation.py. Use one chosen source (CLI rollups or native logs or native metrics) per workspace. Measure completed UTC dates, preserve absent cost versus explicit native zero and partial coverage, never combine sources. Render aggregate preview and alerts. Align legacy CLI budget readout via backend/app/api/overview.py and backend/app/services/operations.py, preserving compatibility. Reuse backend/app/integrations/reports.py transports. Keep CLI intact.
- [x] Wire cancellable periodic checks in backend/app/main.py team lifespan. Use `insert(...).on_conflict_do_nothing().returning(...)` before dispatch. Evaluate the closing month after rollover for final day spend, using the closing month key. Claim each channel and UTC period once, alerts per threshold per month, record sanitized status even on failure. Bound history and network operations. Never deliver in tests except via stubs.
- [x] Run automation and test_reports.py expecting pass. Commit with `git commit -m 'Schedule measured reports and monthly alerts per workspace'`.

### Task 4 — Admin console

- [x] Create backend/tests/test_admin_dashboard.py covering browser setup steps, missing and stale data, errors, schedule, preview, save/reload, mobile and denied roles. Run expecting missing UI.
- [x] Add frontend/src/pages/Workspace.tsx and supporting components, frontend/src/api/hooks.ts, frontend/src/api/types.ts, frontend/src/routes.tsx, frontend/src/components/layout/Sidebar.tsx and links from frontend/src/pages/Connections.tsx. Restrict route and requests to self-hosted admins. Show workspace identity and step-by-step setup, refreshable diagnostic status with actions, measured monthly spend and thresholds, channel readiness, UTC schedule, aggregate preview and delivery status. Use existing styles. Allow admins to pause delivery when preview is unavailable. Keep absent measures unavailable and demo untouched.
- [x] Run `npm --prefix frontend run build` bounded to 120 seconds, run new browser tests, expect pass. Commit with `git commit -m 'Guide admins through setup, diagnostics and automation'`.

### Integration

- [x] Update README.md, docs/self-hosting.md, docs/releases/v0.4.0.md, package and chart versions and locks, compose.image.yml and scripts/snapshot-tour.py. Explain isolation, shipping defaults, restart behavior, limitations, migration and rollback.
- [x] Build both targets, run frontend/tour/check.py and full pytest, verify Compose and Helm rendering, locks, git diff --check and gitleaks. Resolve independent final review findings.
- [ ] Commit, fast-forward, push, verify CI, release v0.4.0, verify both architectures and archive digests. Remove temporary worktree and stop session processes.
