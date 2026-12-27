# Security policy

Use [GitHub private vulnerability reporting](https://github.com/the-peretz/AgentLens/security/advisories/new) for suspected security issues. Include the affected revision, deployment mode, expected access boundary, observed behavior and a minimal reproduction with fictional data. Keep confidential material out of public issues.

Do not include tokens, cookies, private URLs, source transcripts, identity exports or customer data. If a credential was exposed, revoke it at its issuer and replace it in affected deployments.

## Scope

Reports for the current main branch are welcome. No long-term support branches or guaranteed response times have been established.

## Operator checklist

- Keep the synthetic demo on loopback. Use a separate database for team access.
- Terminate TLS at a trusted edge, remove incoming identity headers, and route dashboard traffic only to the login proxy. Limit request rates at the edge, particularly on public OAuth and provisioning endpoints.
- Restrict IdP assignments and grant administration and security access independently. Group filters are not authorization boundaries.
- Give each credential a single purpose. Treat the static MCP token as privileged. Give the telemetry API key read-only access to the intended dataset.
- Restrict access to database backups, logs and report files. Define retention and deletion procedures for each data store. The local report window does not expire team records.
- Review [deployment settings](docs/self-hosting.md) before connecting production identities or telemetry. A successful build alone does not establish production readiness.
