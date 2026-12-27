# AgentLens open-source migration design

December 27, 2026 · Approved for local implementation

AgentLens lets developers and teams run AI coding analytics on their own infrastructure. A fork should work without access to the original organization, its network, cloud accounts or telemetry vendors.

## Repository boundary

Start a fresh Git history in the selected destination. Keep the source checkout read-only. Never import its Git metadata, remotes, deployment automation, internal documentation, cloud configuration, local settings, real telemetry or fixtures. Review reusable components individually for redistribution rights, provenance, embedded identities and dependencies before transfer. Reimplement any component that lacks clearance. Use fictional examples throughout.

The planned license is [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0). Confirm release rights, attribution, dependency licenses, any required notices and name availability before publication. The design authorizes local work only. Publishing, configuring a remote and sending telemetry are separate actions.

## First implementation plan and acceptance criteria

The first plan covers one working path from synthetic events to a dashboard on a fresh checkout. It establishes the interface for all three providers. Real adapters, team security and sensitive data each require their own subsequent design and tests before the first public release.

1. Build the React frontend and FastAPI service from local sources with Docker Compose. Serve both through the same origin at http://localhost:3000 on loopback. Keep PostgreSQL internal, persist it in a named volume and generate local credentials on initial setup. Run migrations before marking the API ready. Show a clear startup error on migration failure.
2. Offer Demo on first launch. During this milestone mark Personal and Team as unavailable. Demo loads deterministic fictional sessions for Claude Code, Codex and Cursor into an isolated demo dataset. A local seed command uses the same validation and storage service as future ingestion. No public write endpoint, provider credentials, collector installation or outbound telemetry is needed.
3. Show session counts, usage by provider and model, a daily trend and session detail. Filter by UTC date range and provider. Label synthetic data on every screen. Disable provider-dependent actions and render empty, partial and failed reads distinctly. Reset only the demo dataset.
4. Verify with a fresh clone and `docker compose up -d`. Test health, repeat seeding, restart persistence, reset and isolation. Seed two sessions per provider with one session-start event each. Give the first two providers 100 and 200 input tokens per session respectively and omit tokens for the third. Expect six sessions, 600 known input tokens with partial coverage and unavailable tokens for the third provider. Repeat ingestion must leave these totals unchanged. Test malformed rows, conflicting IDs and dates crossing UTC midnight. Document the quickstart and teardown.

## Data contract

Use the same versioned event schema for synthetic seeds, automatic collection and manual imports. Version 1 requires a provider identifier, stable source event ID, opaque session ID, UTC timestamp and event type. Support session start, usage, tool activity and session end. Optional fields include model, token deltas by category, duration, tool category and provider-reported cost with currency. For the first plan accept only allowlisted metadata. Reject unknown fields and versions. Sensitive content uses a separate policy-controlled path later.

Derive installation and actor scope from enrollment or the local import context. Deduplicate on installation, actor, provider and source event ID. Derive missing IDs deterministically from stable source coordinates shared by live and file adapters. Ignore identical retries and reject conflicting duplicates. Convert cumulative counts to deltas before aggregation. Count distinct scoped sessions, sum only observed deltas and display missing values as unavailable. Keep estimated costs separate from reported amounts and identify the pricing version. Never combine currencies.

PostgreSQL stores normalized events. Start with queries over these rows. Introduce daily summaries when needed, with replay tests against the same event set. Reuse eligible analytics and findings logic behind this interface. Replace direct vendor queries in live views with local reads. Coralogix can be an optional integration later.

## Public release requirements beyond the first plan

### Collection

Provide a user-installed background collector and an explicit file import command with preview. Both use the same provider parsers and privacy filters. Each provider must support real automatic ingestion and manual replay of a documented local format, including collector exports. Distinguish native history import from replay of events collected after installation. Validate native history support separately before advertising it.

Evaluate [Claude Code hooks](https://code.claude.com/docs/en/hooks), [Codex hooks](https://developers.openai.com/codex/hooks/) and [Cursor hooks](https://cursor.com/docs/agent/hooks) against pinned client versions. These are candidate sources. Verify actual event fields, permissions and plan restrictions with consented tests for each client. Publish a capability matrix covering sessions, tokens, models, costs, skills, tools, MCP and content. Require session activity from each provider. Hide unsupported metrics and document gaps.

Apply policy before buffering. Send batches only to the configured installation. Require TLS off loopback. Bound the local queue, retry transient errors with backoff, display dropped counts and pause on revoked credentials. Report invalid input by row and reason without logging payloads. Provide pause, uninstall and credential revocation instructions.

### Deployment and identity

One installation serves one personal workspace or one team. Demo stays separate. Personal mode allows local access only, validates host and origin and protects mutations against cross-site requests. Team setup requires a one-time owner bootstrap secret and authentication before data access. Expose team deployments through a documented TLS reverse proxy. Never trust arbitrary forwarded identity headers.

Support local passwords, Google, GitHub and generic OIDC. Require explicit account linking and invitation-based team membership. Issue scoped, revocable tokens for collectors and automation. Enforce authorization in the API, including exports and detail views.

| Role | Default access |
| --- | --- |
| Owner | Manage installation, policies, roles and membership |
| Admin | Manage collectors, members and operational settings |
| Analyst | Read team aggregate analytics |
| Member | Read own analytics |

Owners and admins also see team aggregates and their own analytics. Grant identifiable cross-user analytics and sensitive content access separately. No role automatically grants access to another person's prompts.

### Privacy

Default to minimal usage metadata. Require separate opt-ins for repository identifiers, paths, prompts, responses and detailed tool activity. Team policy sets a ceiling. Require affirmative local consent for sensitive categories and show exactly what will leave the machine. When policy cannot be verified, suspend sensitive collection. Never intentionally collect credentials or entire source trees. Explain that opted-in text can contain code and that redaction is imperfect.

Filter secrets locally before storage or transmission and validate again on the server. Exclude raw payloads from logs, errors and analytics exports. Store sensitive records separately with encryption at rest, audited access and mandatory finite retention configured before enabling capture. Support deletion and expiry. On withdrawal stop capture and discard queued content. Test with synthetic secret markers, denied access, expired records and revoked consent.

## Release checks

Keep the frontend, backend, collector and optional integrations independently testable. Provide Docker Compose first, with Helm as a later deployment option. Document setup, upgrades, backup and restore, supported versions, privacy controls, contribution guidelines and security reporting. Configure fresh CI for tests, builds, license checks and scans for secrets and internal identifiers.

Before release, verify all three modes from a clean fork, all sign-in methods, role boundaries, real provider collection plus replay without double counting, and operation without any original infrastructure. Verify no demo records enter real analytics. Recheck the complete new history and distribution artifacts for private material before publishing.
