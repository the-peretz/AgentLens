# Host multiple organizations and teams

Use one checkout and one Docker context for all workspaces on a host. Install Python 3 and Docker Compose with support for Compose `include`. Existing single-team installs can keep using `scripts/team` and `team.env`.

## Prepare sign-in and routing

1. Reserve a unique HTTPS hostname and unused loopback port for each team, including any existing single-team installation. For example, route `engineering.example.org` to `http://127.0.0.1:4181` and `sales.example.org` to `http://127.0.0.1:4182`. Cookies are scoped to hosts, so changing only the public port is insufficient.
2. Terminate TLS on the host. Match each hostname exactly, reject unknown hosts, preserve the host header and strip incoming identity headers such as `X-Forwarded-Email` and `X-Auth-Request-Email`. Route all paths through that team's login proxy. Keep the API and database private.
3. Register a separate OAuth client per team, restrict the identity provider's app assignment to that team and require verified email. Register the exact callback, for example `https://engineering.example.org/oauth2/callback`. Use the same origin without a trailing slash in the wizard. For OIDC, have the issuer URL ready. For GitHub, supply the organization slug.

## Create and run

Choose organization and team identifiers of 1–32 lowercase ASCII letters, digits or hyphens, starting with a letter or digit. Run these commands from the checkout root.

```sh
python3 scripts/workspace.py init acme engineering
python3 scripts/workspace.py config acme engineering
python3 scripts/workspace.py up acme engineering
python3 scripts/workspace.py ps acme engineering
python3 scripts/workspace.py list
```

The wizard adds the administrator to the member list. Enter additional members as comma-separated email addresses or leave the prompt blank for admin-only access. Teams may share an email domain. The API and MCP OAuth require explicit membership. To remove access, update the IdP assignment, remove the address from `WORKSPACE_MEMBERS` and any role lists, and rerun `up`. Machine tokens grant separate access and need independent rotation.

The wizard writes `.workspaces/acme/engineering/team.env` with owner-only permissions and refuses to overwrite it. Edit that private file to configure [optional integrations](self-hosting.md) or copy the generated OTLP token directly to this team's collector secret store if enabled. Use separate data sources and credentials for each team. Single-quote values containing spaces, dollar signs, hashes or double quotes. Avoid apostrophes and backslashes. Keep encrypted backups of settings and database data. Avoid raw Compose config output because it includes credentials. The wizard's `config` validates quietly.

`up` builds and starts the project in the background. Sign in at the team's HTTPS address and open **Workspace** to check setup. Repeat with another pair such as `acme sales` or `north engineering`. The launcher validates collisions among files in this checkout. Each pair has its own Compose project, network, login proxy, cookie key, database credentials and PostgreSQL data volume. Docker administrators can access all projects. Keep host and Docker access restricted.

```sh
python3 scripts/workspace.py down acme engineering
```

This stops that project and preserves both volumes. Keep identifiers stable. Reusing a pair on the same Docker host reconnects its existing volumes, even from another checkout.

The wizard stores the public address the way browsers send it, with a lowercase host and without `:443`. Register the callback with that spelling.

## Run jobs and read logs

Use `exec` to run a command in one workspace's API container and `logs` to read its containers' logs. Do not use `scripts/team` for wizard workspaces. It addresses only the single-team installation in `team.env`.

```sh
python3 scripts/workspace.py exec acme engineering python -m app.rollup --backfill 30
python3 scripts/workspace.py logs acme engineering --tail 100 api login
```

`exec` allocates no terminal and returns the command's exit status. It has no time limit. `logs` accepts the arguments of `docker compose logs`, such as `-f`. Treat log output as private.

Wherever the [team guide](self-hosting.md) says `./scripts/team exec -T api`, use `python3 scripts/workspace.py exec ORG TEAM` instead. Workspaces that use Coralogix need a nightly rollup. Without it the historical pages stay empty. Add one line per workspace with `crontab -e`, using a UTC scheduler and your checkout path. The account needs access to Docker and to the settings file.

```cron
0 3 * * * python3 /opt/AgentLens/scripts/workspace.py exec acme engineering python -m app.rollup --backfill 3
```

## Start after a reboot

The containers have no restart policy, so they stay down after the host restarts. Add a boot service. For systemd, save this as `/etc/systemd/system/agentlens-workspaces.service`, adjust the paths and add one `ExecStart` line per workspace.

```ini
[Unit]
Description=AgentLens workspaces
Requires=docker.service
Wants=network-online.target
After=docker.service network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/python3 /opt/AgentLens/scripts/workspace.py up acme engineering
ExecStart=/usr/bin/python3 /opt/AgentLens/scripts/workspace.py up acme sales
Restart=on-failure
RestartSec=30

[Install]
WantedBy=multi-user.target
```

Run `sudo systemctl daemon-reload` and `sudo systemctl enable --now agentlens-workspaces`. The service runs as root unless you set `User=`. Use the Docker context that created the workspaces. `up` builds from the checkout, so a reboot also deploys any changes you have pulled.

The service does not watch running containers. If the API container stops or restarts on its own, the login proxy loses its network and `up` alone does not reconnect it. Run `down` and then `up` for that workspace. Both volumes are preserved.
