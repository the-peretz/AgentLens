# Contributing to AgentLens

Fork the repository, create a focused branch from main and open a pull request. Explain the user-facing change, affected deployment modes and the checks you ran. Include synthetic screenshots for visible changes.

## Where to work

- `frontend/src` contains the React dashboard and typed API clients. Use the existing theme tokens and shared controls.
- `backend/app` contains FastAPI, integrations and analytics. Keep identity checks on the server. Preserve separate administrator and security permissions.
- `backend/alembic/versions` holds database migrations. Add a new revision for schema changes and describe rollback implications.
- `collector` contains the offline Python importer. Keep its default output free of raw content and identifying labels.
- `deploy/helm/agentlens` and the Compose files describe the team runtime. Keep FastAPI private behind the identity proxy.

## Review checklist

1. Use fictional records and example.org addresses. Exclude customer data, raw JSONL, exports, credentials and local configuration.
2. Update the relevant guide and document any new privileges, secrets or network destinations.
3. Check the staged diff with `git diff --cached --check`. For frontend changes, install the locked dependencies with `npm --prefix frontend ci` and run `npm --prefix frontend run typecheck`. Use a disposable database when exercising migrations.
4. For Kubernetes changes, render the templates locally with `helm template agentlens deploy/helm/agentlens --set image=example.invalid/agentlens:preview`. Do not include rendered secrets in a pull request.

Report sensitive issues through [the security policy](SECURITY.md). Contributions are distributed under the [Apache License 2.0](LICENSE).
