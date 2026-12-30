import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation, useNavigate } from "react-router";
import { ApiError, apiDownload } from "../api/client";
import { useGroups, useModelMix, useUsers } from "../api/hooks";
import type { ModelMixRow, UserSummary, UsersSort } from "../api/types";
import { GroupFilter } from "../components/GroupFilter";
import { ModelMixBar } from "../components/ModelMixBar";
import { Avatar } from "../components/ui/Avatar";
import { Badge } from "../components/ui/Badge";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { fmtRelative, fmtTokens, fmtUsd, parseUtc } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function displayName(user: UserSummary): string {
  return (
    user.user_name.trim() || user.user_email.split("@")[0] || user.user_email
  );
}

/**
 * The Model column's mix data comes from a second, non-critical query
 * (`useModelMix`) that the page does not block on — the roster itself must
 * still render from `useUsers` while the mix is loading or has failed. So
 * the three states below are surfaced PER CELL rather than as a page-level
 * early return: "loading"/"error" must never be confused with "ready" rows
 * that genuinely have zero model requests, which would otherwise render the
 * exact same "—" placeholder as the two non-ready states.
 */
type ModelMixState = "loading" | "error" | "ready";

function userColumns(
  search: string,
  mixByEmail: Map<string, ModelMixRow>,
  mixState: ModelMixState,
): Column<UserSummary>[] {
  return [
    {
      key: "user_email",
      header: "User",
      width: "minmax(220px, 1.6fr)",
      exportValue: (user) => `${displayName(user)} ${user.user_email}`,
      render: (user) => (
        <span className="flex min-w-0 items-center gap-2.5">
          <Avatar email={user.user_email} name={displayName(user)} />
          <span className="flex min-w-0 flex-col gap-px">
            <Link
              to={{
                pathname: `/users/${encodeURIComponent(user.user_email)}`,
                search,
              }}
              className="truncate font-medium text-primary hover:text-accent"
              onClick={(event) => event.stopPropagation()}
            >
              {displayName(user)}
            </Link>
            <span className="truncate font-mono text-[11px] text-faint">
              {user.user_email}
            </span>
          </span>
        </span>
      ),
    },
    {
      key: "last_seen",
      header: "Last seen",
      width: "110px",
      sortValue: (user) =>
        user.last_seen ? parseUtc(user.last_seen).getTime() : null,
      exportValue: (user) => fmtRelative(user.last_seen),
      render: (user) => (
        <span className="text-[12px] text-muted">
          {fmtRelative(user.last_seen)}
        </span>
      ),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (user) => user.sessions,
      render: (user) => (
        <span className="tabular-nums">{user.sessions.toLocaleString()}</span>
      ),
    },
    {
      key: "prompts",
      header: "Prompts",
      width: "90px",
      align: "right",
      sortValue: (user) => user.prompts,
      render: (user) => (
        <span className="tabular-nums">{user.prompts.toLocaleString()}</span>
      ),
    },
    {
      key: "subagents",
      header: "Subagents",
      width: "100px",
      align: "right",
      sortValue: (user) => user.subagents,
      render: (user) => (
        <span className="tabular-nums">{user.subagents.toLocaleString()}</span>
      ),
    },
    {
      key: "tool_calls",
      header: "Tool calls",
      width: "100px",
      align: "right",
      sortValue: (user) => user.tool_calls,
      render: (user) => (
        <span className="tabular-nums">{user.tool_calls.toLocaleString()}</span>
      ),
    },
    {
      key: "model",
      header: "Model",
      width: "200px",
      render: (row) => {
        if (mixState === "loading")
          return (
            <span className="text-xs text-faint" aria-busy="true">
              loading…
            </span>
          );
        if (mixState === "error")
          return (
            <span
              className="text-xs text-danger"
              title="Couldn't load model usage"
            >
              unavailable
            </span>
          );
        const mix = mixByEmail.get(row.user_email);
        if (!mix || !mix.requests)
          return <span className="text-xs text-faint">—</span>;
        return (
          <div className="flex flex-col gap-0.5">
            <div className="flex items-center gap-2">
              <ModelMixBar families={mix.families} total={mix.requests} />
              <span className="whitespace-nowrap text-xs">
                {mix.primary_family} {Math.round(mix.primary_share * 100)}%
              </span>
            </div>
            {/* Its own row, not inline beside the bar: squeezed onto the bar's
                line the label truncated mid-word and collided with the next
                column. */}
            {mix.stale_requests > 0 && (
              <span
                className="w-fit"
                title={`${mix.stale_requests.toLocaleString()} of ${mix.requests.toLocaleString()} requests used an outdated model version`}
              >
                <Badge tone="warning">outdated</Badge>
              </span>
            )}
            {/* `consistency` is null (not 0.0) until the nightly rollup or a
                backfill populates daily_user_model_consistency for this user —
                render nothing rather than asserting "0% single-model". */}
            {mix.consistency && (
              <span className="text-[11px] text-faint">
                {Math.round(mix.consistency.consistency * 100)}% single-model
                sessions
              </span>
            )}
          </div>
        );
      },
      ...(mixState === "ready" && {
        sortValue: (row: UserSummary) =>
          mixByEmail.get(row.user_email)?.primary_share ?? null,
      }),
      exportValue: (row) => {
        if (mixState !== "ready") return "";
        const mix = mixByEmail.get(row.user_email);
        return mix
          ? `${mix.primary_family} ${Math.round(mix.primary_share * 100)}%`
          : "";
      },
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "110px",
      align: "right",
      sortValue: (user) => user.cost_usd,
      exportValue: (user) => user.cost_usd,
      render: (user) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtUsd(user.cost_usd)}
        </span>
      ),
    },
    {
      key: "tokens",
      header: "Tokens",
      width: "90px",
      align: "right",
      sortValue: (user) => user.tokens,
      exportValue: (user) => user.tokens,
      render: (user) => (
        <span className="tabular-nums">{fmtTokens(user.tokens)}</span>
      ),
    },
    {
      key: "api_errors",
      header: "API errors",
      width: "90px",
      align: "right",
      sortValue: (user) => user.api_errors,
      render: (user) =>
        user.api_errors > 0 ? (
          <Badge tone="danger" className="tabular-nums">
            {user.api_errors.toLocaleString()}
          </Badge>
        ) : (
          <span className="tabular-nums text-faint">0</span>
        ),
    },
  ];
}

