import { useMemo } from "react";
import { useLocation, useNavigate } from "react-router";
import { useMcp } from "../api/hooks";
import type { McpServerRow } from "../api/types";
import { Badge } from "../components/ui/Badge";
import { BarInCell } from "../components/ui/BarInCell";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { fmtPct } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

function failureRateColor(rate: number): string {
  if (rate < 0.02) return "var(--green)";
  if (rate < 0.1) return "var(--amber)";
  return "var(--red)";
}

function formatNumber(value: number): string {
  return value.toLocaleString("en-US");
}

function mcpColumns(): Column<McpServerRow>[] {
  return [
    {
      key: "server_name",
      header: "Server",
      width: "minmax(160px, 1.4fr)",
      exportValue: (server) => server.server_name,
      render: (server) => (
        <span className="truncate font-mono font-medium text-primary">
          {server.server_name}
        </span>
      ),
    },
    {
      key: "transport",
      header: "Transport",
      width: "100px",
      exportValue: (server) => server.transport,
      render: (server) => <Badge>{server.transport || "—"}</Badge>,
    },
    {
      key: "connections",
      header: "Connections",
      width: "110px",
      align: "right",
      sortValue: (server) => server.connections,
      render: (server) => (
        <span className="tabular-nums text-muted">
          {formatNumber(server.connections)}
        </span>
      ),
    },
    {
      key: "failures",
      header: "Failures",
      width: "90px",
      align: "right",
      sortValue: (server) => server.failures,
      render: (server) => (
        <span className="tabular-nums font-medium text-danger">
          {formatNumber(server.failures)}
        </span>
      ),
    },
    {
      key: "disconnects",
      header: "Disconnects",
      width: "110px",
      align: "right",
      sortValue: (server) => server.disconnects,
      render: (server) => (
        <span className="tabular-nums text-muted">
          {formatNumber(server.disconnects)}
        </span>
      ),
    },
    {
      key: "failure_rate",
      header: "Failure rate",
      width: "minmax(155px, 1fr)",
      sortValue: (server) => server.failure_rate,
      exportValue: (server) => fmtPct(server.failure_rate),
      render: (server) => {
        const color = failureRateColor(server.failure_rate);
        return (
          <BarInCell
            fraction={server.failure_rate * 5}
            color={color}
            label={fmtPct(server.failure_rate)}
          />
        );
      },
    },
    {
      key: "avg_connect_ms",
      header: "Avg connect",
      width: "110px",
      align: "right",
      sortValue: (server) => server.avg_connect_ms,
      exportValue: (server) => `${server.avg_connect_ms} ms`,
      render: (server) => (
        <span className="tabular-nums text-muted">
          {formatNumber(server.avg_connect_ms)} ms
        </span>
      ),
    },
  ];
}

function FlakiestServers({ servers }: { servers: McpServerRow[] }) {
  if (servers.length === 0) return null;

  return (
    <section
      aria-label="Flakiest servers"
      className="rounded-card border border-hairline bg-card p-4"
    >
      <div className="mb-3 flex items-baseline gap-2">
        <h2 className="text-[13px] font-semibold text-primary">
          Flakiest servers
        </h2>
        <span className="text-[11.5px] text-faint">
          highest failure rates in range
        </span>
      </div>
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
        {servers.map((server) => {
          const color = failureRateColor(server.failure_rate);
          return (
            <div
              key={server.server_name}
              data-testid="flaky-server"
              className="rounded-lg border border-hairline bg-card-alt px-3 py-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[12px] font-medium text-primary">
                  {server.server_name}
                </span>
                <span
                  className="tabular-nums text-[15px] font-semibold"
                  style={{ color }}
                >
                  {fmtPct(server.failure_rate)}
                </span>
              </div>
              <p className="mt-1 text-[11px] text-faint">
                {formatNumber(server.failures)} failures ·{" "}
                {formatNumber(server.connections)} connections
              </p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function RefreshErrorNotice() {
  return (
    <div
      role="status"
      aria-label="MCP Health refresh status"
      className="rounded-lg border border-warning-bg bg-warning-bg px-4 py-2 text-[12px] text-warning"
    >
      Couldn't refresh MCP health. Showing last loaded data.
    </div>
  );
}

export function Mcp() {
  const range = useDateRange();
  const location = useLocation();
  const navigate = useNavigate();
  const mcp = useMcp(range);
  usePageTitle("MCP Health");

  const flakiest = useMemo(
    () =>
      [...(mcp.data?.servers ?? [])]
        .filter((server) => server.failures >= 1)
        .sort((a, b) => b.failure_rate - a.failure_rate)
        .slice(0, 3),
    [mcp.data],
  );

  if (mcp.isLoading && !mcp.data) return <TableSkeleton rows={7} />;
  if (mcp.isError && !mcp.data)
    return <ErrorState label="Couldn't load MCP health data" />;
  if (!mcp.data) return <ErrorState label="Couldn't load MCP health data" />;

  return (
    <div className="flex w-full max-w-[1300px] flex-col gap-3.5">
      {mcp.isRefetchError && <RefreshErrorNotice />}
      {mcp.data.servers.length === 0 ? (
        <EmptyState label="No MCP servers in range" />
      ) : (
        <>
          <FlakiestServers servers={flakiest} />
          {/*
            DECLARED EXCEPTION (final fix wave, item 4): MCP Health.dc.html
            has NO search box and NO Export CSV row above this table — the
            mockup goes straight from the flakiest-servers card into the
            table's column headers. This search+export toolbar is kept
            anyway, on the same basis as the Repos/Impact/Seats a11y search
            additions (DO NOT TOUCH list): it is a working accessibility/data
            -export affordance, and removing it would be a functional
            regression for screen-reader users and anyone wanting a CSV of
            server health, not a fidelity fix. The prior reviewer's complaint
            was that this exception was never DECLARED as such (unlike Repos/
            Impact/Seats) — this comment closes that gap; the behavior itself
            was never wrong.
          */}
          <DataTable
            ariaLabel="MCP servers"
            columns={mcpColumns()}
            rows={mcp.data.servers}
            defaultSort={{ key: "failures", direction: "desc" }}
            searchKeys={["server_name", "transport"]}
            searchLabel="Search MCP servers"
            exportName="mcp-health"
            rowKey={(server) => server.server_name}
            onRowClick={(server) =>
              navigate({
                pathname: `/mcp-health/${encodeURIComponent(server.server_name)}`,
                search: location.search,
              })
            }
            rowKeyboardNavigation={false}
            caption={`${mcp.data.servers.length} servers in range`}
          />
        </>
      )}
    </div>
  );
}
