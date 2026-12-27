<h1 align="center">
  <img src="docs/images/agentlens.svg" width="48" alt=""><br>
  AgentLens
</h1>

<p align="center">
  <strong>A self-hosted dashboard for AI coding sessions</strong><br>
  Compare Claude Code, Codex and Cursor usage with six synthetic sessions.
</p>

<p align="center">
  <a href="#quickstart">Run locally</a> ·
  <a href="docs/images/mobile.png">Mobile preview</a> ·
  <a href="https://github.com/the-peretz/AgentLens/fork">Fork on GitHub</a> ·
  <a href="LICENSE">Apache 2.0</a>
</p>

[![AgentLens dashboard showing daily sessions, usage by provider and session history. Four of six sessions report a total of 600 input tokens.](docs/images/dashboard.png)](docs/images/dashboard.png)

## Explore the dashboard

- **Compare usage.** Switch between provider and model to see session counts and known input tokens.
- **Check coverage.** The two sample Cursor sessions have no token counts. AgentLens marks them as unavailable and shows how many sessions contribute to the total.
- **Inspect a session.** Filter to January 5, 2026 UTC and select `codex-1` to see its model, start time and input tokens.

<details>
<summary>See the dashboard on mobile</summary>
<p align="center">
  <img src="docs/images/mobile.png" width="320" alt="Mobile layout with filters, daily activity, provider totals and session history stacked vertically">
</p>
</details>

## Quickstart

Run the demo with Docker Compose v2. No provider accounts or API keys are required.

```sh
git clone https://github.com/the-peretz/AgentLens.git
cd AgentLens
docker compose up -d
```

Open [AgentLens](http://localhost:3000) once the [API is healthy](http://localhost:3000/health). The first build downloads dependencies and loads the sample data.

> **Local demo only.** This version has no sign-in and binds to the loopback interface. Keep it off public networks. Personal and Team modes, real data collection and imports are unavailable.

## Manage the demo

Run `docker compose ps -a` to check startup. The credentials service generates a PostgreSQL password on first use and then exits successfully. The database has no published port. If startup fails, inspect `docker compose logs api db credentials`. After changing code, rebuild with `docker compose up -d --build`.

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
