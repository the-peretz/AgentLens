import { TelemetryLink } from "../components/TelemetryLink";
import { useTelemetry } from "../lib/telemetry";
import { useLocation, useNavigate, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useTicketDetail } from "../api/hooks";
import type { TicketPullRequest, TicketSession } from "../api/types";
import { ModelsBreakdown } from "../components/ModelsBreakdown";
import { SessionsTable } from "../components/SessionsTable";
import { TicketFlow } from "../components/TicketFlow";
import { Avatar } from "../components/ui/Avatar";
import { Badge } from "../components/ui/Badge";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import {
  fmtDuration,
  fmtTokens,
  fmtUsd,
  fmtUtcDateTime,
  parseUtc,
} from "../lib/format";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function plural(n: number, one: string, many: string): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}

function prColumns(
  search: string,
  showCost: boolean,
): Column<TicketPullRequest>[] {
  const cols: Column<TicketPullRequest>[] = [
    {
      key: "created_at",
      header: "Opened (UTC)",
      width: "130px",
      sortValue: (p) => parseUtc(p.created_at).getTime(),
      exportValue: (p) => p.created_at,
      render: (p) => (
        <span className="tabular-nums text-muted">
          {fmtUtcDateTime(p.created_at)}
        </span>
      ),
    },
    {
      key: "title",
      header: "Title",
      width: "minmax(220px, 3fr)",
      sortValue: (p) => p.title,
      render: (p) => (
        <TelemetryLink
          to={{
            pathname: `/pull-requests/${encodeURIComponent(p.pr_url)}`,
            search,
          }}
          className="truncate font-medium text-primary hover:text-accent"
          onClick={(event) => event.stopPropagation()}
        >
          {p.title}
        </TelemetryLink>
      ),
    },
    {
      key: "head_branch",
      header: "Branch",
      width: "minmax(160px, 1.5fr)",
      sortValue: (p) => p.head_branch,
      render: (p) => (
        <span className="truncate font-mono text-[11.5px] text-muted">
          {p.head_branch}
        </span>
      ),
    },
    {
      key: "session_count",
      header: "Sessions",
      width: "80px",
      align: "right",
      sortValue: (p) => p.session_count,
      render: (p) => (
        <span className="tabular-nums">{p.session_count.toLocaleString()}</span>
      ),
    },
  ];
  if (showCost) {
    cols.push({
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (p) => p.cost_usd,
      render: (p) => (
        <span className="tabular-nums text-muted">{fmtUsd(p.cost_usd)}</span>
      ),
    });
  }
  if (import.meta.env.MODE !== "tour") cols.push({
    key: "github",
    header: "",
    width: "90px",
    align: "right",
    render: (p) => (
      <a
        href={p.pr_url}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={`Open PR #${p.number} on GitHub`}
        onClick={(e) => e.stopPropagation()}
        className="text-[12px] font-medium text-accent hover:underline"
      >
        GitHub ↗
      </a>
    ),
  });
  return cols;
}

const personColumn: Column<TicketSession> = {
  key: "user_email",
  header: "Person",
  width: "minmax(150px, 1.5fr)",
  sortValue: (s) => s.user_email,
  render: (s) => (
    <span className="truncate text-muted">{s.user_email.split("@")[0]}</span>
  ),
};

const branchColumn: Column<TicketSession> = {
  key: "branch",
  header: "Branch",
  width: "minmax(160px, 1.5fr)",
  sortValue: (s) => s.branch,
  render: (s) => (
    <span className="truncate font-mono text-[11.5px] text-muted">
      {s.branch}
    </span>
  ),
};

const prsColumn: Column<TicketSession> = {
  key: "pr_urls",
  header: "PRs",
  width: "120px",
  sortValue: (s) => s.pr_urls.length,
  exportValue: (s) => s.pr_urls.length,
  render: (s) =>
    s.pr_urls.length > 0 ? (
      <Badge tone="accent">
        opened {plural(s.pr_urls.length, "PR", "PRs")}
      </Badge>
    ) : (
      <Badge>no PR</Badge>
    ),
};

