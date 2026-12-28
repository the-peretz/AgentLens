# Kubernetes team deployment

This chart installs one web pod with the AgentLens API and OAuth2 Proxy sharing loopback. Only the proxy is exposed through a ClusterIP service on port 4180. The chart uses a Recreate rollout to serialize migrations, which causes downtime on upgrades. It does not create a database, TLS endpoint or public ingress.

1. Supply a built Linux image from your own registry or an accessible AgentLens release. Pin a version or digest. For private images configure `imagePullSecrets` as a list of objects with a `name` field.
2. Provision a dedicated external PostgreSQL database. Back it up before upgrades. Store the SQLAlchemy URL in `DATABASE_URL` using the `postgresql+psycopg://` scheme. URL-encode credentials, require transport encryption and supply your CA configuration.
3. Using your secret manager, provision a Secret named `agentlens-app` with `DATABASE_URL`, `PUBLIC_BASE_URL`, `OIDC_ISSUER_URL`, `OIDC_EMAIL_DOMAIN`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and selected [team settings](../../../docs/self-hosting.md). Put `COOKIE_SECRET` in a separate `agentlens-cookie` Secret. Never commit Secret manifests. The chart forces team mode.
4. Configure your ingress to enforce TLS, remove untrusted identity headers, preserve the host and forward to the release service on port 4180. Limit ingress sources with your cluster policy. Configure the browser callback and optional MCP callback using the external origin.

Choose one [sign-in provider](../../../docs/self-hosting.md#provider-settings). The default `authProvider: oidc` requires the issuer. For `authProvider: google` or `authProvider: github`, omit the issuer and keep the client and domain Secret keys above. GitHub also requires the chart value `githubOrg`. Rotate the cookie secret when switching providers.

Render without contacting Kubernetes from the repository root.

```sh
helm template agentlens deploy/helm/agentlens --set image=example.invalid/agentlens:preview
```

After review, replace the image with a real reference and select the intended namespace.

```sh
helm upgrade --install agentlens deploy/helm/agentlens \
  --namespace agentlens --set-string image="$AGENTLENS_IMAGE" --wait --timeout 5m
```

Enable `rollup.enabled=true` only after migrations finish and Coralogix is configured. The CronJob requires a cluster supporting the timeZone field. Its default schedule runs at 03:00 UTC with a three-day backfill. Avoid duplicate host cron jobs. Restart the deployment after rotating environment-backed secrets.

### Aggregate usage reports

The optional `slackReport` and `emailReport` jobs send CLI activity and spending totals without individual user details. Both default to disabled. Use a current build of the image with the reports module. Add the [destination settings](../../../docs/self-hosting.md#scheduled-aggregate-reports) to the application Secret. Preview with `python -m app.integrations.reports --days 7` in the API container before enabling delivery.

Example values for a weekly email, sent on Mondays at 14:15 UTC, follow below.

```yaml
emailReport:
  enabled: true
  schedule: "15 14 * * 1"
  days: 7
```

Use the same fields under `slackReport` for Slack delivery. Set `enabled` to a YAML boolean without quotes. Choose 1–31 complete UTC days. Disable any equivalent host cron entries before enabling these jobs. Reapplying values with `enabled: false` removes the corresponding schedule.

### Scheduled Slack reports

Both jobs are disabled by default. Configure the [Slack integration](../../../docs/self-hosting.md#slack), add `SLACK_BOT_TOKEN` to the application Secret and review the dry-run output privately before enabling either job. Reports can contain identities and spending data.

| Enable | Schedule in UTC | Report |
| --- | --- | --- |
| `digest.enabled=true` | `digest.schedule` defaults to Mondays at 14:00 | Weekly summary for the enabled database channel. `digest.days` defaults to 7. |
| `seatRevocation.enabled=true` | `seatRevocation.schedule` defaults to daily at 06:00 | Deactivated users who still hold seats. Set `SEAT_REVOCATION_CHANNEL` in the application Secret. |

Use one scheduler per report to avoid duplicate posts. The seat report only sends a notification and leaves seat assignments unchanged.
