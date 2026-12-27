# Guided Collector Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let developers generate a report from the published package directly from Personal usage instructions.

**Architecture:** Keep pairing state, errors and the one-time token in CollectorPanel. A separate setup view receives only the team origin or a blocked state and constructs commands from fixed choices.

**Tech Stack:** React, TypeScript, Tailwind, pytest and Playwright.

---

### Task 1: Guide local installation and optional team sync

**Files**
- Create `frontend/src/components/CollectorSetup.tsx` for source choice and copy feedback.
- Modify `frontend/src/components/CollectorPanel.tsx` inside the setup disclosure and `frontend/src/pages/Personal.tsx` local JSON instructions.
- Test in `backend/tests/test_dashboard.py` with the existing page fixture.

- [x] Add tests with the following core interaction. Check every source, empty selection, clipboard success and denial, and stub /api/me and /api/collector* in additional team cases for HTTPS pairing and HTTP blocking. Hold the initial status and pair requests with Playwright routes, simulate failed status, and assert that neither configuration nor its copy button exists during these states, even if a previous device was unpaired. Assert a fictional token is visible only in the separate input and absent from clipboard text.

```python
page.goto("http://localhost/personal")
page.get_by_text("Collector setup", exact=True).click()
page.get_by_role("checkbox", name="Codex", exact=True).check()
expect(page.locator("pre").filter(has_text=" configure ")).to_contain_text('--codex "$HOME/.codex/sessions"')
```

- [x] Build with `npm --prefix frontend run build`, then in backend run `uv run --locked python -m pytest tests/test_dashboard.py -k collector_setup -q`. Expect the new controls to be missing.
- [x] Render labelled checkboxes initially unchecked. Derive configuration with the following logic. Pass null for viewer loading, pending team status, any busy operation, failed team status or paired HTTP, an empty string for local, and window.location.origin for paired HTTPS. Explain blocked states. Keep the token outside all command blocks. Show a Cursor path reminder and a warning that configure replaces settings.

```tsx
const sources = [
  ["Claude Code", '--claude "$HOME/.claude/projects"'],
  ["Codex", '--codex "$HOME/.codex/sessions"'],
  ["Cursor", '--cursor "$HOME/Downloads/cursor-usage.csv"'],
] as const;
const flags = sources.filter(([label]) => selected.includes(label)).map(([, flag]) => flag);
const configure = origin === null || !flags.length ? null :
  ["agentlens-background configure", ...flags, ...(origin ? ["--team '" + origin.replaceAll("'", "'\\''") + "'"] : [])].join(" ");
```

- [x] Show `python -m pip install agentlens-collector` in an active Python 3.11+ virtual environment. Show `agentlens-background run` alongside valid configuration. Use a reusable command row keyed by command, with labelled copy buttons, `await navigator.clipboard.writeText(command)` in try/catch and accessible success/manual copy messages. Keep commands selectable. Explain `~/.config/agentlens/report.json`, hourly cron via absolute executable path, and use `agentlens-collector --json` in Personal.
- [x] Rebuild and rerun the targeted tests expecting green, then run the full backend suite. Verify checkout instructions are gone and no network requests are added. Commit with `git add frontend/src/components/Collector{Panel,Setup}.tsx frontend/src/pages/Personal.tsx backend/tests/test_dashboard.py && git commit -m "Guide personal collector setup from PyPI"`.
