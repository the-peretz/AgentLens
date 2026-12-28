# Admin Monitoring and ROI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show admins current CLI data coverage, collector health, monthly budget alerts and an interactive PR return estimate.

**Architecture:** An admin endpoint reads existing PostgreSQL aggregates for completed UTC dates. Overview consumes it independently of group and range. Impact reuses the existing full-range PR summary without sending user assumptions anywhere.

**Tech Stack:** FastAPI, SQLAlchemy, React Query, TypeScript, Playwright and pytest.

---

### Task 1: Admin monitoring API

**Files**
- Create `backend/app/services/operations.py` and modify `backend/app/api/overview.py`.
- Modify `backend/app/config.py`, `compose.team.yml`, `.env.example`.
- Test in `backend/tests/test_backend.py`.

- [ ] Add tests using existing database and client fixtures. Verify 403 for members and success for admins. Use fixed UTC now, independent test rows and rollback for boundary checks, including missing days, failed jobs, first of month, stale and expired devices, no identities and disabled budget.
- [ ] Run `cd backend && uv run --locked python -m pytest tests/test_backend.py -k operations -q` and observe missing endpoint/service.
- [ ] Add finite nonnegative MONTHLY_CLI_BUDGET_USD setting default 0 (off) to Settings, example and team API environment. Implement GET /api/overview/operations guarded by Depends(require_admin), with db dependency and UTC clock passed to service. Return this exact shape.

```python
today = now.date()
start = today.replace(day=1)
expected = today.day - 1
amount = round(spend, 2)
level = ("off" if not limit else "reached" if amount >= limit else
         "warning" if amount >= limit * 0.8 else "normal")
return dict(as_of=now.isoformat(), last_rollup=last, completed_days=completed,
            expected_days=expected, failed_days=failed, collectors=dict(
                recent=recent, stale=stale, waiting=waiting),
            budget=dict(spent_usd=amount, limit_usd=limit, state=level))
```

- [ ] Use aggregate SQL only. Sum DailyUserStats.cost_usd on [start,today), regardless of coverage. Count completed and failed RollupRun dates for job users in that window, plus max successful date before today across history. Count unexpired CollectorDevice rows with updated_at null (waiting), at or after now minus 24h (recent), or earlier (stale). Never load reports, emails, tokens or error text. Compare cents without binary threshold drift, test exactly 80% and 100%.
- [ ] Rerun backend tests expecting green. Commit only named files with `git commit -m "Expose aggregate admin freshness and monthly CLI budget status"` after staging.

### Task 2: Overview monitoring and Impact scenario

**Files**
- Add `frontend/src/components/OperationsPanel.tsx`, `frontend/src/components/PrReturn.tsx`. Edit `frontend/src/api/hooks.ts`, `frontend/src/api/types.ts`, `frontend/src/pages/Overview.tsx`, `frontend/src/pages/Impact.tsx`, `frontend/src/pages/Connections.tsx`.
- Edit `frontend/tour/offline.ts`, `frontend/tour/check.py`, `backend/tests/test_dashboard.py`.

- [ ] First write browser tests for admin monitoring, budget warning/reached, partial data, disabled configuration, member exclusion (no operations request), budget setting in private export, and PR scenarios. Use 10 PRs, $100 cost, 15 minutes saved per PR and $80/hour for $200 value, $100 net, 100% ROI, 7.5 minutes break-even. Include zero/invalid inputs and zero cost. Run `npm --prefix frontend run build` then `cd backend && uv run --locked python -m pytest tests/test_dashboard.py -k 'operations or roi' -q` expecting missing controls.
- [ ] Add typed useOperations in hooks with five-minute refetch, rendered only inside an admin-only Overview panel after the Today row. Show last successful CLI date, paired collector counts with 24h definition, missing or failed day warnings and current UTC month through yesterday coverage. Handle first day, failures, no data and partial spending explicitly. Label organization-wide scope. Show configured USD amount, usage, remaining/overage, progress and prominent in-app warnings at 80% and 100%. Provide configuration guidance when off. Add optional nonnegative budget setting to Connections private export.
- [ ] Mount PrReturn for admins next to ClaudePrsImpactCard in Impact. Use summary.prs and summary.cost_usd (distinct session spend). Render clearly labelled numeric fields with no assumed savings. Keep inputs only in React state, blank/negative/nonfinite rejected, hourly value positive. For valid cost and positive PR count implement

```tsx
const value = prs * minutes / 60 * hourly;
const net = value - cost;
const roi = cost > 0 ? net / cost * 100 : null;
const breakEven = cost / prs / hourly * 60;
```

- [ ] Suppress invalid results and label this as a scenario excluding non-PR costs, subscriptions and overhead. For the public tour derive a synthetic operations response from sample.date and the 30-day snapshot current month cost trend with a fictional budget and aggregate device counts. Test both views in tour check without any network requests.
- [ ] Run `npm --prefix frontend run build`, `npm --prefix frontend run build:tour`, targeted pytest as above and `backend/.venv/bin/python frontend/tour/check.py` sequentially. Expect green and commit named files with `git commit -m "Show admin budget alerts, freshness and PR return scenarios"`.

### Integration
- [ ] Update `README.md` and `docs/self-hosting.md` with scope, thresholds, UTC coverage, limitations and local assumptions. Run full `cd backend && uv run --locked python -m pytest -q` and check the deployed tour with `backend/.venv/bin/python frontend/tour/check.py https://the-peretz.github.io/AgentLens/`.
