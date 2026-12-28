import { useTelemetry } from "../lib/telemetry";
import {
  useCoworkHooks,
  useCoworkMcp,
  useCoworkModels,
  useCoworkOverview,
  useCoworkPlugins,
  useCoworkTools,
  useCoworkUsers,
} from "../api/hooks";
import type {
  CoworkHookRow,
  CoworkMcpServerRow,
  CoworkMcpToolRow,
  CoworkModelRow,
  CoworkPluginRow,
  CoworkToolRow,
  CoworkUserRow,
} from "../api/types";
import { AreaTrend } from "../components/charts/AreaTrend";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import {
  ChartSkeleton,
  StatTileRowSkeleton,
  TableSkeleton,
} from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtPct, fmtTokens, fmtUsd } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function formatNumber(value: number): string {
  return value.toLocaleString("en-US");
}


function usersColumns(): Column<CoworkUserRow>[] {
  return [
    {
      key: "user_email",
      header: "User",
      width: "minmax(200px, 1.6fr)",
      exportValue: (row) => row.user_email,
      sortValue: (row) => row.user_email,
      render: (row) => (
        <span className="truncate font-medium text-primary">
          {row.user_email}
        </span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "100px",
      align: "right",
      sortValue: (row) => row.cost_usd,
      exportValue: (row) => fmtUsd(row.cost_usd),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtUsd(row.cost_usd)}
        </span>
      ),
    },
    {
      key: "requests",
      header: "Requests",
      width: "100px",
      align: "right",
      sortValue: (row) => row.requests,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.requests)}
        </span>
      ),
    },
    {
      key: "prompts",
      header: "Prompts",
      width: "100px",
      align: "right",
      sortValue: (row) => row.prompts,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.prompts)}
        </span>
      ),
    },
    {
      key: "tool_calls",
      header: "Tool calls",
      width: "100px",
      align: "right",
      sortValue: (row) => row.tool_calls,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.tool_calls)}
        </span>
      ),
    },
    {
      key: "session_ids_seen",
      header: "Session ids seen",
      width: "150px",
      align: "right",
      sortValue: (row) => row.session_ids_seen,
      render: (row) => (
        <span
          className="tabular-nums text-muted"
          title="Derived from distinct session ids; a session spanning midnight counts on both days. Not comparable to Claude Code session counts."
        >
          {formatNumber(row.session_ids_seen)}
        </span>
      ),
    },
  ];
}


function modelsColumns(): Column<CoworkModelRow>[] {
  return [
    {
      key: "model",
      header: "Model",
      width: "minmax(180px, 1.6fr)",
      exportValue: (row) => row.model,
      sortValue: (row) => row.model,
      render: (row) => (
        <span className="truncate font-mono text-[12px] font-medium text-primary">
          {row.model}
        </span>
      ),
    },
    {
      key: "requests",
      header: "Requests",
      width: "110px",
      align: "right",
      sortValue: (row) => row.requests,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.requests)}
        </span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "110px",
      align: "right",
      sortValue: (row) => row.cost_usd,
      exportValue: (row) => fmtUsd(row.cost_usd),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtUsd(row.cost_usd)}
        </span>
      ),
    },
  ];
}


function toolsColumns(): Column<CoworkToolRow>[] {
  return [
    {
      key: "tool_name",
      header: "Tool",
      width: "minmax(140px, 1.4fr)",
      exportValue: (row) => row.tool_name,
      sortValue: (row) => row.tool_name,
      render: (row) => (
        <span className="truncate font-mono text-[12px] font-medium text-primary">
          {row.tool_name}
        </span>
      ),
    },
    {
      key: "decisions",
      header: "Decisions",
      width: "100px",
      align: "right",
      sortValue: (row) => row.decisions,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.decisions)}
        </span>
      ),
    },
    {
      key: "accepted",
      header: "Accepted",
      width: "100px",
      align: "right",
      sortValue: (row) => row.accepted,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.accepted)}
        </span>
      ),
    },
    {
      key: "rejected",
      header: "Rejected",
      width: "100px",
      align: "right",
      sortValue: (row) => row.rejected,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.rejected)}
        </span>
      ),
    },
    {
      key: "accept_rate",
      header: "Accept rate",
      width: "110px",
      align: "right",
      sortValue: (row) => row.accept_rate,
      exportValue: (row) => fmtPct(row.accept_rate),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtPct(row.accept_rate)}
        </span>
      ),
    },
    {
      key: "results",
      header: "Results",
      width: "100px",
      align: "right",
      sortValue: (row) => row.results,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.results)}
        </span>
      ),
    },
    {
      key: "success_rate",
      header: "Success rate",
      width: "110px",
      align: "right",
      sortValue: (row) => row.success_rate,
      exportValue: (row) => fmtPct(row.success_rate),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtPct(row.success_rate)}
        </span>
      ),
    },
  ];
}


