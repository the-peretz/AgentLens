# AgentLens

Explore AI coding sessions in a local dashboard with synthetic data. This demo runs on Docker Compose. It needs no provider accounts, API keys or telemetry services.

## Quickstart

Install Docker with Compose v2, start Docker and run these commands from the repository root.

```sh
docker compose up -d
docker compose ps -a
```

The initial build downloads images and dependencies. The credentials service writes a random PostgreSQL password to a named volume on first use and exits successfully. The API runs migrations and seeds the demo on first initialization. Once the API is healthy, open [AgentLens](http://localhost:3000) and check [service health](http://localhost:3000/health). If startup fails, inspect `docker compose logs api db credentials`. After changing code, rebuild with `docker compose up -d --build`.

The API and dashboard share a loopback port. PostgreSQL has no published port. This unauthenticated demo is for local use only. Personal and Team modes, real data collection, imports and provider actions are unavailable. The dashboard only requests local data.

## Explore the sample

Six fictional sessions start on January 4–7, 2026 UTC. Claude Code and Codex each have two sessions with 100 and 200 input tokens per session respectively. Cursor has two sessions with unavailable counts. Expect **600 known input tokens across four of six sessions**.

Filter by provider or inclusive UTC start dates. Selecting January 5 alone returns one Codex and one Cursor session. Switch Usage to Model or select a session ID to inspect it. Missing counts stay unavailable and contribute nothing to known totals.

## Manage the demo

Repeat the seed safely with `docker compose exec api python app.py seed`. To replace only demo records with the original samples, run `docker compose exec api python app.py reset`. Refresh the dashboard after either command.

`docker compose down` stops the stack and keeps both named volumes. Keep the credentials and database volumes together. **`docker compose down -v` permanently deletes both volumes**, including all stored data and the generated password.

## Development checks

Use Node.js 24 and npm for the frontend. The backend tests require Python 3.12 and a running Docker daemon for a temporary PostgreSQL container.

```sh
docker compose config -q
npm --prefix ./frontend ci
npm --prefix ./frontend test
npm --prefix ./frontend run build

python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt pytest httpx 'testcontainers[postgres]==4.16.0'
(cd backend && ../.venv/bin/python -m pytest -q)
```

## License

[Apache License 2.0](LICENSE)
