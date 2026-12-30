# Run AgentLens for a team

The team stack uses a dedicated PostgreSQL volume, a FastAPI service serving the React frontend, and [OAuth2 Proxy](https://oauth2-proxy.github.io/oauth2-proxy/configuration/overview/) for browser sign-in. The local demo is a separate Compose project. Keep the default project names and keep their volumes separate. Never run the demo against a team database.

For a guided installation or multiple organizations and teams on one host, follow the [workspace wizard](workspaces.md). The single-team instructions below also work for existing deployments.

## Sign-in and deployment

1. Choose an HTTPS origin, for example `https://dashboard.example.org`. Write it with a lowercase host and without `:443`, as browsers send it. Route it through your TLS reverse proxy to `127.0.0.1:4180` on the Docker host. Preserve the original Host, path and query string. Remove client-provided identity headers including `X-Forwarded-Email` and `X-Auth-Request-Email`. Keep FastAPI port 8000 private to the shared API and login network namespace.
2. Choose one provider below and create a confidential application for authorized team users. Register `https://dashboard.example.org/oauth2/callback` for browser login. Restrict app assignments at the IdP.
3. For a new installation, open **Activity → Connections → Team sign-in** on your trusted local demo. Download the generated file, move it to the project root on the host as `team.env`, run `chmod 600 team.env` and remove any extra copies. This file contains plaintext secrets. Alternatively, run `python3 scripts/init-team.py` to create a private team.env and a random cookie secret. Optional flags `--mcp`, `--scim`, `--otlp` and `--ingest` generate separate credentials and enable the requested endpoints. The helper refuses to overwrite an existing file. Enter your provider settings, client credentials, one permitted email domain, and the public HTTPS origin without a trailing slash. Replace every example domain. For manual rotation, generate a new cookie secret with `openssl rand -base64 32 | tr '+/' '-_'`. Keep the file private.
4. Configure the roles and selected integrations below. Start with `./scripts/team up -d --build`. The API applies migrations before serving requests. Check `./scripts/team ps -a` and `./scripts/team logs api login`. Open your HTTPS origin. Recreate both services together after changing identity settings.
5. Back up PostgreSQL and the credentials volume before upgrades. Keep a separate backup of the MCP encryption key. Use `./scripts/team down` to stop without removing volumes. The team stack does not seed demo data.

### Start after a reboot

The containers have no restart policy, so they stay down after the host restarts. Add a boot service. For systemd, save this as `/etc/systemd/system/agentlens-team.service` and adjust the checkout path. [Workspace installations](workspaces.md#start-after-a-reboot) use the wizard instead.

```ini
[Unit]
Description=AgentLens team stack
Requires=docker.service
Wants=network-online.target
After=docker.service network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/opt/AgentLens/scripts/team up -d
Restart=on-failure
RestartSec=30

[Install]
WantedBy=multi-user.target
```

Run `sudo systemctl daemon-reload` and `sudo systemctl enable --now agentlens-team`. The service runs as root unless you set `User=`. If you run the [prebuilt image](#prebuilt-team-image), put that section's full `docker compose` command in `ExecStart`, with absolute file paths.

The service does not watch running containers. If the API container stops or restarts on its own, the login proxy loses its network and `up` alone does not reconnect it. Run `./scripts/team down` and then `./scripts/team up -d`. Both volumes are preserved.

### Provider settings

All providers use the existing `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and `OIDC_EMAIL_DOMAIN` fields. Set one exact organization email domain. Rotate the cookie secret when changing providers so prior sessions expire. Keep existing integration credentials when updating a deployment.

| AUTH_PROVIDER | Setup |
| --- | --- |
| `github` | Set `GITHUB_ORG` to one organization slug. Install the [GitHub App](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app) there with read access to organization members and user email addresses. Use its OAuth client ID and secret. Check [organization access](https://oauth2-proxy.github.io/oauth2-proxy/configuration/providers/github/) and ensure members have a verified primary email in the allowed domain. |
| `google` | Create a [Google OAuth web client](https://oauth2-proxy.github.io/oauth2-proxy/configuration/providers/google/) and restrict its audience to your organization. |
| `oidc` (default) | Set `OIDC_ISSUER_URL` to your HTTPS issuer with discovery and verified email. Use this provider for MCP OAuth. Static MCP credentials work with all three providers. |

Clear the issuer for Google and GitHub. Separate from team login, **Connections** can verify a personal access token through [GitHub's authenticated user endpoint](https://docs.github.com/en/rest/users/users#get-the-authenticated-user). The browser sends it directly to GitHub and displays the login for this page only. Enter credentials only on a deployment you control.

### Device uploads

[Schedule the collector](../collector/README.md#automatic-background-collection) and pair under **Personal usage**. The proxy passes only POST requests on `/api/collector/snapshot` to the device handler without a browser session. Preserve Authorization and exclude credentials and request bodies from ingress logs. Each account has five numbered device slots. Existing pairings and saved reports move to Device 1 on upgrade, and clients that omit the slot continue to use Device 1. Select a different slot on each machine. Each token is valid for 90 days and can only replace that device's snapshot. AgentLens stores a hash of the token.

Use the device selector to load one report at a time. Keeping reports separate avoids counting a session twice when two machines share files. Revoking a device removes only that pairing and its snapshot. Revoke the old slot before reusing it for another machine. Expired devices are rejected and removed on the next collector status read. Database backups may retain older snapshots. These personal reports remain separate from fleet analytics.

Back up the database before upgrading. Rolling back the device migration is blocked while slots 2–5 contain pairings. Save any reports you need before revoking those slots.

## Server-side retention

Set `RETENTION_DAYS` in `team.env` or in the Helm application Secret. New installations can also set it in **Connections → Team sign-in** before downloading the file. The default `0` disables history cleanup. Choose 1–3650 UTC calendar days including today. For example, `30` retains today and the previous 29 days.

**Back up PostgreSQL before reducing the window.** Apply the configuration to the API and rollup jobs. The team API permanently deletes older data on startup and at midnight UTC. Failure rolls back the cleanup and triggers another attempt in one hour. Increasing the window cannot recover deleted data.

- Daily aggregates, dated session activity, model usage, organization switches and rollup logs use the event date. Session summaries use end time or start time when available. Pull requests use creation time.
- Membership and spending uploads use upload time. The latest membership upload of each team is kept however old it is, because it is the live roster, including its names and addresses. Budget snapshots use capture time. Personal reports are trimmed by UTC date during upload, read and cleanup. Device expiry still applies independently.
- Historical backfills are capped to the window. Current directory records, SCIM accounts, settings, authentication records and undated session summaries are outside this policy. Configure upstream telemetry, live queries, backups, logs and local reports separately. The demo ignores this setting.

## Prebuilt team image

Load or pull the [release image](../README.md#run-the-published-container), then run `docker compose --env-file team.env -f compose.team.yml -f compose.image.yml up -d --no-build` from the matching source release. Use the [current override](../compose.image.yml) to let Docker select the native CPU architecture. Keep the same file arguments for later Compose commands.

### Roles and security

Browser users can see fleet analytics. A group filter changes the displayed scope and does not restrict authorization. Give access only to people permitted to view the underlying activity.

- `ADMIN_EMAILS` grants cost data and the seat and budget administration pages.
- `SECURITY_EMAILS` independently grants Security and its API. Set both lists for a person who needs both roles. Empty lists grant neither.
- `SECURITY_INTERNAL_DOMAINS`, `SECURITY_INTERNAL_GITHUB_OWNERS`, `SECURITY_ALLOWED_EXTERNAL_EMAILS` and `SECURITY_KNOWN_ORG_IDS` define the organization's boundaries for posture findings. Use comma-separated values.
- The static MCP credential carries administrative data access, including scoped ad hoc DataPrime queries. Protect it as a privileged secret. It does not grant the browser Security role.
- Use separate random values for MCP, SCIM, OTLP and ingest. Generate each independently with `openssl rand -hex 32`. Enable only the endpoints you need.

### Security event history

Users listed in `SECURITY_EMAILS` can open **Security** and browse the retained events across the organization, newest first, 100 per page, optionally filtered by action. Admin access alone does not grant this permission. The list is independent of the date and group filters. Search the current page by actor, action or HTTP status. For example, search for `403` to review requests refused by application permissions.

The application records requests to pair or revoke a collector, upload seats or spending data, change SCIM users or groups, and export dashboard data through the API. Events contain a timestamp, a trusted account email or service category, a predefined action and an HTTP status. An upload preview can return a successful status without committing data. Collector snapshots and client-side CSV downloads are outside this log.

The event history excludes request bodies, query strings, credentials and raw exception text. It contains account identifiers and follows `RETENTION_DAYS`. With the default zero, records remain in PostgreSQL until removed. The page size does not limit storage. Read-only demo actions do not create records.

Requests from a signed-in account or with a valid token are recorded one by one, including refused ones. Refused requests without either are counted instead: one record per action, status and hour, with the time of the first request and an actor such as `ingest (unverified x42)`.

This is a best-effort request history. Requests rejected by the sign-in or origin boundary are outside its scope. An audit database failure is logged separately and does not roll back the action. Use your identity provider and proxy logs for sign-in events, and monitor application logs for failed audit writes.

### SCIM

Set `SCIM_ENABLED=true` and `SCIM_BEARER_TOKEN`. Configure the IdP provisioning app with base URL `https://dashboard.example.org/scim/v2` and bearer authentication. The service implements ServiceProviderConfig and user and group listing, creation, retrieval, replacement, patching and deletion. Sync users before group membership. Match user email addresses to the telemetry identities. Deactivation changes directory data. Control browser access through IdP assignments.

`active` accepts JSON booleans and the text `true` or `false` in any case. `userName` and `displayName` must be text. For these three, a one-entry list such as `[{"value": "..."}]` is read as the string inside it. Group PATCH follows RFC 7644: `replace` sets the whole member list, `remove` on `members` without a filter or value empties the group, and group reads support `excludedAttributes=members`. Operations the service cannot apply return a SCIM 400 error, attributes it does not store are accepted and skipped, and a second group with an existing name returns 409.

## MCP

The **MCP Health** page reads connection telemetry. The **MCP server** exposes AgentLens data to clients. They can be used independently.

Set `MCP_ENABLED=true` and `MCP_BEARER_TOKEN`. Configure a client for Streamable HTTP at `https://dashboard.example.org/mcp` using an Authorization bearer header. The dashboard route is `/mcp-health`.

For individual OAuth sign-in, keep the static token configured and enable `MCP_OAUTH_ENABLED=true`. Register a second redirect URI ending in `/oauth/callback` on the same IdP client. Set `MCP_OAUTH_ENCRYPTION_KEY` to a fresh URL-safe base64 encoding of 32 random bytes. Use a separate key from the cookie secret. The provider must support RS256 ID tokens, verified email claims, PKCE and offline access. Client registration accepts loopback redirect URIs. Preserve the discovery, register, authorize, token, callback and revoke routes in the reverse proxy. Do not cache responses on these paths.

**Upgrading:** AgentLens now uses `PUBLIC_BASE_URL` in the spelling browsers send: a lowercase host, no `:443` and compressed IPv6. A host with non-ASCII characters is refused, so use its `xn--` form. If your value had capitals or `:443` and MCP OAuth is on, change it to the normalised spelling and check the callback registered at the identity provider.

| Tool group | Names |
| --- | --- |
| Activity | `query_usage`, `get_user_activity`, `list_sessions`, `get_findings` |
| Engineering | `top_skills`, `top_repos`, `get_subagents`, `list_pull_requests`, `list_tickets`, `get_ticket` |
| Administration | `seat_adoption`, `multi_seat_report`, `extra_usage_report`, `extra_usage_months`, `run_dataprime_query` |

## Data and scheduled jobs

[Send native Claude Code or Agent SDK telemetry](native-telemetry.md) to the optional OTLP/HTTP receiver for organization-wide activity. You can run it alongside your existing SIEM. The two sources stay separate. Native observations follow the configured UTC retention window.

For detailed historical views, AgentLens queries existing Coralogix data. It does not install hooks on employee devices. Set `CORALOGIX_QUERY_URL` for your region and supply a read-only `CORALOGIX_API_KEY` restricted to the intended dataset. Configure `CLAUDE_APPLICATION` for spans and `COWORK_APPLICATION` for Desktop logs. The [Claude Code queries](../backend/app/coralogix/queries.py), [Desktop queries](../backend/app/coralogix/cowork_queries.py) and [subagent queries](../backend/app/coralogix/subagent_queries.py) define the required fields. Session, skill, tool, repository and MCP events require matching producer instrumentation. See [available analytics](#available-analytics) for how AgentLens handles missing signals.

For a wizard workspace, [run the commands below through `workspace.py`](workspaces.md#run-jobs-and-read-logs).

```sh
./scripts/team exec -T api python -m app.rollup --backfill 30
./scripts/team exec -T api python -m app.rollup --backfill 3 --retry-failed
```

Use the [sample crontab](../scripts/jobs.crontab) for nightly rollups. Adjust the checkout path and use a UTC scheduler. Rollup scheduling is separate from the opt-in report scheduler. Today, recent sessions, span timelines and skill flows query the telemetry service directly. Historical views read PostgreSQL. Dashboard pages send at most 28 telemetry queries a minute, below the 30 direct queries Coralogix allows, and report live data as unavailable rather than have a query wait more than 20 seconds in total for a free slot or a provider retry. Nightly rollups keep a two-second pause between queries; running one while people browse shares the same provider limit. A skill flow for more than 100 turns samples 100 of them and is marked as partial. It takes at most 7 queries, set aside before the first is sent, so a flow that does not fit in the minute uses none of the limit. The server keeps at most 100 cached answers. Configure `JIRA_BASE_URL` and comma-separated `JIRA_PROJECT_KEYS` to link ticket keys.

### Rollup safeguards

Rollups work on completed UTC days, so `--date` refuses today and later dates. Only one rollup runs at a time: a second command exits with status 1 without doing anything, so run it again when the first finishes. A nightly run that meets a long manual backfill is skipped this way, and the next `--backfill 3` picks up its day.

- **Stored days are kept when telemetry returns nothing.** The telemetry service can retain less history than PostgreSQL. A job whose answer is empty while rows are stored for that day leaves them in place, also under `--force` and `--only`, and the command exits with status 1 naming the job. It is recorded as failed unless an earlier run of it had completed; that record stays, so coverage does not drop. The organization usage and account switch jobs merge Claude Code and Desktop telemetry, and keep the stored day in the same way when either source returns nothing although that day has stored usage from it. If the day really holds nothing, repeat the command with `--allow-empty`, together with `--date` and `--only` to limit what it can delete. Deleted rows cannot be recovered. An answer that is smaller but not empty still replaces the stored rows.
- **Partial answers fail the job.** A job fails when the service returns any limit warning, such as a result or scan limit, or as many rows as the 50,000-row query limit. The check for sessions from earlier days that are still open is skipped on a limit warning, without failing the job.
- **`--retry-failed`** runs only the jobs recorded as failed, each on the day it failed.

Sessions resumed on later days add up their prompts, tool calls and API errors per day. Days rolled up before this was introduced have no per-day counts, and their sessions keep the stored totals. To fill them in for days the telemetry service still holds, run `python -m app.rollup --backfill 30 --only session_breakdown`, with the range matched to its retention. Days it no longer holds are reported as failed and stay unchanged.

### Available analytics

On team deployments, AgentLens uses retained PostgreSQL records to decide which dashboard sections to show. It does not inspect your SIEM schema or send extra queries to your SIEM for this check. The check applies across the deployment, independent of the selected dates and group. A supported feature may still have no activity in a particular period.

- Skills, Desktop, subagents, PRs and MCP Health appear after the corresponding records arrive. Tickets require a recognized key on a PR or session branch. The MCP server works independently of MCP Health.
- Overview hides unsupported sections even in saved views. The rollups store some missing numeric fields as zero. Overview requires a positive retained value for session counts, input and output tokens, API errors and admin billing. An all-zero history can therefore hide a metric until a nonzero event arrives.
- Connections, personal reports, seat and usage imports, operational status and the security audit log remain accessible under their existing permissions. The synthetic demos show the full sample feature set.

CSV files downloaded from the dashboard, including requests with `measured_only=true`, put an apostrophe before text whose first non-space character is `=`, `+`, `-` or `@` (or a full-width form of these), and before text that starts with a tab or a line break, so a spreadsheet shows it as text. Numbers are unchanged. API exports without `measured_only=true`, and all JSON exports, keep exact values for scripts. Import those as data, not as formulas, before opening them in a spreadsheet.

Dashboard downloads request measured columns where supported. Existing export API clients keep the default schema unless they supply `measured_only=true`. Role restrictions apply in both cases. The source for an optional value matters. For example, user-level cost totals alone cannot demonstrate the session-level cost behind a pull request.

After new native telemetry, a backfill or retention cleanup, allow up to a minute for the server cache to expire, then reload. Active tabs also check every five minutes. These display choices do not change API permissions.

### Data freshness and budget alerts

Admins can check organization-wide totals in **Overview**. Changing the group or reporting range leaves this panel on the current UTC month. It refreshes every five minutes while the page is open. Use **Refresh data** to check after a backfill.

- **CLI history** shows the last date successfully processed by the daily users job. Coverage counts successful dates from the first of the month through yesterday UTC. A successful job can still return zero rows. Missing dates can reflect a new installation, retention, or a job still waiting to run. Check the nightly schedule and failed jobs before relying on a partial total.
- **Paired devices** counts unexpired pairings. Recent means a retained report was uploaded in the last 24 hours. A stale upload can indicate an idle laptop or a missed schedule. A pairing without a retained report may be new or its data may have expired. These counts exclude offline-only collectors. The monitoring endpoint returns no device identities or report contents.
- **Monthly CLI budget** compares recorded Claude Code usage cost through yesterday UTC against a USD limit. Today's live numbers, Desktop, subscriptions, extra usage reports and personal device uploads are excluded. On the first day of the month there are no complete days yet. Missing history can understate spend.

Organization-wide cost totals (this panel, Overview, the trend, budget alerts, scheduled reports and the Slack digest) include usage that arrived without a user address, such as a CI job using an API key. For each day they take the larger of the per-model and per-user daily totals. Per-user views and totals filtered by group cannot include that usage, so they can add up to less.

For new deployments set the limit under **Connections → Team sign-in** before exporting the private configuration. For an existing deployment edit only this setting in `team.env` and apply the updated configuration with `./scripts/team up -d --build`. For example, a monthly limit of $1,000 shows an in-app warning at $800 and a reached alert at $1,000.

```dotenv
MONTHLY_CLI_BUDGET_USD=1000
```

The default of zero disables budget alerts. Once an admin saves the **Workspace** form with **CLI rollups** as the spend source, the budget saved there replaces this setting on Overview, even if it is zero. Change it on that page from then on. A budget never stops usage. Automatic delivery requires separate opt-in.

## Workspace automation

![Workspace dashboard with simulated data and delivery status](images/workspace.png)

Sign in as a workspace admin. Check the last successful import and the source of missing measurements before choosing a budget. A seven-day diagnostic view helps distinguish an inactive sender from a rejected batch. A configured destination alone cannot confirm that the provider accepts deliveries.

The diagnostic window covers the current UTC date and six preceding dates, shortened by retention. It starts recording authenticated OTLP attempts when you upgrade. Check the proxy logs for failures that happen before the receiver, such as missing authorization or oversized HTTP bodies. The latest receipt can be a replay. Fresh means the receiver stored a new observation within 24 hours. A delayed export can include older events, so compare event dates on **Telemetry Coverage**. Missing fields reflect the selected window and exporter capabilities. An explicit measured zero counts as present.

Choose one source for automation. Use CLI rollups for historical user totals, native logs for API events, or native metrics for delta counters. Sending one request through multiple exporters can produce several observations, so AgentLens keeps the sources separate. Reports cover completed UTC dates. Older CLI rows default to zero when cost is absent, so a date needs a positive amount and a completed rollup to count toward CLI cost coverage. Native measurements preserve explicit zero. A short retention window or delayed rollup can understate monthly spend. Schedule delivery after collection finishes.

Set delivery credentials on the server and restart the API before enabling a channel. For Slack set `SLACK_BOT_TOKEN` and `REPORT_SLACK_CHANNEL` to a bot token and a channel ID accessible to that bot. For email set `REPORT_EMAIL_FROM`, `REPORT_EMAIL_TO`, `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_PORT` for implicit TLS (default 465). Use a destination approved to receive aggregate usage and cost information. Review the preview and enable each desired channel. Leave equivalent cron jobs and Helm report jobs disabled to avoid duplicate messages.

### Delivery behavior

The API checks saved preferences every five minutes. Keep it running throughout your selected UTC hour. Daily reports cover yesterday. Weekly reports cover the seven completed dates ending yesterday. Select a weekday and hour in UTC. A missed delivery hour is skipped. Saving during the scheduled hour can trigger delivery on the next check.

Budget checks run independently of the report schedule. Saving a workspace budget for CLI rollups overrides the environment limit on Overview. Choosing a native source leaves the separate CLI panel on its environment setting. The standalone report command continues using the environment setting. On the first UTC date of a new month, the scheduler checks the closing month for final-day spending. Data arriving later can miss this alert.

Use **Pause all delivery** to disable every saved email and Slack toggle even if the preview fails. This discards unsaved changes and leaves the saved budget and schedule in place. Attempts already in progress can finish.

The Workspace page shows up to 20 recent delivery attempts. Enabled automation removes attempts older than 90 days. These records hold the channel, period, kind, status and attempt time. No message body or destination address is saved in the history.

The database records a delivery claim before contacting the provider. Each channel gets one attempt per daily or weekly period and one per monthly alert level. Failed deliveries are visible to admins. A crash during delivery can leave an attempt pending. Check the destination before sending anything manually. The scheduler avoids automatic retries because delivery may have succeeded before an acknowledgment was lost.

## Dashboard views

Open **Overview → Customize** to rearrange sections or hide the ones you rarely use. Save a named view to return to a layout, date range and group. Saved dates are fixed. If a group is unavailable when you apply the view, the dashboard shows all groups and displays a notice. **Reset layout** restores the default order and visibility. Saved views belong to your account in the current browser profile. Clearing site data removes them. With storage blocked, changes last until you leave Overview. Anyone with access to that profile can inspect view names and filter values, so keep sensitive information out of names.

## Pull request search

Choose a period and open **Pull requests**. Search for a title, repository, author email, GitHub login, ticket key or PR number such as `#42`. With more than 500 PRs, AgentLens searches the selected period on the server. Use **Next results** to see the next 25 matches. Column sorting applies to the current server page. Search terms may appear in reverse proxy query logs. The summary always describes the full period.

## PR return scenarios

In **Impact**, admins can enter estimated minutes saved per PR and an hourly value in USD. Both inputs stay in the page. The selected period determines the number of PRs Claude opened and the cost of their associated sessions. A session linked to several PRs contributes its cost once. The calculation uses the full summary, regardless of which search results are visible.

For example, 10 PRs at 15 minutes saved each and $80 per hour imply $200 of time value. With $100 of recorded PR session cost, that gives $100 net value and 100% estimated return. Breaking even requires 7.5 minutes saved per PR. The return percentage is undefined at zero cost. A scenario requires at least one linked session. Incomplete session coverage can understate cost and inflate estimated returns.

Treat this as a scenario. AgentLens does not measure time saved. Include review and rework in your own estimate. Other AI usage, subscriptions and overhead are outside the calculation.

### Seats and extra usage

Admins can import CSV files in the dashboard. For automated imports, set `INGEST_BEARER_TOKEN` and build the extension for your own origin.

```sh
python3 tools/claude-sync-extension/configure.py https://dashboard.example.org
```

Load the generated `tools/claude-sync-extension/dist` folder as an unpacked Chrome extension. In an authorized Claude admin session, map organizations in its options and set the upload token. For each organization, pick a suggested dashboard name or type a new one. A new installation has no suggestions yet. Use the same names for later manual imports. The extension reads Claude admin exports and sends them to the configured origin. It stores the token in local extension storage. The write-only endpoints are POST requests to `/api/ingest/seats`, `/api/ingest/extra-usage` and `/api/ingest/budget`. If using session-based uploads instead, set `EXTENSION_ID` to allow the exact extension origin and sign in to the dashboard as an admin. Browser cookie policies can restrict this flow.

**Extra Usage** lists a calendar month only when a report covers exactly that month. Dashboard imports and the extension send 30, 60 or 90-day reports, so they can add only April, June, September and November, from a 30-day report uploaded on the month's last day (UTC). The other months are missing from the month picker, the monthly chart and the MCP `extra_usage_months` tool, even with a daily sync. A month synced on its last day is marked provisional.

### Scheduled aggregate reports

Preview a report in the team API container before configuring delivery. The command reads the team database. Keep the preview private because it includes usage and spending.

```sh
./scripts/team exec -T api python -m app.integrations.reports --days 7
```

The report covers the last 1–31 complete UTC days. The default window is seven days ending yesterday. It includes active CLI users as a count, sessions, total tokens including cache reads and writes, cost and how many days were processed. A separate budget summary always uses the current UTC month through yesterday and flags partial spending when the monthly coverage is incomplete. A short retention window or a failed job can leave these figures incomplete. The aggregate report excludes individual names and email addresses, device reports, and session content.

Choose a private destination and set the corresponding variables in `team.env` or the Helm application Secret. Use only destinations authorized to receive organization-wide cost data.

| Channel | Settings |
| --- | --- |
| Slack | Set `SLACK_BOT_TOKEN` and `REPORT_SLACK_CHANNEL` to the bot token and private channel ID. Use a channel ID starting with C or G and invite the bot to that channel. |
| Email | Set `SMTP_HOST`, `SMTP_PORT` (default 465), `SMTP_USER`, `SMTP_PASSWORD`, `REPORT_EMAIL_FROM` and `REPORT_EMAIL_TO`. Use an authenticated SMTP server with implicit TLS and one mailbox or distribution list as the recipient. Use bare email addresses without display names. |

Apply configuration changes to the running deployment. For Compose, run `./scripts/team up -d --build`. Delivery requires both `--send` and a channel. The following commands each send one real message.

```sh
./scripts/team exec -T api python -m app.integrations.reports --days 7 --channel slack --send
./scripts/team exec -T api python -m app.integrations.reports --days 7 --channel email --send
```

Enable only the channels you need in [the sample crontab](../scripts/jobs.crontab) or the [Helm chart](../deploy/helm/agentlens/README.md). The examples run on Mondays at 15:00 UTC for Slack and 15:05 UTC for email. Each channel runs separately. Choose one scheduler per channel, use UTC and allow time for the nightly data jobs to finish. Delivery is off by default. Check the exit status and destination before retrying a job to avoid sending duplicates.

### Slack

Set `SLACK_BOT_TOKEN` and invite the bot to the selected private channel. The weekly digest and rollup failure alerts read the enabled `slack_digest_config` row. Create one in an empty configuration using your channel ID.

```sql
INSERT INTO slack_digest_config (channel, cron, enabled, sections)
VALUES ('YOUR_CHANNEL_ID', '0 14 * * 1', true, '{}');
```

The weekly digest compares the last seven completed UTC days with the seven before them. Today is left out.

The second-seat report gives no removal verdict until the stored usage history covers `MULTI_SEAT_IDLE_DAYS`. With retention on, set `RETENTION_DAYS` higher than that value (at least one day more), or second seats are never marked for removal.

The **New** mark and the weekly digest compare with an earlier day, and that comparison does not require the full history. A short retention window therefore does not announce the same seats again. Seats that already qualify when the history first becomes long enough are listed in the report but not announced as new.

Set `SEAT_REVOCATION_CHANNEL` for the separate daily seat report. Preview messages with `./scripts/team exec -T api python -m app.integrations.slack --dry-run` and `./scripts/team exec -T api python -m app.integrations.slack.seat_revocation --dry-run` before scheduling delivery. Scheduled messages can contain user identities and financial details.

## Deployment status

The demo is packaged for local use. The team stack needs your own TLS endpoint, IdP and telemetry setup. Live identity, provisioning, client authorization, external data feeds and scheduled delivery have not been validated against a tenant in this release. Confirm access with separate member, admin and security accounts before connecting production data.
