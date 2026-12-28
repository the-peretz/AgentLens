import { useTelemetry } from "../lib/telemetry";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { ApiError } from "../api/client";
import { useTickets } from "../api/hooks";
import type { TicketRow } from "../api/types";
import { GroupFilter } from "../components/GroupFilter";
import { TicketKeyLink } from "../components/TicketKeyLink";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtDuration, fmtUsd, fmtUtcDate } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

const KEY_PATTERN = /^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$/;

function peopleLabel(people: string[]): string {
  if (people.length === 1) return people[0].split("@")[0];
  return `${people.length} people`;
}

function columns(showCost: boolean): Column<TicketRow>[] {
  const cols: Column<TicketRow>[] = [
    {
      key: "key",
      header: "Ticket",
      width: "110px",
      sortValue: (t) => t.key,
      exportValue: (t) => t.key,
      render: (t) => <TicketKeyLink ticketKey={t.key} />,
    },
    {
      key: "title",
      header: "Title",
      width: "minmax(220px, 2fr)",
      exportValue: (t) => t.title,
      render: (t) =>
        t.pr_count === 0 ? (
          <span className="text-muted">no PR in range</span>
        ) : (
          <span className="truncate">{t.title}</span>
        ),
    },
    {
      key: "pr_count",
      header: "PRs",
      width: "60px",
      align: "right",
      sortValue: (t) => t.pr_count,
      render: (t) => t.pr_count,
    },
    {
      key: "session_count",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (t) => t.session_count,
      render: (t) => t.session_count,
    },
    {
      key: "people",
      header: "People",
      width: "minmax(100px, 0.8fr)",
      exportValue: (t) => t.people.join(" "),
      render: (t) => <span className="truncate">{peopleLabel(t.people)}</span>,
    },
  ];
  if (showCost)
    cols.push({
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (t) => t.cost_usd,
      exportValue: (t) => t.cost_usd,
      render: (t) => fmtUsd(t.cost_usd),
    });
  cols.push(
    {
      key: "active_cli_seconds",
      header: "Active time",
      width: "110px",
      align: "right",
      sortValue: (t) => t.active_user_seconds + t.active_cli_seconds,
      exportValue: (t) => t.active_user_seconds + t.active_cli_seconds,
      render: (t) => fmtDuration(t.active_user_seconds + t.active_cli_seconds),
    },
    {
      key: "last_activity_at",
      header: "Last activity",
      width: "120px",
      sortValue: (t) => t.last_activity_at,
      exportValue: (t) => t.last_activity_at,
      render: (t) =>
        t.last_activity_at ? fmtUtcDate(t.last_activity_at.slice(0, 10)) : "—",
    },
  );
  return cols;
}

const FILTER_BOX =
  "flex items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 py-1.5 text-[12px] text-muted";

/** Waits for /api/me so the first request already carries the right sort. */
export function Tickets() {
  const { isLoading } = useViewer();
  usePageTitle("Tickets");
  if (isLoading) return <TableSkeleton rows={8} />;
  return <TicketsBody />;
}

