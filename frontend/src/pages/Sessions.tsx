import { useTelemetry } from "../lib/telemetry";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { ApiError, apiDownload } from "../api/client";
import { useGroups, useRecentSessions, useSessions } from "../api/hooks";
import type { SessionSummary } from "../api/types";
import { GroupFilter } from "../components/GroupFilter";
import { LiveBanner } from "../components/layout/LiveBanner";
import { Avatar } from "../components/ui/Avatar";
import { Badge } from "../components/ui/Badge";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import {
  fmtDuration,
  fmtRelative,
  fmtTokens,
  fmtUsd,
  parseUtc,
} from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

type Tab = "recent" | "history";

function displayName(session: SessionSummary): string {
  return (
    session.user_name.trim() ||
    session.user_email.split("@")[0] ||
    session.user_email
  );
}

function duration(session: SessionSummary): number | null {
  if (!session.started_at || !session.ended_at) return null;
  return (
    (parseUtc(session.ended_at).getTime() -
      parseUtc(session.started_at).getTime()) /
    1000
  );
}

function absoluteTime(timestamp: string | null): string {
  if (!timestamp) return "No start time recorded";
  return parseUtc(timestamp).toLocaleString();
}

function sessionColumns(
  search: string,
  degraded: boolean,
): Column<SessionSummary>[] {
  return [
    {
      key: "started_at",
      header: "Started",
      width: "100px",
      sortValue: (session) =>
        session.started_at ? parseUtc(session.started_at).getTime() : null,
      exportValue: (session) => absoluteTime(session.started_at),
      render: (session) => (
        <time
          title={absoluteTime(session.started_at)}
          className="text-[12px] text-muted"
        >
          {fmtRelative(session.started_at)}
        </time>
      ),
    },
    {
      key: "user_email",
      header: "User",
      width: "minmax(150px, 1.2fr)",
      exportValue: (session) => `${displayName(session)} ${session.user_email}`,
      render: (session) => (
        <span className="flex min-w-0 items-center gap-2">
          <Avatar
            email={session.user_email}
            name={displayName(session)}
            size={22}
          />
          <Link
            to={{
              pathname: `/sessions/${encodeURIComponent(session.session_id)}`,
              search,
            }}
            aria-label={`View session ${session.session_id}`}
            onClick={(event) => event.stopPropagation()}
            className="truncate font-medium text-primary hover:text-accent"
          >
            {displayName(session)}
          </Link>
        </span>
      ),
    },
    {
      key: "repo",
      header: "Repo @ branch",
      width: "minmax(200px, 1.6fr)",
      exportValue: (session) => `${session.repo} ${session.branch}`,
      render: (session) => (
        <span className="flex min-w-0 items-center gap-1.5">
          <span className="truncate rounded border border-hairline bg-card-alt px-1.5 py-px font-mono text-[11px] text-primary">
            {session.repo || "—"}
          </span>
          <span className="truncate font-mono text-[11px] text-faint">
            {session.branch || "—"}
          </span>
        </span>
      ),
    },
    {
      key: "model",
      header: "Model",
      width: "150px",
      render: (session) => (
        <span className="truncate font-mono text-[11px] text-muted">
          {session.model || "—"}
        </span>
      ),
    },
    {
      key: "duration",
      header: "Duration",
      width: "90px",
      align: "right",
      sortValue: duration,
      exportValue: (session) =>
        session.ended_at ? fmtDuration(duration(session)) : "active",
      render: (session) =>
        session.ended_at === null ? (
          <Badge tone="success">active</Badge>
        ) : (
          <span className="tabular-nums">{fmtDuration(duration(session))}</span>
        ),
    },
    {
      key: "prompts",
      header: "Prompts",
      width: "76px",
      align: "right",
      sortValue: (session) => session.prompts,
      exportValue: (session) => (degraded ? "—" : session.prompts),
      render: (session) => (
        <span className="tabular-nums">
          {degraded ? "—" : session.prompts.toLocaleString()}
        </span>
      ),
    },
    {
      key: "tool_calls",
      header: "Tools",
      width: "84px",
      align: "right",
      sortValue: (session) => session.tool_calls,
      exportValue: (session) => (degraded ? "—" : session.tool_calls),
      render: (session) => (
        <span className="tabular-nums">
          {degraded ? "—" : session.tool_calls.toLocaleString()}
        </span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (session) => session.cost_usd,
      exportValue: (session) => (degraded ? "—" : session.cost_usd),
      render: (session) => (
        <span className="tabular-nums font-medium text-primary">
          {degraded ? "—" : fmtUsd(session.cost_usd)}
        </span>
      ),
    },
    {
      key: "tokens",
      header: "Tokens",
      width: "84px",
      align: "right",
      sortValue: (session) => session.input_tokens + session.output_tokens,
      exportValue: (session) =>
        degraded ? "—" : session.input_tokens + session.output_tokens,
      render: (session) => (
        <span className="tabular-nums">
          {degraded
            ? "—"
            : fmtTokens(session.input_tokens + session.output_tokens)}
        </span>
      ),
    },
    {
      key: "api_errors",
      header: "Errors",
      width: "70px",
      align: "right",
      sortValue: (session) => session.api_errors,
      render: (session) =>
        session.api_errors > 0 ? (
          <Badge tone="danger">{session.api_errors.toLocaleString()}</Badge>
        ) : (
          <span className="tabular-nums text-faint">0</span>
        ),
    },
  ];
}

export function Sessions() {
  const range = useDateRange();
  const recent = useRecentSessions();
  const [searchParams] = useSearchParams();
  const [seedUser] = useState(() => searchParams.get("user")?.trim() ?? "");
  const [tab, setTab] = useState<Tab>(seedUser ? "history" : "recent");
  const [user, setUser] = useState(seedUser);
  const [repo, setRepo] = useState("");
  const [settledFilters, setSettledFilters] = useState({
    user: seedUser,
    repo: "",
  });
  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setSettledFilters({ user: user.trim(), repo: repo.trim() });
    }, 300);
    return () => window.clearTimeout(timeout);
  }, [user, repo]);
  const { group } = useGroupFilter();
  const groups = useGroups();
  const history = useSessions(range, {
    user: settledFilters.user || undefined,
    repo: settledFilters.repo || undefined,
    limit: 1000,
    enabled: tab === "history",
    group: group ?? undefined,
  });
  const location = useLocation();
  const navigate = useNavigate();
  usePageTitle("Sessions");
  const foundGroup = group
    ? groups.data?.groups.find((g) => g.name === group)
    : undefined;
  const matchedCount =
    group && foundGroup && tab === "history" && history.data
      ? {
          members: foundGroup.member_count,
          withTelemetry: new Set(history.data.sessions.map((s) => s.user_email))
            .size,
          truncated: history.data.sessions.length < history.data.total_sessions,
        }
      : null;

  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showTokens = has("session-input") || has("session-output");
  const showCost = isAdmin && has("session-billing");
  const query = tab === "recent" ? recent : history;
  const data = query.data;
  const degraded = tab === "recent" && Boolean(recent.data?.live_unavailable);
  const columns = sessionColumns(location.search, degraded).filter(
    (c) => (showCost || c.key !== "cost_usd") && (showTokens || c.key !== "tokens"),
  );

  const tokensLabel = !showTokens ? null :
    tab === "history"
      ? history.data
        ? `${fmtTokens(history.data.total_tokens)} tokens in range`
        : null
      : degraded
        ? "— tokens"
        : recent.data
          ? `${fmtTokens(
              recent.data.sessions.reduce(
                (sum, s) => sum + s.input_tokens + s.output_tokens,
                0,
              ),
            )} tokens`
          : null;

  const results =
    query.isLoading && !data ? (
      <TableSkeleton rows={8} />
    ) : query.isError && !data ? (
      <ErrorState
        label={
          tab === "history" &&
          query.error instanceof ApiError &&
          query.error.status === 404
            ? `Unknown group: ${group}`
            : "Couldn't load sessions"
        }
      />
    ) : !data ? (
      <ErrorState label="Couldn't load sessions" />
    ) : data.sessions.length === 0 ? (
      <EmptyState
        label={tab === "recent" ? "No recent sessions" : "No sessions in range"}
      />
    ) : (
      <DataTable
        columns={columns}
        rows={data.sessions}
        defaultSort={{ key: "started_at", direction: "desc" }}
        exportName="sessions"
        onExport={
          tab === "history"
            ? () =>
                apiDownload("/api/export/sessions", {
                  from: range.from,
                  to: range.to,
                  user: settledFilters.user || undefined,
                  repo: settledFilters.repo || undefined,
                  group: group ?? undefined,
                })
            : undefined
        }
        pageSize={25}
        rowKey={(session) => session.session_id}
        onRowClick={(session) =>
          navigate({
            pathname: `/sessions/${encodeURIComponent(session.session_id)}`,
            search: location.search,
          })
        }
        rowKeyboardNavigation={false}
        caption={
          tab === "recent"
            ? ["refreshes every 5 min", tokensLabel].filter(Boolean).join(" · ")
            : // `total_sessions` is a server-side COUNT over the full filtered
              [
                history.data &&
                  `${history.data.total_sessions} sessions in range`,
                tokensLabel,
              ]
                .filter(Boolean)
                .join(" · ")
        }
      />
    );

  return (
    <div className="flex w-full max-w-[1500px] flex-col gap-3.5">
      <LiveBanner visible={degraded} />
      <div className="flex flex-wrap items-center gap-2.5">
        <div
          role="tablist"
          aria-label="Session source"
          className="flex rounded-lg border border-hairline bg-surface p-0.5 text-[12px] font-medium"
        >
          <button
            type="button"
            role="tab"
            aria-selected={tab === "recent"}
            onClick={() => setTab("recent")}
            className={[
              "rounded-md px-3 py-1.5",
              tab === "recent" ? "bg-accent-bg text-accent" : "text-muted",
            ].join(" ")}
          >
            <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-success" />
            Recent (live)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "history"}
            onClick={() => setTab("history")}
            className={[
              "rounded-md px-3 py-1.5",
              tab === "history" ? "bg-accent-bg text-accent" : "text-muted",
            ].join(" ")}
          >
            History
          </button>
        </div>
        {tab === "history" && (
          <>
            <label className="flex items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 py-1.5 text-[12px] text-muted">
              User{" "}
              <input
                aria-label="User filter"
                value={user}
                onChange={(event) => setUser(event.target.value)}
                className="w-28 bg-transparent text-primary outline-none"
              />
            </label>
            <label className="flex items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 py-1.5 text-[12px] text-muted">
              Repo{" "}
              <input
                aria-label="Repo filter"
                value={repo}
                onChange={(event) => setRepo(event.target.value)}
                className="w-28 bg-transparent text-primary outline-none"
              />
            </label>
          </>
        )}
        <div className="flex flex-1 justify-end">
          <GroupFilter matchedCount={matchedCount} />
        </div>
      </div>
      {tab === "recent" && group && (
        <p className="text-[11.5px] text-faint">
          Recent sessions are fleet-wide — not group-scoped.
        </p>
      )}
      {results}
    </div>
  );
}