export function TicketDetail() {
  const { key = "" } = useParams();
  const { search } = useLocation();
  const navigate = useNavigate();
  const detail = useTicketDetail(key);
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const input = has("session-model-input");
  const output = has("session-model-output");
  const showCost = isAdmin && has("session-model-billing");
  usePageTitle(detail.data ? detail.data.key : "Ticket");

  if (detail.isLoading && !detail.data) return <ChartSkeleton height={320} />;
  if (detail.isError && !detail.data) {
    if (detail.error instanceof ApiError && detail.error.status === 404) {
      return <EmptyState label="Unknown ticket" />;
    }
    return <ErrorState label="Couldn't load ticket" />;
  }
  if (!detail.data) return <ErrorState label="Couldn't load ticket" />;

  const t = detail.data;
  const sessionCount = t.session_count.toLocaleString();

  return (
    <div className="flex w-full max-w-[1100px] flex-col gap-3.5">
      <div className="flex flex-col gap-2">
        <nav aria-label="Breadcrumb" className="text-[12px] text-muted">
          <TelemetryLink
            to={{ pathname: "/tickets", search }}
            className="hover:text-accent"
          >
            Tickets
          </TelemetryLink>
          <span aria-hidden="true"> › </span>
          <span className="font-mono text-[11.5px]">{t.key}</span>
        </nav>
        <div className="flex flex-wrap items-start gap-3">
          <h1 className="min-w-0 flex-1 text-[18px] font-semibold text-primary">
            {t.key} · {t.title}
          </h1>
          {t.jira_url && (
            <a
              href={t.jira_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-hairline px-2.5 py-1 text-[12px] font-medium text-accent hover:bg-card-alt"
            >
              Open in Jira ↗
            </a>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12px] text-muted">
          <span>
            {plural(t.pr_count, "PR", "PRs")} ·{" "}
            {plural(t.session_count, "session", "sessions")}
          </span>
          {t.repos.map((repo) => (
            <TelemetryLink
              key={repo}
              to={{
                pathname: `/repos/${encodeURIComponent(repo)}`,
                search,
              }}
              className="font-medium hover:text-accent"
            >
              {repo}
            </TelemetryLink>
          ))}
          {t.people.map((email) => (
            <TelemetryLink
              key={email}
              to={{
                pathname: `/users/${encodeURIComponent(email)}`,
                search,
              }}
              className="inline-flex items-center gap-1.5 rounded-full border border-hairline bg-card-alt px-2 py-0.5 hover:text-accent"
            >
              <Avatar
                email={email}
                name={email.split("@")[0] || email}
                size={16}
              />
              {email}
            </TelemetryLink>
          ))}
          {t.first_session_at && (
            <span>First session {fmtUtcDateTime(t.first_session_at)} UTC</span>
          )}
          {t.last_activity_at && (
            <span>Last activity {fmtUtcDateTime(t.last_activity_at)} UTC</span>
          )}
        </div>
      </div>

      {showCost && t.shared_session_count > 0 && (
        <div
          role="note"
          className="rounded-card border border-hairline bg-warning-bg px-4 py-2.5 text-[12px] text-primary"
        >
          Each session counts once here. The PR pages add up to{" "}
          {fmtUsd(t.pr_page_cost_sum_usd)} because they share sessions; the
          ticket&apos;s real total is {fmtUsd(t.cost_usd)}.
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        {showCost ? (
          <StatTile
            label="Cost"
            value={fmtUsd(t.cost_usd)}
            sub={`${plural(t.session_count, "session", "sessions")} · ${plural(t.pr_count, "PR", "PRs")}`}
          />
        ) : (
          <StatTile label="Sessions" value={sessionCount} />
        )}
        {(input || output) && <StatTile
          label={input && output ? "Tokens in / out" : input ? "Input tokens" : "Output tokens"}
          value={[
            input && fmtTokens(t.input_tokens),
            output && fmtTokens(t.output_tokens),
          ].filter(Boolean).join(" / ")}
        />}
        <StatTile
          label="Active time"
          value={fmtDuration(t.active_user_seconds + t.active_cli_seconds)}
          sub={`person ${fmtDuration(t.active_user_seconds)} · Claude ${fmtDuration(t.active_cli_seconds)}`}
        />
        <StatTile
          label="Prompts"
          value={t.prompts.toLocaleString()}
          sub={`${t.tool_calls.toLocaleString()} tool calls · ${t.api_errors.toLocaleString()} errors`}
        />
      </div>

      {has("sessions") && <TicketFlow
        sessions={t.sessions}
        pullRequests={has("pull-requests") ? t.pull_requests : []}
        showCost={showCost}
      />}

      {has("pull-requests") && <section
        aria-label="Pull requests"
        className="overflow-hidden rounded-card border border-hairline bg-card"
      >
        <div className="border-b border-hairline px-4 py-3">
          <h2 className="text-[13px] font-semibold text-primary">
            Pull requests
          </h2>
        </div>
        <DataTable
          ariaLabel="Ticket pull requests"
          className="!gap-0 [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
          columns={prColumns(search, showCost)}
          rows={t.pull_requests}
          defaultSort={{ key: "created_at", direction: "asc" }}
          rowKey={(p) => p.pr_url}
          onRowClick={(p) =>
            navigate({
              pathname: `/pull-requests/${encodeURIComponent(p.pr_url)}`,
              search,
            })
          }
          rowKeyboardNavigation={false}
          emptyLabel="No pull requests for this ticket"
        />
      </section>}

      <ModelsBreakdown models={t.models} showCost={showCost} />

      {has("sessions") && <SessionsTable
        rows={t.sessions}
        showCost={showCost}
        showSharedWith={false}
        description="Each session is counted once, however many of this ticket's PRs it backs."
        ariaLabel="Ticket sessions"
        emptyLabel="No sessions found for this ticket"
        afterStartColumns={[personColumn, branchColumn]}
        endColumns={[prsColumn]}
      />}
      {t.sessions.length !== t.sessions_total && (
        <p data-testid="sessions-capped" className="text-[11.5px] text-faint">
          Showing {t.sessions.length.toLocaleString()} of{" "}
          {t.sessions_total.toLocaleString()}
        </p>
      )}
    </div>
  );
}