function hooksColumns(): Column<CoworkHookRow>[] {
  return [
    {
      key: "hook_name",
      header: "Hook",
      width: "minmax(150px, 1.4fr)",
      exportValue: (row) => row.hook_name,
      sortValue: (row) => row.hook_name,
      render: (row) => (
        <span className="truncate font-mono text-[12px] font-medium text-primary">
          {row.hook_name}
        </span>
      ),
    },
    {
      key: "hook_event",
      header: "Event",
      width: "130px",
      exportValue: (row) => row.hook_event,
      sortValue: (row) => row.hook_event,
      render: (row) => <Badge>{row.hook_event}</Badge>,
    },
    {
      key: "managed_only",
      header: "Managed",
      width: "100px",
      exportValue: (row) => (row.managed_only ? "yes" : "no"),
      sortValue: (row) => (row.managed_only ? 1 : 0),
      render: (row) =>
        row.managed_only ? (
          <Badge tone="accent">Managed</Badge>
        ) : (
          <span className="text-faint">—</span>
        ),
    },
    {
      key: "executions",
      header: "Executions",
      width: "110px",
      align: "right",
      sortValue: (row) => row.executions,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.executions)}
        </span>
      ),
    },
    {
      key: "failure_rate",
      header: "Failure rate",
      width: "110px",
      align: "right",
      sortValue: (row) => row.failure_rate,
      exportValue: (row) => fmtPct(row.failure_rate),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtPct(row.failure_rate)}
        </span>
      ),
    },
    {
      key: "avg_duration_ms",
      header: "Avg ms",
      width: "100px",
      align: "right",
      sortValue: (row) => row.avg_duration_ms,
      exportValue: (row) => `${formatNumber(row.avg_duration_ms)} ms`,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.avg_duration_ms)} ms
        </span>
      ),
    },
  ];
}


function pluginsColumns(): Column<CoworkPluginRow>[] {
  return [
    {
      key: "plugin_name",
      header: "Plugin",
      width: "minmax(160px, 1.4fr)",
      exportValue: (row) => row.plugin_name,
      sortValue: (row) => row.plugin_name,
      render: (row) => (
        <span className="truncate font-medium text-primary">
          {row.plugin_name}
        </span>
      ),
    },
    {
      key: "enabled_via",
      header: "Enabled via",
      width: "130px",
      exportValue: (row) => row.enabled_via,
      sortValue: (row) => row.enabled_via,
      render: (row) => <Badge>{row.enabled_via}</Badge>,
    },
    {
      key: "loads",
      header: "Loads",
      width: "90px",
      align: "right",
      sortValue: (row) => row.loads,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.loads)}
        </span>
      ),
    },
    {
      key: "users",
      header: "Peak daily users",
      width: "120px",
      align: "right",
      sortValue: (row) => row.users,
      render: (row) => (
        <span
          className="tabular-nums text-muted"
          title="Highest distinct-user count seen on any single day in range; not a distinct-users-in-range total."
        >
          {formatNumber(row.users)}
        </span>
      ),
    },
    {
      key: "has_hooks",
      header: "Has hooks",
      width: "100px",
      exportValue: (row) => (row.has_hooks ? "yes" : "no"),
      sortValue: (row) => (row.has_hooks ? 1 : 0),
      render: (row) =>
        row.has_hooks ? (
          <Badge tone="success">Yes</Badge>
        ) : (
          <span className="text-faint">—</span>
        ),
    },
    {
      key: "has_mcp",
      header: "Has MCP",
      width: "100px",
      exportValue: (row) => (row.has_mcp ? "yes" : "no"),
      sortValue: (row) => (row.has_mcp ? 1 : 0),
      render: (row) =>
        row.has_mcp ? (
          <Badge tone="success">Yes</Badge>
        ) : (
          <span className="text-faint">—</span>
        ),
    },
  ];
}