function TicketsBody() {
  const range = useDateRange();
  const { group } = useGroupFilter();
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showCost = isAdmin && has("session-model-billing");
  const location = useLocation();
  const navigate = useNavigate();

  const [user, setUser] = useState("");
  const [repo, setRepo] = useState("");
  const [settled, setSettled] = useState({ user: "", repo: "" });
  useEffect(() => {
    const timeout = window.setTimeout(
      () => setSettled({ user: user.trim(), repo: repo.trim() }),
      300,
    );
    return () => window.clearTimeout(timeout);
  }, [user, repo]);

  const [query, setQuery] = useState("");
  const [badKey, setBadKey] = useState(false);

  const tickets = useTickets(
    range,
    {
      user: settled.user || undefined,
      repo: settled.repo || undefined,
      sort: showCost ? "cost_usd" : "last_activity_at",
    },
    group ?? undefined,
  );

  const submitSearch = () => {
    const key = query.trim();
    if (!KEY_PATTERN.test(key)) {
      setBadKey(true);
      return;
    }
    setBadKey(false);
    navigate({
      pathname: `/tickets/${encodeURIComponent(key)}`,
      search: location.search,
    });
  };

  const filters = (
    <div className="flex flex-wrap items-center gap-2">
      <label className={FILTER_BOX}>
        Person{" "}
        <input
          aria-label="Person filter"
          placeholder="Full email"
          value={user}
          onChange={(e) => setUser(e.target.value)}
          className="w-28 bg-transparent text-primary outline-none"
        />
      </label>
      <label className={FILTER_BOX}>
        Repo{" "}
        <input
          aria-label="Repo filter"
          placeholder="owner/repo"
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
          className="w-28 bg-transparent text-primary outline-none"
        />
      </label>
      <label className={FILTER_BOX}>
        <input
          aria-label="Search a ticket key"
          placeholder="Search a ticket key, e.g. DEMO-123"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setBadKey(false);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") submitSearch();
          }}
          className="w-56 bg-transparent text-primary outline-none"
        />
      </label>
      {badKey && (
        <span role="alert" className="text-[11.5px] text-faint">
          Enter a Jira key like DEMO-123
        </span>
      )}
      <div className="flex flex-1 justify-end">
        <GroupFilter matchedCount={null} />
      </div>
    </div>
  );
  const shell = (body: React.ReactNode) => (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      {filters}
      {body}
    </div>
  );

  if (tickets.isLoading && !tickets.data)
    return shell(<TableSkeleton rows={8} />);
  if (!tickets.data)
    return shell(
      <ErrorState
        label={
          tickets.error instanceof ApiError && tickets.error.status === 404
            ? `Unknown group: ${group}`
            : "Couldn't load tickets"
        }
      />,
    );

  const { summary, tickets: rows } = tickets.data;
  const noTicketPct =
    summary.sessions_in_range === 0
      ? "—"
      : `${Math.round((summary.sessions_without_ticket / summary.sessions_in_range) * 100)}%`;

  return shell(
    <>
      <div
        role="region"
        aria-label="Ticket summary"
        className="grid grid-cols-2 gap-3 lg:grid-cols-4"
      >
        <StatTile
          label="Tickets"
          value={summary.tickets.toLocaleString()}
          sub="with Claude work in range"
        />
        {showCost ? (
          <>
            <StatTile
              label="Cost"
              value={fmtUsd(summary.cost_usd)}
              sub="each session counted once"
            />
            <StatTile
              label="Median per ticket"
              value={fmtUsd(summary.median_cost_usd)}
            />
          </>
        ) : (
          <>
            <StatTile
              label="Sessions"
              value={summary.sessions.toLocaleString()}
            />
            <StatTile label="PRs" value={summary.pr_count.toLocaleString()} />
          </>
        )}
        <StatTile
          label="Sessions without a ticket"
          value={noTicketPct}
          sub="no key in branch or PR"
        />
      </div>
      {summary.tickets > rows.length && (
        <p className="text-[11.5px] text-faint">
          Showing {rows.length} of {summary.tickets} tickets
        </p>
      )}
      {rows.length === 0 ? (
        <EmptyState
          label={
            settled.user || settled.repo
              ? "No tickets match this person/repo filter in range."
              : "No tickets in range"
          }
          sub={
            settled.user || settled.repo
              ? "Use the full email or owner/repo."
              : undefined
          }
        />
      ) : (
        <DataTable
          ariaLabel="Tickets"
          columns={columns(showCost)}
          rows={rows}
          defaultSort={
            showCost
              ? { key: "cost_usd", direction: "desc" }
              : { key: "last_activity_at", direction: "desc" }
          }
          searchKeys={["key", "title"]}
          searchLabel="Filter tickets"
          exportName="tickets"
          pageSize={25}
          rowKey={(t) => t.key}
        />
      )}
    </>,
  );
}
