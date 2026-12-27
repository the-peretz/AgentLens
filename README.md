<h1 align="center">
  <img src="docs/images/agentlens.svg" width="48" alt=""><br>
  AgentLens
</h1>

<p align="center">
  <strong>Self-hosted AI enablement dashboard for Claude Code and Claude Desktop</strong><br>
  Explore adoption, costs, sessions, skills, MCP health and security across your teams.
</p>

<p align="center">
  <a href="#try-the-demo">Local demo</a> ·
  <a href="docs/self-hosting.md">Team setup</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="docs/self-hosting.md#mcp">MCP server</a> ·
  <a href="LICENSE">Apache 2.0</a>
</p>

[![AgentLens overview showing synthetic usage, costs, API errors, model rankings and skills](docs/images/overview.png)](docs/images/overview.png)

## Personal usage without Docker

Use the [offline importer](collector/) to summarize selected Claude Code or Codex JSONL sessions and Cursor usage CSV files. Generate a private HTML report with Python 3.11 or newer, or open its JSON output under **Activity → Personal usage** in an existing dashboard.

```sh
python3 collector/agentlens.py --claude /path/to/session.jsonl --out agentlens-report.html
```

For [automatic background collection](collector/README.md#automatic-background-collection), select your session folders and schedule an hourly scan. Reports stay on the device by default. Pair a device in **Personal usage** to sync daily totals to your own team account. Cursor requires a refreshed usage CSV.

## Try the demo

Install Docker with Compose 2.20 or later. Run these commands from a terminal.

```sh
git clone https://github.com/the-peretz/AgentLens.git
cd AgentLens
docker compose up -d --build
```

Open [localhost:3000](http://localhost:3000) when the API is ready. The first launch builds the app, migrates PostgreSQL and seeds 30 days of fictional activity. Try filtering by group, opening a skill flow or selecting a user on the Security board.

The demo binds to loopback and shows both administrator and security views. It is read-only, uses simulated live activity and has no sign-in. Keep it local. Use `docker compose logs api` for startup details and `docker compose down` to stop it. To regenerate sample dates, `docker compose down -v` deletes the demo database and credentials before the next startup.

## What you can explore

| Area | Views and actions |
| --- | --- |
| Overview | Filter by date and group, compare daily cost, tokens, API errors and adoption |
| Users and sessions | Explore individual activity, session timelines, models, Desktop usage and exports |
| Skills and subagents | Inspect skill success, duration, tokens, costs and flow graphs. Compare subagents by type and user |
| Repositories and impact | Trace activity across repositories, context files, pull requests, Jira tickets and code changes |
| Findings and Security | Review trends, identity mismatches, tool activity, command families and MCP usage |
| MCP | Inspect server connections, failures and disconnects. Connect an MCP client to 15 analytics tools |
| Administration | Upload membership and spending snapshots, see seat adoption, overlapping seats and extra usage |
| Integrations | Google, GitHub App or OIDC sign-in, SCIM users and groups, Coralogix queries, Slack notifications and browser-assisted imports |

## Screenshots

<details>
<summary>Security posture and identity</summary>

![Security dashboard with simulated activity](docs/images/security.png)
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

## Deployment and community

- [Kubernetes team chart](deploy/helm/agentlens/) for an existing PostgreSQL database and sign-in provider.
- [Container workflow](.github/workflows/container.yml) builds pull request changes and publishes Linux amd64 images to GHCR when a maintainer publishes a versioned GitHub release. Manual runs only build the image.
- [Contribution guide](CONTRIBUTING.md) and [private security reporting](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
