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
