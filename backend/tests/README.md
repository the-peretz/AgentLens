# Dashboard and API tests

Run these commands from the project root with Docker running, Node.js 24, Python 3.12 and uv available.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
cd backend
uv sync --locked --python 3.12
uv run --locked playwright install --only-shell chromium
uv run --locked python -m pytest -q
```

On Linux, add `--with-deps` to the Playwright installation command if the host lacks browser libraries. For a Docker Desktop context using a non-default local socket, set `DOCKER_HOST="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"` for the pytest command.

Run only the API and database checks with `uv run --locked python -m pytest -q tests/test_backend.py`. This subset needs neither a frontend build nor a browser installation.

The tests create disposable PostgreSQL 16 instances with Testcontainers and apply Alembic migrations. They ignore local app settings and never need a team database or credentials. Chromium loads the built frontend through the FastAPI test client. The browser fixture rejects external requests and unexpected writes. Setup form tests use fictional values and remove downloaded files.

## Release checks

To exercise full-period PR search and browser-local dashboard views, run `uv run --locked python -m pytest -q -k 'pull_request or dashboard_view'` from `backend` after building the app. The search fixture includes 505 PRs on one day plus a PR outside that day. Browser checks cover failed-page recovery, restoring filters, viewer isolation, cross-tab edits and blocked storage.

For the synthetic demo, run these from the project root after installing the same dependencies.

```sh
npm --prefix frontend run build:tour
cd backend
uv run --locked python ../frontend/tour/check.py
```

The demo check serves the static files inside Chromium's request handler. It needs no API, database or listening port.

## Native telemetry

From `backend`, run `uv run --locked python -m pytest -q tests/test_otlp.py tests/test_coverage.py tests/test_native_dashboard.py` after building the frontend. These tests submit synthetic OTLP requests to a team configuration through FastAPI TestClient. They check retries, authentication, privacy, deletion, role filtering, date boundaries and the resulting Overview and Telemetry Coverage pages. No live Claude account or SIEM is required.

To regenerate the documentation screenshot from those fixtures, run `CAPTURE_COVERAGE=1 uv run --locked python -m pytest -q tests/test_native_dashboard.py`.

## Workspace administration

The full suite uses the local Compose plugin to render isolated projects from synthetic settings. It starts no team deployments. The migration check rolls an isolated PostgreSQL database back to v0.3.0 and verifies that a measured zero survives the upgrade, downgrade and second upgrade. Browser checks require a current production frontend build. The automation tests substitute delivery transports. Never provide production email or Slack credentials for testing.
