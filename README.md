<h1 align="center">
  <img src="docs/images/agentlens.svg" width="48" alt=""><br>
  AgentLens
</h1>

<p align="center">
  <strong>Self-hosted AI enablement dashboard for Claude Code and Claude Desktop</strong><br>
  Explore adoption, costs, sessions, skills, MCP health and security across your teams.
</p>

<p align="center">
  <a href="https://the-peretz.github.io/AgentLens/">Interactive demo</a> ·
  <a href="https://the-peretz.github.io/AgentLens/walkthrough.mp4">Watch the 27-second tour</a> ·
  <a href="https://pypi.org/project/agentlens-collector/">Collector on PyPI</a> ·
  <a href="#try-the-demo">Local demo</a> ·
  <a href="docs/self-hosting.md">Team setup</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="docs/self-hosting.md#mcp">MCP server</a> ·
  <a href="LICENSE">Apache 2.0</a>
</p>

[![AgentLens overview showing synthetic usage, costs, API errors, model rankings and skills](docs/images/overview.png)](docs/images/overview.png)

[Explore the public dashboard](https://the-peretz.github.io/AgentLens/) with 30 days of fictional data. Check [Security](https://the-peretz.github.io/AgentLens/#/security) and [Seat Adoption](https://the-peretz.github.io/AgentLens/#/seats), review [engineering impact](https://the-peretz.github.io/AgentLens/#/impact), or open a [pull request](https://the-peretz.github.io/AgentLens/#/pull-requests) to trace its cost, author, repository, ticket and sessions. The tour runs entirely in your browser. Use the local demo for Connections and private configuration.

## Set up an organization or team

Run the [workspace wizard](docs/workspaces.md) from a checkout with Python 3 and Docker Compose. Each organization and team gets its own sign-in address, credentials, PostgreSQL storage and dashboard. Existing single-team installations can keep using `scripts/team`.

```sh
python3 scripts/workspace.py init acme engineering
```

After sign-in, admins can check which telemetry arrived, diagnose incomplete exports and choose one source for monthly cost alerts. Preview daily or weekly reports before enabling email or Slack in [Workspace](docs/self-hosting.md#workspace-automation).

[![Workspace setup, diagnostics and delivery preview using synthetic team data](docs/images/workspace.png)](docs/workspaces.md)

## Personal usage without Docker

Use the [offline importer](collector/) to summarize selected Claude Code or Codex JSONL sessions and Cursor usage CSV files. Generate a private HTML report with Python 3.11 or newer, or open its JSON output under **Activity → Personal usage** in an existing dashboard.

```sh
python -m pip install agentlens-collector
agentlens-collector --claude /path/to/session.jsonl --out agentlens-report.html
```

Run these commands in a virtual environment and replace the example path with your own session file. The [collector guide](collector/README.md) also covers direct use without installation.

For [automatic background collection](collector/README.md#automatic-background-collection) on macOS or Linux, open **Activity → Personal usage → Collector setup**. Choose your sources, then copy the install, configure and run commands into your terminal. Adjust the example paths before running configure. It replaces earlier settings.

Open `~/.config/agentlens/report.json` on the same page to view your results. Reports stay on the device by default. For team sync, choose a separate [device slot](docs/self-hosting.md#device-uploads) for each of up to five machines and pair it before copying the configure command. Enter the token only at the terminal prompt. You can schedule hourly scans with cron. Cursor requires a refreshed usage CSV.

<details>
<summary>Preview collector setup</summary>

![Personal usage setup with copyable commands for Claude Code, Codex and Cursor](docs/images/collector-setup.png)

![Device 2 selected with its own fictional daily report](docs/images/device-reports.png)
</details>

## Try the demo

Install Docker with Compose 2.20 or later. Run these commands from a terminal.

```sh
git clone https://github.com/the-peretz/AgentLens.git
cd AgentLens
docker compose up -d --build
```

Open [localhost:3000](http://localhost:3000) when the API is ready. The first launch builds the app, migrates PostgreSQL and seeds 30 days of fictional activity. Try filtering by group, opening a skill flow or selecting a user on the Security board.

The demo binds to loopback and shows both administrator and security views. It is read-only, uses simulated live activity and has no sign-in. Keep it local. Use `docker compose logs api` for startup details and `docker compose down` to stop it. To regenerate sample dates, `docker compose down -v` deletes the demo database and credentials before the next startup.

### Run the published container

Run these commands from the repository root with the [current Compose override](compose.image.yml). Docker selects Linux ARM64 on Apple Silicon and Linux amd64 on Intel and AMD systems. Use the Compose files from the same release as the image. For team upgrades, read the [migration notes](docs/releases/v0.2.0.md#upgrading) first.

```sh
docker pull ghcr.io/the-peretz/agentlens:v0.4.0
docker compose -f docker-compose.yml -f compose.image.yml up -d --no-build
```

For offline image loading, download the archive and matching checksum from the [release assets](https://github.com/the-peretz/AgentLens/releases/tag/v0.4.0). Use `arm64` for Apple Silicon or `amd64` for Intel and AMD. Compose still needs the PostgreSQL and Python images.

```sh
arch=arm64
archive="agentlens-v0.4.0-linux-$arch.tar.gz"
shasum -a 256 -c "$archive.sha256" && docker load -i "$archive"
docker compose -f docker-compose.yml -f compose.image.yml up -d --no-build --pull missing
```

## Native OpenTelemetry

[Connect Claude Code or the Agent SDK](docs/native-telemetry.md) using the official OTLP/HTTP exporters. Send logs, delta metrics and optional beta traces directly or through a collector. Open **Telemetry Coverage** to see which signals arrived and which features need additional data. The receiver is opt-in and the local demo stays read-only.

![Telemetry Coverage in a team deployment with synthetic logs, metrics and traces](docs/images/telemetry-coverage.png)

## What you can explore

The demo shows the full set of example analytics. On a team deployment, [available analytics](docs/self-hosting.md#available-analytics) follow the telemetry your team has collected. Setup, imports and audit history remain available according to your role.

| Area | Views and actions |
| --- | --- |
| [Overview](docs/self-hosting.md#dashboard-views) | Rearrange or hide sections, save layouts with date and group filters, and compare cost, tokens, errors and adoption |
| [Admin monitoring](docs/self-hosting.md#data-freshness-and-budget-alerts) | Check daily data coverage, paired device uploads and monthly CLI spending alerts |
| [PR return scenarios](docs/self-hosting.md#pr-return-scenarios) | Explore break-even minutes per PR and estimated return using your own assumptions in [Impact](https://the-peretz.github.io/AgentLens/#/impact) |
| Users and sessions | Explore individual activity, session timelines, models, Desktop usage and exports |
| Skills and subagents | Inspect skill success, duration, tokens, costs and flow graphs. Compare subagents by type and user |
| Repositories and impact | Search the entire selected period by PR number, title, repository, author or ticket and trace the sessions behind each change |
| Findings and Security | Review identity mismatches, tool and MCP activity, and [recent security events](docs/self-hosting.md#security-event-history) |
| MCP | Inspect server connections, failures and disconnects. Connect an MCP client to 15 analytics tools |
| Administration | Upload membership and spending snapshots, see seat adoption, overlapping seats and extra usage |
| [Scheduled reports](docs/self-hosting.md#scheduled-aggregate-reports) | Preview CLI usage and spending totals, then schedule delivery to Slack or email with cron or Helm |
| Integrations | Google, GitHub App or OIDC sign-in, SCIM users and groups, Coralogix queries, Slack notifications and browser-assisted imports |

## Screenshots

### Admin monitoring and PR return scenarios

[Overview](https://the-peretz.github.io/AgentLens/) shows collector activity, CLI history coverage and monthly budget alerts. The public demo uses fictional device counts and an $800 budget.

![Overview showing CLI data coverage, collector activity and a budget warning](docs/images/operations.png)

Choose **Overview → Customize** to reorder sections and save a view with the selected dates and group. Views stay in your browser.

![Overview customization with a saved Product team review](docs/images/dashboard-views.png)

In [Impact](https://the-peretz.github.io/AgentLens/#/impact), try entering 5 minutes saved per PR and $75 per hour. The estimate uses your assumptions and the cost of distinct sessions linked to PRs.

![Interactive return estimate for 101 sample PRs](docs/images/pr-return.png)

### Connections

Choose a sign-in provider, register the callback URL and set a retention window in **Activity → Connections**. Both examples use fictional accounts.

| GitHub App · Dark mode | Google · Light mode |
| --- | --- |
| [![GitHub organization and OAuth client setup](docs/images/connections-github.png)](docs/images/connections-github.png) | [![Google OAuth client and retention settings](docs/images/connections-google.png)](docs/images/connections-google.png) |

<details>
<summary>Security posture and identity</summary>

![Security dashboard with simulated activity](docs/images/security.png)

Open [Security](https://the-peretz.github.io/AgentLens/#/security) and search recent events for `401` to find a rejected import in the fictional activity.

![Security event history with account, action and HTTP status](docs/images/audit-log.png)
</details>

<details>
<summary>Skill adoption and performance</summary>

![Skills, success rates, duration and token usage](docs/images/skills.png)
</details>

<details>
<summary>MCP Health</summary>

![MCP server connections, failures, disconnects and latency](docs/images/mcp-health.png)
</details>

## Self-host for a team

In your own local demo, open **Activity → Connections** to enter your GitHub App, Google or OIDC client details and download a private Compose configuration. A personal GitHub token can verify your GitHub profile in the same screen. Team access always uses the configured provider.

Follow the [deployment guide](docs/self-hosting.md) to configure the separate [team stack](compose.team.yml). It uses your identity provider and your own telemetry source. Review the access rules and validate integrations in your environment before onboarding users. The demo needs no provider accounts.

The [three-provider example](examples/multiprovider/) remains available separately. Its Codex and Cursor sessions are synthetic. Fleet analytics in the full application uses the Claude telemetry schema.

Set [server-side retention](docs/self-hosting.md#server-side-retention) in Connections or through `RETENTION_DAYS`. Automatic deletion is off by default.

## Tests and security checks

The [dashboard test suite](backend/tests/README.md) exercises PostgreSQL migrations, sign-in boundaries, device pairing, retention and browser interactions. The [public tour](frontend/tour/README.md) has its own browser check. [Security CI](.github/workflows/security.yml) checks secret history, dependencies and source code. Scheduled and manual scans also inspect the published amd64 and ARM64 images.

## Deployment and community

- [Kubernetes team chart](deploy/helm/agentlens/) for an existing PostgreSQL database and sign-in provider.
- [Container workflow](.github/workflows/container.yml) builds pull request changes and publishes native Linux amd64 and ARM64 images to GHCR on a versioned GitHub release. Each release includes per-platform archives and checksums. A manual run without a tag builds only. To complete a partial release, run the workflow from main with its published `release_tag`.
- [Contribution guide](CONTRIBUTING.md) and [private security reporting](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
