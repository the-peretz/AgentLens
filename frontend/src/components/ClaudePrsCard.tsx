import { TelemetryLink } from "./TelemetryLink";
import { useTelemetry } from "../lib/telemetry";
import { useLocation } from "react-router";
import type { PullRequestRow } from "../api/types";
import { fmtUsd, fmtUtcDate, parseUtc } from "../lib/format";
import { prEmptyLabel, prLabel } from "../lib/pullRequests";
import { useViewer } from "../lib/viewer";
import { TicketKeyLinks } from "./TicketKeyLink";
import { DataTable, type Column } from "./ui/DataTable";

const MODELS_SHOWN = 2;

const FLUSH = "!gap-0 [&>div]:rounded-none [&>div]:border-0";

function localPart(email: string): string {
  return email.split("@")[0] || email;
}

/** Top models by requests (the API's order), `+N` for the rest. Never cost-ordered. */
function modelsSummary(row: PullRequestRow): string {
  const names = row.models.map((m) => m.model);
  const shown = names.slice(0, MODELS_SHOWN).join(", ");
  const rest = names.length - MODELS_SHOWN;
  return rest > 0 ? `${shown} +${rest}` : shown;
}

function columns(
  search: string,
  showAuthor: boolean,
  showRepo: boolean,
): Column<PullRequestRow>[] {
  const cols: Column<PullRequestRow>[] = [
    {
      key: "title",
      header: "PR",
      width: "minmax(240px, 1fr)",
      sortValue: (r) => prLabel(r).toLowerCase(),
      exportValue: (r) => prLabel(r),
      render: (r) => (
        <div className="flex max-w-[340px] items-center gap-2">
          <TicketKeyLinks keys={r.ticket_keys} />
          <TelemetryLink
            to={{
              pathname: `/pull-requests/${encodeURIComponent(r.pr_url)}`,
              search,
            }}
            className="min-w-0 truncate font-medium text-primary hover:text-accent"
          >
            {prLabel(r)}
          </TelemetryLink>
        </div>
      ),
    },
  ];
  if (showRepo) {
    cols.push({
      key: "repo",
      header: "Repo",
      width: "minmax(120px, 180px)",
      sortValue: (r) => r.repo.toLowerCase(),
      exportValue: (r) => r.repo,
      render: (r) => (
        <TelemetryLink
          to={{ pathname: `/repos/${encodeURIComponent(r.repo)}`, search }}
          className="block max-w-[180px] truncate text-muted hover:text-accent"
        >
          {r.repo}
        </TelemetryLink>
      ),
    });
  }
  if (showAuthor) {
    cols.push({
      key: "user_email",
      header: "Author",
      width: "minmax(100px, 160px)",
      sortValue: (r) => r.user_email.toLowerCase(),
      exportValue: (r) => r.user_email,
      render: (r) => (
        <TelemetryLink
          to={{
            pathname: `/users/${encodeURIComponent(r.user_email)}`,
            search,
          }}
          title={r.user_email}
          className="block max-w-[200px] truncate text-muted hover:text-accent"
        >
          {localPart(r.user_email)}
        </TelemetryLink>
      ),
    });
  }
  cols.push(
    {
      key: "created_at",
      header: "Created",
      width: "90px",
      sortValue: (r) => parseUtc(r.created_at).getTime(),
      exportValue: (r) => r.created_at,
      render: (r) => (
        <span className="tabular-nums text-muted">
          {fmtUtcDate(r.created_at)}
        </span>
      ),
    },
    {
      key: "last_session_at",
      header: "Last session",
      width: "100px",
      sortValue: (r) =>
        r.last_session_at ? parseUtc(r.last_session_at).getTime() : null,
      exportValue: (r) => r.last_session_at,
      render: (r) => (
        <span className="tabular-nums text-muted">
          {r.last_session_at ? fmtUtcDate(r.last_session_at) : "—"}
        </span>
      ),
    },
    {
      key: "models",
      header: "Models",
      width: "minmax(140px, 200px)",
      exportValue: modelsSummary,
      render: (r) => (
        <span className="block max-w-[200px] truncate font-mono text-[11.5px] text-muted">
          {modelsSummary(r) || "—"}
        </span>
      ),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "80px",
      align: "right",
      sortValue: (r) => r.sessions,
      exportValue: (r) => r.sessions,
      render: (r) => (
        <span className="tabular-nums">{r.sessions.toLocaleString()}</span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (r) => r.cost_usd,
      exportValue: (r) => r.cost_usd,
      render: (r) => (
        <span className="tabular-nums text-muted">{fmtUsd(r.cost_usd)}</span>
      ),
    },
  );
  return cols;
}

export interface ClaudePrsCardProps {
  rows: PullRequestRow[];
  trackingSince: string | null;
  /** Show the author column (repo page: many authors, one repo). */
  showAuthor?: boolean;
  /** Show the repo column (person page: one author, many repos). */
  showRepo?: boolean;
  /** Drop the table's own border/radius so it sits flush inside a bordered `<section>` (not a `Card`). */
  flush?: boolean;
}

/** The list of PRs Claude opened; the table itself, with no surrounding chrome. */
export function ClaudePrsCard({
  rows,
  trackingSince,
  showAuthor = false,
  showRepo = false,
  flush = false,
}: ClaudePrsCardProps) {
  const { search } = useLocation();
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showCost = isAdmin && has("session-model-billing");
  return (
    <DataTable
      ariaLabel="PRs Claude opened"
      className={flush ? FLUSH : undefined}
      columns={columns(search, showAuthor, showRepo).filter(
        (c) => showCost || c.key !== "cost_usd",
      )}
      rows={trackingSince === null ? [] : rows}
      defaultSort={{ key: "created_at", direction: "desc" }}
      pageSize={25}
      rowKey={(r) => r.pr_url}
      emptyLabel={prEmptyLabel(trackingSince)}
    />
  );
}
