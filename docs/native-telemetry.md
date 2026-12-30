# Receive native Claude telemetry

Use this setup for a self-hosted **team deployment** of AgentLens v0.3.0 or newer. Claude Code can send OTLP over HTTP directly. The Claude Agent SDK uses the same exporters through the Claude Code process it launches. If your organization already forwards events to a SIEM, add AgentLens as another destination on the existing collector to keep the original feed running.

## Configure the receiver

1. Back up PostgreSQL and the credentials volume before upgrading. The API runs `alembic upgrade head` on startup. This release adds a table for native observations. The existing Coralogix tables remain independent.
2. For a new Compose installation run `python3 scripts/init-team.py --otlp`, then complete [team sign-in](self-hosting.md#sign-in-and-deployment). For an existing team, add a fresh random `OTLP_BEARER_TOKEN` to the protected `team.env` file. Use a secret manager or `openssl rand -hex 32` and keep the file mode at 600. Use a distinct token for each integration. For Helm, set this key in the application Secret referenced by `appSecret`.
3. Set a [retention period](self-hosting.md#server-side-retention) appropriate for your deployment. The default of zero disables scheduled cleanup. Recreate the Compose API and login proxy together with `./scripts/team up -d --build`, or upgrade the Helm deployment and restart its pods after changing Secrets.
4. Route HTTPS to the login proxy. Preserve the Authorization header on OTLP POST requests and exclude headers and bodies from access logs. Keep the backend port private. The receiver is disabled when the token is empty. The local demo rejects writes.

## Send from Claude Code or the Agent SDK

Supply the write-only token through your secret manager as `AGENTLENS_OTLP_TOKEN` in the sender's environment. Do not source the server's team.env on a client. Use the HTTPS origin of your own deployment. Start with logs and delta metrics.

```sh
export CLAUDE_CODE_ENABLE_TELEMETRY=1
export OTEL_LOGS_EXPORTER=otlp
export OTEL_METRICS_EXPORTER=otlp
export OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=delta
export OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
export OTEL_EXPORTER_OTLP_ENDPOINT=https://dashboard.example.org/api/ingest/otlp
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Bearer ${AGENTLENS_OTLP_TOKEN:?Set the sender token}"
```

For optional beta traces, also set the following before starting a new Claude process.

```sh
export CLAUDE_CODE_ENHANCED_TELEMETRY_BETA=1
export OTEL_TRACES_EXPORTER=otlp
```

Apply these variables only to the intended process. The SDK inherits its environment by default. If you pass a TypeScript `options.env`, preserve the necessary inherited variables. Avoid the console exporter because the SDK uses stdout for communication. See [Agent SDK observability](https://code.claude.com/docs/en/agent-sdk/observability) and the [Claude Code monitoring reference](https://code.claude.com/docs/en/monitoring-usage).

The generic endpoint is a base URL. Each HTTP exporter appends its own suffix. If you already set signal-specific endpoints, update those to the complete URLs or remove the overrides. AgentLens accepts OTLP/HTTP protobuf and JSON. Use a collector to bridge OTLP/gRPC.

| Signal | POST path | What to check |
| --- | --- | --- |
| Logs | `/api/ingest/otlp/v1/logs` | API requests and errors, tool activity and MCP connection events |
| Metrics | `/api/ingest/otlp/v1/metrics` | Delta counters for usage and engineering activity |
| Traces | `/api/ingest/otlp/v1/traces` | Recognized beta interaction, model and tool spans |

## Forward from a collector

Add an [OTLP HTTP exporter](https://github.com/open-telemetry/opentelemetry-collector/blob/main/exporter/otlphttpexporter/README.md) to your existing OpenTelemetry Collector configuration. Append its name to the exporters in each applicable pipeline. Keep your current SIEM exporter on those pipelines. Give the collector its own protected environment variable and forward only the intended Claude streams.

```yaml
exporters:
  otlp_http/agentlens:
    endpoint: https://dashboard.example.org/api/ingest/otlp
    headers:
      Authorization: "Bearer ${env:AGENTLENS_OTLP_TOKEN}"
    compression: none
```

## Batch limits and retries

The receiver accepts uncompressed and gzip requests. Keep each request within 2,000 log records, metric data points or spans and the configured body limit (5 MiB by default) before and after compression. Split larger batches at the collector. Use delta sums for metrics. Cumulative sums would count the same activity on each export.

The receiver skips `claude_code.active_time.total`, which AgentLens does not use, without counting it as rejected. While the database is unavailable the receiver answers 503 with `Retry-After`, so OTLP exporters retry the batch for as long as their retry settings allow.

Records need a valid event timestamp within the retention window and no more than five minutes ahead of server time. A successful HTTP response may include an OTLP partial-success count for expired, unsupported or invalid records. Inspect that count at the sender. Identical records with the same resource and instrumentation scope are deduplicated on retry. Separate senders with identical payloads should supply distinct resource attributes.

## Verify the data

Run a normal Claude task, allow the exporter to flush, then open **Telemetry Coverage** in AgentLens and choose a date range including today. Confirm that each enabled signal arrived. Counts are cached for up to a minute, so wait that long before using **Refresh data** again. Latest activity shows the most recent retained event, while the counts and measurements use the selected UTC dates.

![Example coverage for a team sending all three signals](images/telemetry-coverage.png)

In this synthetic example, logs and metrics both report 1,236 input tokens. Adding them would double-count usage. The three pull requests are a metric total. No individual changes were sent.

**Overview → Customize** lets you move or hide native activity. This section is organization-wide even when you choose a group. Admins can see reported costs. The security role controls security decisions and permission changes. A restricted record does not contribute to another viewer's count or latest activity.

The receiver does not retroactively import a SIEM's existing history. Existing historical backfills still use the [Coralogix queries](self-hosting.md#data-and-scheduled-jobs).

- **No activity**. Check the export variables on the Claude process, its endpoint overrides, the date range and proxy routing. Claude can continue working after an export failure. For temporary troubleshooting use `CLAUDE_CODE_OTEL_DIAG_STDERR=1` and review the sender's diagnostics privately.
- **401 or 503**. Check the separate receiver token, the Authorization header and whether the receiver is enabled. Browser login and CSV upload tokens cannot submit OTLP.
- **Some features missing**. A pull request counter provides a count. It carries no searchable PR title, URL or ticket association. Detailed PR and ticket views need corresponding records from the existing integration. Seat management and extra usage rely on separate imports.
- **Different counts between sources**. Logs, metrics and traces can describe the same activity. Review each independently. A dropped batch or sampling can change the reported totals.

## Which features can I use?

AgentLens accepts selected Claude measurements. Use **Telemetry Coverage** to inspect what arrived. A supported record without a particular numeric field contributes no value to that field. For example, a request can be counted even if it has no token counts. Request duration uses only timed requests.

| Dashboard question | Native signal | Additional data for drill-downs |
| --- | --- | --- |
| How much did Claude use? | `api_request` events, `llm_request` spans, token and cost delta sums | Custom user and model rollups for individual users and model history |
| How many sessions were active? | Distinct hashed `session.id` values per signal or a session counter | Session summaries and timeline spans for the Sessions page |
| Were skills and subagents used? | Skill activation and subagent completion events, Skill and Agent tool calls | Instrumented skill and subagent rollups for name, flow and per-user details |
| Did MCP connections fail? | Connection events with connected, failed or disconnected status | MCP server and user rollups for named server health |
| Were actions rejected? | Tool decisions, permission changes and safety events for security viewers | Security inventory rollups for per-user investigation |
| How many PRs and commits were created? | Delta counters for PRs, commits and lines added or removed | PR records for search, ticket keys for Tickets and attributed session usage for return estimates |

A skill activation and a Skill tool invocation can describe the same work. Likewise, a subagent call and a completion are different stages. Keep these measures separate. The receiver discards unsupported events, arbitrary dimensions and span trees. Use your existing observability backend when you need raw traces.

## Privacy and attribution

Keep prompt logging, tool details, tool content and raw API body export disabled. No such content is required. The receiver uses an allowlist of structural measurements. It does not archive submitted payloads. Session identifiers are hashed for correlation. Treat those hashes as pseudonymous data. Rotate the write-only token if a sender loses access and consider a trusted collector to keep the receiver token off individual devices.

In a shared Agent SDK service, credential identity can belong to the service. Native activity is organization-wide. AgentLens does not infer a person's identity or team from the SDK credential. The current receiver does not use custom end-user attributes for user attribution.