function UsersTable({ isAdmin }: { isAdmin: boolean }) {
  const range = useDateRange();
  const usersSort: UsersSort = isAdmin ? "cost_usd" : "sessions";
  const { group } = useGroupFilter();
  const users = useUsers(range, usersSort, 1000, group ?? undefined);
  const groups = useGroups();
  const modelMix = useModelMix(range);
  const navigate = useNavigate();
  const location = useLocation();
  const foundGroup = group
    ? groups.data?.groups.find((g) => g.name === group)
    : undefined;
  const matchedCount =
    group && foundGroup && users.data
      ? {
          members: foundGroup.member_count,
          withTelemetry: users.data.users.length,
        }
      : null;
  const mixByEmail = new Map(
    (modelMix.data?.users ?? []).map((row) => [row.user_email, row]),
  );
  const mixState: ModelMixState =
    modelMix.isLoading && !modelMix.data
      ? "loading"
      : modelMix.isError && !modelMix.data
        ? "error"
        : "ready";
  const { has } = useTelemetry();
  const columns = userColumns(location.search, mixByEmail, mixState).filter(
    (column) => (isAdmin || column.key !== "cost_usd") &&
      (has("session-counts") || column.key !== "sessions") &&
      (has("errors") || column.key !== "api_errors") &&
      (has("input") || has("output") || column.key !== "tokens") &&
      (has("prompts") || column.key !== "prompts") &&
      (has("tool-calls") || column.key !== "tool_calls") &&
      (has("subagents") || column.key !== "subagents") &&
      (has("user-models") || column.key !== "model"),
  );

  if (users.isLoading && !users.data)
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3">
        <div className="flex justify-end">
          <GroupFilter matchedCount={matchedCount} />
        </div>
        <TableSkeleton rows={8} />
      </div>
    );
  if (users.isError && !users.data)
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3">
        {/* Rendered even on error (and NOT disabled) -- a typo'd group name
            must be recoverable by picking a different option, not just by
            hand-editing the URL. */}
        <div className="flex justify-end">
          <GroupFilter matchedCount={matchedCount} />
        </div>
        {/* Distinct from a generic fetch failure: a 404 here means the
            group name itself is unknown (a typo), not a data outage. */}
        <ErrorState
          label={
            users.error instanceof ApiError && users.error.status === 404
              ? `Unknown group: ${group}`
              : "Couldn't load users"
          }
        />
      </div>
    );
  if (!users.data)
    return (
      <div className="w-full max-w-[1400px]">
        <ErrorState label="Couldn't load users" />
      </div>
    );
  if (users.data.users.length === 0)
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3">
        <div className="flex justify-end">
          <GroupFilter matchedCount={matchedCount} />
        </div>
        <EmptyState label="No users in range" />
      </div>
    );

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3">
      <div className="flex justify-end">
        <GroupFilter matchedCount={matchedCount} />
      </div>
      <DataTable
        columns={columns}
        rows={users.data.users}
        defaultSort={{ key: usersSort, direction: "desc" }}
        pageSize={15}
        searchKeys={["user_email"]}
        searchLabel="Search users"
        exportName="users"
        onExport={() =>
          apiDownload("/api/export/users", {
            from: range.from,
            to: range.to,
            sort: usersSort,
            group: group ?? undefined,
          })
        }
        rowKey={(user) => user.user_email}
        onRowClick={(user) =>
          navigate({
            pathname: `/users/${encodeURIComponent(user.user_email)}`,
            search: location.search,
          })
        }
        emptyLabel="No users match your search"
        caption={[
          isAdmin && fmtUsd(users.data.totals.cost_usd),
          (has("input") || has("output")) && `${fmtTokens(users.data.totals.tokens)} tokens in range`,
        ].filter(Boolean).join(" · ")}
      />
    </div>
  );
}

export function Users() {
  const { isAdmin, isLoading } = useViewer();
  const { has } = useTelemetry();
  usePageTitle("Users");

  if (isLoading)
    return (
      <div className="w-full max-w-[1400px]">
        <TableSkeleton rows={8} />
      </div>
    );

  return <UsersTable isAdmin={isAdmin && has("billing")} />;
}
