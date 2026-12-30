import { useTelemetry } from "../lib/telemetry";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { ApiError } from "../api/client";
import {
  useSecurityBoard,
  useSecurityIdentity,
  useSecurityInventory,
  useSecurityUser,
} from "../api/hooks";
import type {
  SecurityIdentityResponse,
  SecurityInventoryRow,
} from "../api/types";
import { AuditLog } from "../components/AuditLog";
import { PostureBoard } from "../components/security/PostureBoard";
import { GroupFilter } from "../components/GroupFilter";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";

const MAX_FAMILY_COLUMNS = 6;

const GAP_REJECTS =
  "Desktop only. CLI rejections arrive with tool-content collection.";
const GAP_PROD =
  "Partial: only commands that start with a prod-named variable.";
const GAP_FAMILIES =
  "Watch-listed commands only; everything else is counted as other.";

function num(n: number) {
  return <span className="tabular-nums">{n.toLocaleString()}</span>;
}

function inventoryColumns(families: string[]): Column<SecurityInventoryRow>[] {
  return [
    {
      key: "email",
      header: "User",
      width: "minmax(220px, 1.6fr)",
      render: (row) => (
        <span className="truncate font-mono text-[12px]">{row.email}</span>
      ),
    },
    {
      key: "mcp_servers",
      header: "MCP srv",
      width: "80px",
      align: "right",
      sortValue: (row) => row.mcp_servers,
      render: (row) => num(row.mcp_servers),
    },
    {
      key: "tools",
      header: "Tools",
      width: "70px",
      align: "right",
      sortValue: (row) => row.tools,
      render: (row) => num(row.tools),
    },
    ...families
      .slice(0, MAX_FAMILY_COLUMNS)
      .map((family): Column<SecurityInventoryRow> => ({
        key: `family:${family}`,
        header: family,
        width: "80px",
        align: "right",
        sortValue: (row) => row.families[family] ?? 0,
        render: (row) => num(row.families[family] ?? 0),
      })),
    {
      key: "watchlist_calls",
      header: "Watch-listed",
      width: "100px",
      align: "right",
      sortValue: (row) => row.watchlist_calls,
      render: (row) => num(row.watchlist_calls),
    },
    {
      key: "prod_hint_calls",
      header: "prod hint (partial until tool content ships)",
      width: "150px",
      align: "right",
      sortValue: (row) => row.prod_hint_calls,
      render: (row) => num(row.prod_hint_calls),
    },
    {
      key: "rejects",
      header: "Rej",
      width: "60px",
      align: "right",
      sortValue: (row) => row.rejects,
      render: (row) => num(row.rejects),
    },
    {
      key: "hook_blocks",
      header: "Hook",
      width: "60px",
      align: "right",
      sortValue: (row) => row.hook_blocks,
      render: (row) => num(row.hook_blocks),
    },
  ];
}