function mcpServersColumns(): Column<CoworkMcpServerRow>[] {
  return [
    {
      key: "server_name",
      header: "Server",
      width: "minmax(160px, 1.4fr)",
      exportValue: (row) => row.server_name,
      sortValue: (row) => row.server_name,
      render: (row) => (
        <span className="truncate font-mono text-[12px] font-medium text-primary">
          {row.server_name}
        </span>
      ),
    },
    {
      key: "connections",
      header: "Connections",
      width: "110px",
      align: "right",
      sortValue: (row) => row.connections,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.connections)}
        </span>
      ),
    },
    {
      key: "failures",
      header: "Failures",
      width: "90px",
      align: "right",
      sortValue: (row) => row.failures,
      render: (row) => (
        <span className="tabular-nums font-medium text-danger">
          {formatNumber(row.failures)}
        </span>
      ),
    },
    {
      key: "disconnects",
      header: "Disconnects",
      width: "110px",
      align: "right",
      sortValue: (row) => row.disconnects,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.disconnects)}
        </span>
      ),
    },
    {
      key: "failure_rate",
      header: "Failure rate",
      width: "110px",
      align: "right",
      sortValue: (row) => row.failure_rate,
      exportValue: (row) => fmtPct(row.failure_rate),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtPct(row.failure_rate)}
        </span>
      ),
    },
    {
      key: "avg_ms",
      header: "Avg ms",
      width: "100px",
      align: "right",
      sortValue: (row) => row.avg_ms,
      exportValue: (row) => `${formatNumber(row.avg_ms)} ms`,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.avg_ms)} ms
        </span>
      ),
    },
  ];
}

function mcpToolsColumns(): Column<CoworkMcpToolRow>[] {
  return [
    {
      key: "server_name",
      header: "Server",
      width: "minmax(150px, 1.2fr)",
      exportValue: (row) => row.server_name,
      sortValue: (row) => row.server_name,
      render: (row) => (
        <span className="truncate font-mono text-[12px] text-muted">
          {row.server_name}
        </span>
      ),
    },
    {
      key: "tool_name",
      header: "Tool",
      width: "minmax(150px, 1.2fr)",
      exportValue: (row) => row.tool_name,
      sortValue: (row) => row.tool_name,
      render: (row) => (
        <span className="truncate font-mono text-[12px] font-medium text-primary">
          {row.tool_name}
        </span>
      ),
    },
    {
      key: "calls",
      header: "Calls",
      width: "100px",
      align: "right",
      sortValue: (row) => row.calls,
      render: (row) => (
        <span className="tabular-nums text-muted">
          {formatNumber(row.calls)}
        </span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "100px",
      align: "right",
      sortValue: (row) => row.cost_usd,
      exportValue: (row) => fmtUsd(row.cost_usd),
      render: (row) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtUsd(row.cost_usd)}
        </span>
      ),
    },
  ];
}

