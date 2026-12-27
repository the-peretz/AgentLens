import { Link, useLocation, useNavigate } from "react-router";
import { fmtDuration, fmtUsd, fmtUtcDateTime, parseUtc } from "../lib/format";
import { Badge } from "./ui/Badge";
import { DataTable, type Column } from "./ui/DataTable";

/** The fields every sessions table needs; pages add their own on top. */
export interface SessionsTableRow {
  session_id: string;
  started_at: string | null;
  ended_at: string | null;
  model: string | null;
  /** Null for non-admin viewers (server-side redaction). */
  cost_usd: number | null;
  prompts: number;
  api_errors: number;
  /** How many OTHER PRs this session also backs (PR page only). */
  shared_with?: number;
}

function durationSeconds(s: SessionsTableRow): number | null {
  if (!s.started_at || !s.ended_at) return null;
  const ms = parseUtc(s.ended_at).getTime() - parseUtc(s.started_at).getTime();
  return Number.isFinite(ms) ? Math.max(0, ms / 1000) : null;
}

function columns<T extends SessionsTableRow>(
  search: string,
  o: {
    showCost: boolean;
    showSharedWith: boolean;
    afterStart: Column<T>[];
    atEnd: Column<T>[];
  },
): Column<T>[] {
  const cols: Column<T>[] = [
    {
      key: "started_at",
      header: "Started (UTC)",
      width: "minmax(140px, 1fr)",
      sortValue: (s) =>
        s.started_at ? parseUtc(s.started_at).getTime() : null,
      exportValue: (s) => s.started_at ?? "",
      render: (s) => (
        <Link
          to={{
            pathname: `/sessions/${encodeURIComponent(s.session_id)}`,
            search,
          }}
          className="font-medium text-primary hover:text-accent"
          onClick={(event) => event.stopPropagation()}
        >
          {s.started_at ? fmtUtcDateTime(s.started_at) : s.session_id}
        </Link>
      ),
    },
    ...o.afterStart,
    {
      key: "duration",
      header: "Duration",
      width: "100px",
      align: "right",
      sortValue: durationSeconds,
      exportValue: (s) => durationSeconds(s) ?? "",
      render: (s) => (
        <span className="tabular-nums text-muted">
          {fmtDuration(durationSeconds(s))}
        </span>
      ),
    },
    {
      key: "model",
      header: "Model",
      width: "minmax(140px, 1fr)",
      sortValue: (s) => s.model,
      exportValue: (s) => s.model ?? "",
      render: (s) => (
        <span className="truncate font-mono text-[11.5px] text-muted">
          {s.model ?? "—"}
        </span>
      ),
    },
  ];
  if (o.showCost) {
    cols.push({
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (s) => s.cost_usd,
      exportValue: (s) => s.cost_usd,
      render: (s) => (
        <span className="tabular-nums text-muted">{fmtUsd(s.cost_usd)}</span>
      ),
    });
  }
  cols.push(
    {
      key: "prompts",
      header: "Prompts",
      width: "80px",
      align: "right",
      sortValue: (s) => s.prompts,
      exportValue: (s) => s.prompts,
      render: (s) => (
        <span className="tabular-nums">{s.prompts.toLocaleString()}</span>
      ),
    },
    {
      key: "api_errors",
      header: "Errors",
      width: "70px",
      align: "right",
      sortValue: (s) => s.api_errors,
      exportValue: (s) => s.api_errors,
      render: (s) => (
        <span className="tabular-nums">{s.api_errors.toLocaleString()}</span>
      ),
    },
  );
  if (o.showSharedWith) {
    cols.push({
      key: "shared_with",
      header: "Also behind",
      width: "minmax(150px, 1fr)",
      sortValue: (s) => s.shared_with ?? 0,
      exportValue: (s) => s.shared_with ?? 0,
      render: (s) =>
        (s.shared_with ?? 0) > 0 ? (
          <Badge tone="warning">
            shared with {s.shared_with} other PR{s.shared_with === 1 ? "" : "s"}
          </Badge>
        ) : null,
    });
  }
  return [...cols, ...o.atEnd];
}

export interface SessionsTableProps<T extends SessionsTableRow> {
  rows: T[];
  /** Admin-only: pass `false` to drop the Cost column (non-admin cost values are null). */
  showCost: boolean;
  /** The caption under the "Sessions" heading. */
  description: string;
  /** Accessible name of the table. */
  ariaLabel: string;
  emptyLabel: string;
  /** Show the "Also behind" column (PR page). Defaults to true. */
  showSharedWith?: boolean;
  /** Extra columns right after "Started (UTC)", e.g. Person and Branch. */
  afterStartColumns?: Column<T>[];
  /** Extra columns after everything else, e.g. a PRs tag column. */
  endColumns?: Column<T>[];
}

/** The "Sessions" section shared by the PR and ticket pages; rows open the session page, keeping the date range. */
export function SessionsTable<T extends SessionsTableRow>({
  rows,
  showCost,
  description,
  ariaLabel,
  emptyLabel,
  showSharedWith = true,
  afterStartColumns = [],
  endColumns = [],
}: SessionsTableProps<T>) {
  const { search } = useLocation();
  const navigate = useNavigate();
  return (
    <section
      aria-label="Sessions"
      className="overflow-hidden rounded-card border border-hairline bg-card"
    >
      <div className="border-b border-hairline px-4 py-3">
        <h2 className="text-[13px] font-semibold text-primary">Sessions</h2>
        <p className="mt-1 text-[11.5px] text-faint">{description}</p>
      </div>
      <DataTable
        ariaLabel={ariaLabel}
        className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-2.5 [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
        columns={columns(search, {
          showCost,
          showSharedWith,
          afterStart: afterStartColumns,
          atEnd: endColumns,
        })}
        rows={rows}
        defaultSort={{ key: "started_at", direction: "desc" }}
        rowKey={(s) => s.session_id}
        onRowClick={(s) =>
          navigate({
            pathname: `/sessions/${encodeURIComponent(s.session_id)}`,
            search,
          })
        }
        rowKeyboardNavigation={false}
        emptyLabel={emptyLabel}
      />
    </section>
  );
}