function Detail({
  email,
  search,
  range,
}: {
  email: string;
  search: string;
  range?: { from: string; to: string };
}) {
  const pageRange = useDateRange();
  const detail = useSecurityUser(email, range ?? pageRange, true);
  const sessionsParams = new URLSearchParams(search);
  sessionsParams.set("user", email);
  const sessionsSearch = `?${sessionsParams.toString()}`;
  const links = (
    <div className="flex gap-4 text-[12px]">
      <Link
        to={{ pathname: `/users/${encodeURIComponent(email)}`, search }}
        className="text-accent hover:underline"
      >
        User page
      </Link>
      <Link
        to={{ pathname: "/sessions", search: sessionsSearch }}
        className="text-accent hover:underline"
      >
        Sessions
      </Link>
    </div>
  );
  let body;
  if (detail.isError) body = <ErrorState label="Couldn't load user detail" />;
  else if (!detail.data) body = <TableSkeleton rows={2} />;
  else {
    const d = detail.data;
    body = (
      <div className="grid gap-4 text-[12px] md:grid-cols-2">
        <section aria-label="MCP servers">
          <h4 className="mb-1 font-semibold text-primary">MCP servers</h4>
          <ul className="flex flex-col gap-0.5">
            {d.mcp_servers.map((s) => (
              <li key={`${s.client}:${s.server_name}`}>
                <span className="font-mono">{s.server_name}</span>{" "}
                <span className="text-faint">
                  {s.client} · {s.connections} connections · {s.failures}{" "}
                  failures
                </span>
                {s.server_name.startsWith("third-party:") && (
                  <span className="ml-1 text-faint">
                    (unnamed Desktop plugin)
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
        <section aria-label="Tools">
          <h4 className="mb-1 font-semibold text-primary">Tools</h4>
          <ul className="flex flex-col gap-0.5">
            {d.tools.map((t) => (
              <li key={`${t.client}:${t.mcp_server_name}:${t.tool_name}`}>
                <span className="font-mono">{t.tool_name}</span>{" "}
                <span className="text-faint">
                  {t.client} · {t.calls} calls · {t.rejects} rejected
                </span>
              </li>
            ))}
          </ul>
        </section>
        <section aria-label="Command families">
          <h4 className="mb-1 font-semibold text-primary">Command families</h4>
          <ul className="flex flex-col gap-0.5">
            {d.families.map((f) => (
              <li key={f.family}>
                <span className="font-mono">{f.family}</span>{" "}
                <span className="text-faint">
                  {f.calls} calls · {f.prod_hint_calls} prod hint · at least{" "}
                  {f.sessions} sessions
                </span>
              </li>
            ))}
          </ul>
        </section>
        <section aria-label="Hooks">
          <h4 className="mb-1 font-semibold text-primary">Hooks</h4>
          <ul className="flex flex-col gap-0.5">
            {d.hooks.map((h) => (
              <li key={`${h.hook_name}:${h.managed_only}`}>
                <span className="font-mono">{h.hook_name}</span>{" "}
                <span className="text-faint">
                  {h.executions} runs · {h.blocking_errors} blocking
                  {h.managed_only ? " · managed" : ""}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3 border-b border-hairline bg-card-alt px-4 py-3">
      {body}
      {links}
    </div>
  );
}

function BlockedActions({ rows }: { rows: SecurityInventoryRow[] }) {
  const blocked = rows.filter((r) => r.rejects + r.hook_blocks > 0);
  return (
    <section aria-label="Blocked actions">
      <Card title="Blocked actions">
        {blocked.length === 0 ? (
          <EmptyState label="No rejected tool calls or blocking hooks in range" />
        ) : (
          <ul className="flex flex-col gap-1 text-[12.5px]">
            {blocked.map((r) => (
              <li key={r.email} className="flex items-center gap-2">
                <span className="font-mono">{r.email}</span>
                <Badge tone="danger">{r.rejects} rejected</Badge>
                <Badge tone="warning">{r.hook_blocks} hook blocks</Badge>
              </li>
            ))}
          </ul>
        )}
        <p className="text-[11.5px] text-faint">{GAP_REJECTS}</p>
      </Card>
    </section>
  );
}

function day(iso: string) {
  return iso.slice(0, 10);
}

function IdentityPanel({ data }: { data: SecurityIdentityResponse }) {
  return (
    <section aria-label="Identity mismatches">
      <Card
        title="Identity mismatches"
        actions={
          <span className="text-[11px] text-faint">all teams, all time</span>
        }
      >
        <div className="flex flex-col gap-4 text-[12.5px]">
          <div>
            <h4 className="mb-1 font-semibold text-primary">
              Deactivated, still holds a seat
            </h4>
            {data.holds_seat.length === 0 ? (
              <span className="text-faint">None</span>
            ) : (
              <ul className="flex flex-col gap-0.5">
                {data.holds_seat.map((r) => (
                  <li key={r.email}>
                    <span className="font-mono">{r.email}</span>{" "}
                    <span className="text-faint">
                      {r.deactivated_at
                        ? `deactivated ${day(r.deactivated_at)}`
                        : "deactivation date unknown"}
                      {r.teams.length > 0 ? ` · ${r.teams.join(", ")}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h4 className="mb-1 font-semibold text-primary">
              Deactivated, still active
            </h4>
            {data.still_active.length === 0 ? (
              <span className="text-faint">None</span>
            ) : (
              <ul className="flex flex-col gap-0.5">
                {data.still_active.map((r) => (
                  <li key={r.email}>
                    <span className="font-mono">{r.email}</span>{" "}
                    <span className="text-faint">
                      deactivated {day(r.deactivated_at)}; active{" "}
                      {r.first_after} to {r.last_after}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h4 className="mb-1 font-semibold text-primary">
              Deactivated before tracking began
            </h4>
            {data.untracked.length === 0 ? (
              <span className="text-faint">None</span>
            ) : (
              <ul className="flex flex-col gap-0.5">
                {data.untracked.map((r) => (
                  <li key={r.email}>
                    <span className="font-mono">{r.email}</span>{" "}
                    <span className="text-faint">
                      deactivated before tracking began; last activity{" "}
                      {r.last_activity}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {data.stale_rosters.map((r) => (
            <p key={r.org_name} className="text-[11.5px] text-warning">
              {r.org_name} roster last uploaded {day(r.uploaded_at)}; seat
              results for it may be stale.
            </p>
          ))}
        </div>
      </Card>
    </section>
  );
}

function Board({ range }: { range: { from: string; to: string } }) {
  const board = useSecurityBoard(range);
  const location = useLocation();
  const [openUser, setOpenUser] = useState<string | null>(null);
  if (board.isError)
    return <ErrorState label="Couldn't load the security posture board" />;
  if (!board.data) return <TableSkeleton rows={4} />;
  const window = board.data.window;
  return (
    <>
      <PostureBoard board={board.data} onOpenUser={setOpenUser} />
      {openUser && window && (
        <Detail
          email={openUser}
          search={location.search}
          range={{
            // Reaches back to the command week when command data lags behind.
            from: board.data.notes.command_window?.week_start ?? window.week_start,
            to: window.week_end,
          }}
        />
      )}
    </>
  );
}

function Identity() {
  const identity = useSecurityIdentity();
  if (identity.isError)
    return <ErrorState label="Couldn't load identity mismatches" />;
  if (!identity.data) return <TableSkeleton rows={3} />;
  return <IdentityPanel data={identity.data} />;
}

export function Security() {
  usePageTitle("Security");
  const { has } = useTelemetry();
  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3">
      {has("security-commands") && <BoardSection />}
      {["security-commands", "security-tools", "security-mcp", "security-desktop-tools",
        "security-desktop-hooks", "security-desktop-mcp"].some(has) && <Inventory />}
      {(has("users") || has("cowork")) && <Identity />}
      <AuditLog />
    </div>
  );
}

function BoardSection() {
  const range = useDateRange();
  return <Board range={range} />;
}

function Inventory() {
  const range = useDateRange();
  const { group } = useGroupFilter();
  const location = useLocation();
  const inventory = useSecurityInventory(range, group ?? undefined);
  const [expanded, setExpanded] = useState<string | null>(null);

  let content;
  if (inventory.isLoading && !inventory.data)
    content = <TableSkeleton rows={8} />;
  else if (inventory.isError || !inventory.data)
    content = (
      <ErrorState
        label={
          inventory.error instanceof ApiError && inventory.error.status === 404
            ? `Unknown group: ${group}`
            : "Couldn't load the security inventory"
        }
      />
    );
  else {
    const data = inventory.data;
    content = (
      <>
        {data.users.length === 0 ? (
          <EmptyState label="No security data for this range yet. New rollups fill in after the nightly job or a backfill." />
        ) : (
          <DataTable
            columns={inventoryColumns(data.families)}
            rows={data.users}
            ariaLabel="Security inventory"
            defaultSort={{ key: "watchlist_calls", direction: "desc" }}
            pageSize={15}
            searchKeys={["email"]}
            searchLabel="Search users"
            rowKey={(row) => row.email}
            onRowClick={(row) =>
              setExpanded((cur) => (cur === row.email ? null : row.email))
            }
            renderAfterRow={(row) =>
              expanded === row.email ? (
                <Detail email={row.email} search={location.search} />
              ) : null
            }
            emptyLabel="No users match your search"
          />
        )}
        <div className="flex flex-col gap-0.5 text-[11.5px] text-faint">
          <p>{GAP_FAMILIES}</p>
          <p>{GAP_PROD}</p>
        </div>
        <BlockedActions rows={data.users} />
      </>
    );
  }

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3">
      <div className="flex justify-end">
        <GroupFilter matchedCount={null} />
      </div>
      {content}
    </div>
  );
}
