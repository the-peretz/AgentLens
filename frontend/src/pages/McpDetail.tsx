import { Link, useLocation, useParams } from "react-router";
import { useMcpDetail } from "../api/hooks";
import type { McpServerUserRow } from "../api/types";
import { Avatar } from "../components/ui/Avatar";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { StatTile } from "../components/ui/StatTile";
import { TableSkeleton } from "../components/ui/Skeletons";
import { fmtPct, fmtRelative } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

function displayEmailLocalPart(email: string): string {
  return email.split("@")[0] || email;
}

function failureRateColor(rate: number): string {
  if (rate < 0.02) return "var(--green)";
  if (rate < 0.1) return "var(--amber)";
  return "var(--red)";
}

function numberCell(value: number) {
  return <span className="tabular-nums">{value.toLocaleString()}</span>;
}

/** Overall failure rate across connections+failures; 0 when there's no data (avoids 0/0 = NaN). */
function overallFailureRate(connections: number, failures: number): number {
  const total = connections + failures;
  return total === 0 ? 0 : failures / total;
}

function userColumns(search: string): Column<McpServerUserRow>[] {
  return [
    {
      key: "user_email",
      header: "User",
      width: "minmax(200px, 1.4fr)",
      exportValue: (u) => u.user_email,
      render: (u) => (
        <Link
          to={{
            pathname: `/users/${encodeURIComponent(u.user_email)}`,
            search,
          }}
          onClick={(event) => event.stopPropagation()}
          className="flex min-w-0 items-center gap-2.5 hover:text-accent"
        >
          <Avatar
            email={u.user_email}
            name={displayEmailLocalPart(u.user_email)}
          />
          <span className="flex min-w-0 flex-col">
            <span className="truncate font-medium text-primary">
              {displayEmailLocalPart(u.user_email)}
            </span>
            <span className="truncate font-mono text-[11px] text-faint">
              {u.user_email}
            </span>
          </span>
        </Link>
      ),
    },
    {
      key: "connections",
      header: "Connections",
      width: "110px",
      align: "right",
      sortValue: (u) => u.connections,
      exportValue: (u) => u.connections,
      render: (u) => numberCell(u.connections),
    },
    {
      key: "failures",
      header: "Failures",
      width: "90px",
      align: "right",
      sortValue: (u) => u.failures,
      exportValue: (u) => u.failures,
      render: (u) => (
        <span className="tabular-nums font-medium text-danger">
          {u.failures.toLocaleString()}
        </span>
      ),
    },
    {
      key: "failure_rate",
      header: "Failure rate",
      width: "100px",
      align: "right",
      sortValue: (u) => u.failure_rate,
      exportValue: (u) => fmtPct(u.failure_rate),
      render: (u) => (
        <span
          className="tabular-nums font-medium"
          style={{ color: failureRateColor(u.failure_rate) }}
        >
          {fmtPct(u.failure_rate)}
        </span>
      ),
    },
    {
      key: "last_active",
      header: "Last active",
      width: "110px",
      align: "right",
      sortValue: (u) => (u.last_active ? Date.parse(u.last_active) : null),
      exportValue: (u) => u.last_active ?? "",
      render: (u) =>
        u.last_active ? (
          <span className="text-muted">{fmtRelative(u.last_active)}</span>
        ) : (
          <span className="text-faint">—</span>
        ),
    },
  ];
}

export function McpDetail() {
  const { server = "" } = useParams();
  const location = useLocation();
  const range = useDateRange();
  const detail = useMcpDetail(server, range);
  usePageTitle(server || "MCP server detail");

  if (detail.isLoading && !detail.data) return <TableSkeleton rows={7} />;
  if (!detail.data)
    return <ErrorState label="Couldn't load MCP server activity" />;

  const { summary, users } = detail.data;
  const empty = users.length === 0 && summary.connections === 0;
  const failureRate = overallFailureRate(summary.connections, summary.failures);

  return (
    <div className="flex w-full max-w-[1300px] flex-col gap-3.5">
      <Link
        to={{ pathname: "/mcp-health", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← MCP Health
      </Link>

      {empty ? (
        <EmptyState
          label="No MCP activity recorded for this server in range"
          sub="Data may be absent until the nightly rollup has run for the selected range."
        />
      ) : (
        <>
          <div
            role="region"
            aria-label="Server summary"
            className="grid grid-cols-2 gap-3 sm:grid-cols-4"
          >
            <StatTile
              label="Connections"
              value={summary.connections.toLocaleString()}
            />
            <StatTile
              label="Failures"
              value={summary.failures.toLocaleString()}
            />
            <StatTile
              label="Failure rate"
              value={
                <span style={{ color: failureRateColor(failureRate) }}>
                  {fmtPct(failureRate)}
                </span>
              }
            />
            <StatTile label="Users" value={summary.users.toLocaleString()} />
          </div>

          <section
            aria-label="MCP server users"
            className="overflow-hidden rounded-card border border-hairline bg-card"
          >
            <div className="border-b border-hairline px-4 py-3">
              <h2 className="text-[13px] font-semibold text-primary">Users</h2>
              <p className="mt-1 text-[11.5px] text-faint">
                Derived from mcp.connection spans — CLI telemetry only.
              </p>
            </div>
            <DataTable
              ariaLabel="MCP server users"
              className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-2.5 [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
              columns={userColumns(location.search)}
              rows={users}
              defaultSort={{ key: "connections", direction: "desc" }}
              searchKeys={["user_email"]}
              searchLabel="Search users"
              exportName={`mcp-users-${server}`}
              pageSize={25}
              rowKey={(u) => u.user_email}
              emptyLabel="No users in range"
            />
          </section>
        </>
      )}
    </div>
  );
}