export function Cowork() {
  usePageTitle("Claude Desktop");

  const range = useDateRange();
  const overview = useCoworkOverview(range);
  const users = useCoworkUsers(range);
  const models = useCoworkModels(range);
  const tools = useCoworkTools(range);
  const hooks = useCoworkHooks(range);
  const plugins = useCoworkPlugins(range);
  const mcp = useCoworkMcp(range);
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showModelCost = isAdmin && has("desktop-model-billing");
  const showMcpCost = isAdmin && has("desktop-mcp-billing");
  const showCost = isAdmin && has("desktop-billing");

  return (
    <div className="flex w-full max-w-[1300px] flex-col gap-3.5">
      <p className="text-[12.5px] text-muted">
        Telemetry from the Claude Desktop app (Cowork). Separate from Claude
        Code CLI figures.
      </p>

      {/* Stat tiles */}
      {overview.isLoading ? (
        <StatTileRowSkeleton count={4} />
      ) : overview.isError || !overview.data ? (
        <ErrorState label="Couldn't load Desktop overview" />
      ) : (
        <div
          className={[
            "grid gap-3",
            showCost ? "grid-cols-4" : "grid-cols-3",
          ].join(" ")}
        >
          {showCost && (
            <StatTile
              label="Cost"
              value={fmtUsd(overview.data.totals.cost_usd)}
            />
          )}
          <StatTile
            label="Requests"
            value={formatNumber(overview.data.totals.requests)}
          />
          <StatTile
            label="Users"
            value={formatNumber(overview.data.totals.users)}
          />
          {(has("desktop-input") || has("desktop-output")) && <StatTile
            label="Tokens"
            value={fmtTokens(
              overview.data.totals.input_tokens +
                overview.data.totals.output_tokens,
            )}
            sub={[
              has("desktop-input") && `${fmtTokens(overview.data.totals.input_tokens)} in`,
              has("desktop-output") && `${fmtTokens(overview.data.totals.output_tokens)} out`,
            ].filter(Boolean).join(" · ")}
          />}
        </div>
      )}

      {/* Cost trend chart */}
      {showCost && (
        <Card
          title="Cost trend"
          actions={
            <span className="text-[11.5px] text-faint">daily spend, USD</span>
          }
        >
          {overview.isLoading ? (
            <ChartSkeleton height={190} />
          ) : overview.isError || !overview.data ? (
            <ErrorState label="Couldn't load cost data" />
          ) : overview.data.daily.length === 0 ? (
            <EmptyState label="No cost data in range" />
          ) : (
            <figure className="m-0">
              <AreaTrend
                data={overview.data.daily.map((p) => ({
                  date: p.date,
                  value: p.cost_usd,
                }))}
                formatValue={(n) => fmtUsd(n, { decimals: 0 })}
              />
              <ul className="sr-only" aria-label="Daily Desktop cost data">
                {overview.data.daily.map((p) => (
                  <li key={p.date}>
                    {p.date}: {fmtUsd(p.cost_usd)}
                  </li>
                ))}
              </ul>
            </figure>
          )}
        </Card>
      )}

      {/* Users table */}
      <section aria-label="Desktop users" className="flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold text-primary">Users</h2>
        {users.isLoading ? (
          <TableSkeleton rows={5} />
        ) : users.isError || !users.data ? (
          <ErrorState label="Couldn't load Desktop users" />
        ) : (
          <DataTable
            ariaLabel="Cowork users"
            columns={usersColumns().filter(
              (c) => showCost || c.key !== "cost_usd",
            )}
            rows={users.data}
            defaultSort={{
              key: showCost ? "cost_usd" : "requests",
              direction: "desc",
            }}
            searchKeys={["user_email"]}
            searchLabel="Search Desktop users"
            exportName="cowork-users"
            rowKey={(row) => row.user_email}
            caption="Session ids seen is derived from distinct session ids; a session spanning midnight counts on both days. Not comparable to Claude Code session counts."
            emptyLabel="No Desktop users in range"
          />
        )}
      </section>

      {/* Models table */}
      <section aria-label="Desktop models" className="flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold text-primary">Models</h2>
        {models.isLoading ? (
          <TableSkeleton rows={4} />
        ) : models.isError || !models.data ? (
          <ErrorState label="Couldn't load Desktop models" />
        ) : (
          <DataTable
            ariaLabel="Cowork models"
            columns={modelsColumns().filter(
              (c) => showModelCost || c.key !== "cost_usd",
            )}
            rows={models.data}
            defaultSort={{
              key: showModelCost ? "cost_usd" : "requests",
              direction: "desc",
            }}
            searchKeys={["model"]}
            searchLabel="Search Desktop models"
            exportName="cowork-models"
            rowKey={(row) => row.model}
            emptyLabel="No Desktop model usage in range"
          />
        )}
      </section>

      {/* Tools table */}
      <section aria-label="Desktop tools" className="flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold text-primary">Tools</h2>
        {tools.isLoading ? (
          <TableSkeleton rows={5} />
        ) : tools.isError || !tools.data ? (
          <ErrorState label="Couldn't load Desktop tools" />
        ) : (
          <DataTable
            ariaLabel="Cowork tools"
            columns={toolsColumns()}
            rows={tools.data}
            defaultSort={{ key: "results", direction: "desc" }}
            searchKeys={["tool_name"]}
            searchLabel="Search Desktop tools"
            exportName="cowork-tools"
            rowKey={(row) => row.tool_name}
            emptyLabel="No Desktop tool activity in range"
          />
        )}
      </section>

      {/* Hooks table */}
      <section aria-label="Desktop hooks" className="flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold text-primary">Hooks</h2>
        {hooks.isLoading ? (
          <TableSkeleton rows={5} />
        ) : hooks.isError || !hooks.data ? (
          <ErrorState label="Couldn't load Desktop hooks" />
        ) : (
          <DataTable
            ariaLabel="Cowork hooks"
            columns={hooksColumns()}
            rows={hooks.data}
            defaultSort={{ key: "executions", direction: "desc" }}
            searchKeys={["hook_name", "hook_event"]}
            searchLabel="Search Desktop hooks"
            exportName="cowork-hooks"
            rowKey={(row) => `${row.hook_name}-${row.hook_event}`}
            emptyLabel="No Desktop hook activity in range"
          />
        )}
      </section>

      {/* Plugins table */}
      <section aria-label="Desktop plugins" className="flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold text-primary">Plugins</h2>
        {plugins.isLoading ? (
          <TableSkeleton rows={4} />
        ) : plugins.isError || !plugins.data ? (
          <ErrorState label="Couldn't load Desktop plugins" />
        ) : (
          <DataTable
            ariaLabel="Cowork plugins"
            columns={pluginsColumns()}
            rows={plugins.data}
            defaultSort={{ key: "loads", direction: "desc" }}
            searchKeys={["plugin_name"]}
            searchLabel="Search Desktop plugins"
            exportName="cowork-plugins"
            rowKey={(row) => row.plugin_name}
            caption="Peak daily users is the highest distinct-user count seen on any single day in range, not a distinct-users-in-range total."
            emptyLabel="No Desktop plugin activity in range"
          />
        )}
      </section>

      {/* MCP tables */}
      <section aria-label="Desktop MCP" className="flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold text-primary">MCP</h2>
        {mcp.isLoading ? (
          <TableSkeleton rows={5} />
        ) : mcp.isError || !mcp.data ? (
          <ErrorState label="Couldn't load Desktop MCP data" />
        ) : (
          <div className="flex flex-col gap-3.5">
            <DataTable
              ariaLabel="Cowork MCP servers"
              columns={mcpServersColumns()}
              rows={mcp.data.servers}
              defaultSort={{ key: "failures", direction: "desc" }}
              searchKeys={["server_name"]}
              searchLabel="Search Desktop MCP servers"
              exportName="cowork-mcp-servers"
              rowKey={(row) => row.server_name}
              caption="Servers"
              emptyLabel="No Desktop MCP server activity in range"
            />
            <DataTable
              ariaLabel="Cowork MCP tools"
              columns={mcpToolsColumns().filter(
                (c) => showMcpCost || c.key !== "cost_usd",
              )}
              rows={mcp.data.tools}
              defaultSort={{
                key: showMcpCost ? "cost_usd" : "calls",
                direction: "desc",
              }}
              searchKeys={["server_name", "tool_name"]}
              searchLabel="Search Desktop MCP tools"
              exportName="cowork-mcp-tools"
              rowKey={(row) => `${row.server_name}-${row.tool_name}`}
              caption="Tools"
              emptyLabel="No Desktop MCP tool activity in range"
            />
          </div>
        )}
      </section>
    </div>
  );
}
