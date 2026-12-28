# Native Claude OpenTelemetry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Receive official Claude telemetry, show measured activity, and explain which features each deployment can support.

**Architecture:** An opt-in OTLP/HTTP receiver writes an allowlisted, retry-safe PostgreSQL dataset independent of Coralogix. A signed-in read API groups native evidence by signal and date and reports gaps without adding overlapping measurements. Overview and Telemetry Coverage share these results.

**Tech Stack:** FastAPI, opentelemetry-proto, SQLAlchemy, Alembic, PostgreSQL, React Query, Vite, pytest and Playwright.

---

Use the isolated worktree. Run one foreground command at a time with a timeout. Backend commands below run in backend using the existing Python 3.12 environment. Use synthetic OTLP fixtures only.

### Task 1. Receive native telemetry

- [x] Create backend/tests/test_otlp.py. Assert a valid export produces 200, a replay does not increase the count, a bad token returns 401, disabled returns 503 and demo rejects writes. Exercise all signals, JSON/protobuf, redaction, limits, malformed data, mixed batches, delta counters, and retention. Run `../../../backend/.venv/bin/python -m pytest -q tests/test_otlp.py` and confirm missing receiver.
- [x] Add opentelemetry-proto to backend/pyproject.toml and update backend/uv.lock. Create backend/app/otlp.py for decoding and normalization. For logs use eventName or event.name, for spans name, for counters require delta sums. Accept only recognized Claude events, counters and spans. Retain only bounded numeric measures, categories and UTC times. Preserve absent versus explicit zero. Count tool, skill, delegation, security and MCP activity without content. Reject unsafe sizes and invalid numeric values.
- [x] Add backend/app/models.py and backend/alembic/versions/*_native_otel.py for retained observations. Use a unique fingerprint, date index, and PostgreSQL `insert(...).on_conflict_do_nothing()` to tolerate retries. Use daily_ prefix with date column for automatic cleanup or explicitly update backend/app/retention.py. Reject expired records. Keep the custom rollup tables independent.
- [x] Add backend/app/api/otlp.py, register in backend/app/main.py. Use `POST /api/ingest/otlp/v1/{logs,metrics,traces}` with a dedicated OTLP_BEARER_TOKEN, disabled by default. Update backend/app/config.py, auth.py and middleware.py to authenticate before decoding and isolate existing tokens. Enforce body and decoded record bounds. Return appropriate OTLP success or partial success and sanitized errors.
- [x] Re-run focused pytest and Ruff. Expect green tests. Commit named files with `git commit -m 'Receive native Claude OTLP records with private retry-safe storage'`.

### Task 2. Report availability and measured values

- [x] Create backend/tests/test_coverage.py with native exports through HTTP. Check empty, partial, mixed custom/native, member, admin, security, missing fields, explicit zeros, retry and date boundaries. Run `../../../backend/.venv/bin/python -m pytest -q tests/test_coverage.py` and verify missing endpoint.
- [x] Create backend/app/services/coverage.py and add signed-in `GET /api/telemetry/coverage?from=YYYY-MM-DD&to=YYYY-MM-DD` to backend/app/api/me.py with DateRangeDep. Return native counts, latest timestamps and metrics grouped by logs, metrics and traces, and available custom features via backend/app/services/telemetry.py. Omit absent values and never combine overlapping sources. Restrict cost and security detail server-side. Keep native PR counts separate from searchable PR records. Do not use credential identity for end-user attribution.
- [x] Re-run focused tests and Ruff. Commit with `git commit -m 'Expose role-aware native activity and telemetry coverage'`.

### Task 3. Show only supported dashboard data

- [x] Extend backend/tests/test_dashboard.py with synthetic empty, native-only, partial and mixed responses, admin/member visibility, date changes, mobile layout and direct navigation. Run `../../../backend/.venv/bin/python -m pytest -q tests/test_dashboard.py -k coverage` against the old build and expect failure.
- [x] Add typed hooks to frontend/src/api/hooks.ts and types.ts, frontend/src/pages/TelemetryCoverage.tsx, frontend/src/components/NativeActivity.tsx and a self-hosted route in frontend/src/routes.tsx and components/layout/Sidebar.tsx. Show signal status, last activity, available measured fields and actionable reasons for gaps. Never show credentials or raw payloads. Leave the public tour offline.
- [x] Integrate the native summary into frontend/src/pages/Overview.tsx and components/DashboardViews.tsx, preserving saved layouts. Review frontend/src/lib/telemetry.ts and dependent analytics pages for unsupported fields and links. Apply role checks, distinguish empty ranges from missing support, avoid fake zeros or adding counts across sources, and label organization scope.
- [x] Run `npm --prefix frontend run build`, focused browser tests and `npm --prefix frontend run build:tour`. Expect green. Commit with `git commit -m 'Show native Claude activity and explain telemetry coverage'`.

### Task 3b. Carry field checks through existing pages

- [x] Extend backend/tests/test_backend.py and backend/tests/test_dashboard.py to exercise partial custom telemetry, role restrictions and mixed datasets. Reproduce unsupported fields using `../../../backend/.venv/bin/python -m pytest -q tests -k partial_fields`.
- [x] In backend/app/services/telemetry.py report source-specific evidence for optional measurements. In frontend/src/lib/telemetry.ts and frontend/src/pages/{Usage,Sessions,SessionDetail,Skills,SkillDetail,Cowork,PullRequests,PullRequestDetail,Tickets,TicketDetail,RepoDetail,Users,UserDetail,Impact}.tsx and their shared components hide unmeasured costs, token fields and links to unsupported analytics. Keep independent administrative imports and full demo intact. For example, use `isAdmin && has("session-billing")` for session-derived cost and never enable a detail route solely from a native count.
- [x] Build, rerun focused tests and commit with `git commit -m 'Gate optional analytics fields on source-specific evidence'`.

### Release coordination

- [x] Update .env.example, scripts/init-team.py, compose.team.yml and deploy/helm/agentlens/templates/team.yaml for a separate write-only credential and exact POST exceptions. Document OTLP setup, export variables, privacy, retention, source boundaries and migration in README.md, docs/self-hosting.md and docs/releases/v0.3.0.md. Pin 0.3.0 in app manifests, compose.image.yml, chart and scripts/snapshot-tour.py. Keep collector version independent.
- [x] Verify with `uv lock --check`, `docker compose -f docker-compose.yml -f compose.image.yml config --images`, both builds, full pytest, `../../backend/.venv/bin/python frontend/tour/check.py`, `git diff --check`, and gitleaks. Review the combined changes. Commit with `git commit -m 'Prepare AgentLens v0.3.0 native telemetry deployment'`.
- [ ] Fast-forward main, push, verify CI, publish via `gh release create v0.3.0 --target "$(git rev-parse HEAD)" --notes-file docs/releases/v0.3.0.md --title "AgentLens v0.3.0" --latest`. Verify both architectures and archive checksums. Clean up temporary processes and worktree.
