import { useLocation, useNavigate } from "react-router";
import { ApiError, apiDownload } from "../api/client";
import { useSubagents } from "../api/hooks";
import type {
  SubagentRepoRow,
  SubagentTypeRow,
  SubagentUserRow,
} from "../api/types";
import { GroupFilter } from "../components/GroupFilter";
import { ModelRowsTable } from "../components/subagents/ModelRowsTable";
import {
  EMBEDDED_TABLE,
  KindBadge,
  LaunchesTrend,
  Section,
  TopModels,
  TypeLink,
  UserLink,
} from "../components/subagents/parts";
import { dur, num, typeHref, userHref } from "../components/subagents/cells";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { StatTile } from "../components/ui/StatTile";
import { ChartSkeleton, TableSkeleton } from "../components/ui/Skeletons";
import { fmtDuration, fmtPct } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";

function typeColumns(search: string): Column<SubagentTypeRow>[] {
  return [
    {
      key: "type",
      header: "Subagent type",
      width: "minmax(220px, 1.6fr)",
      exportValue: (t) => t.type,
      render: (t) => (
        <span className="flex min-w-0 items-center gap-2">
          <TypeLink type={t.type} search={search} />
          <KindBadge kind={t.kind} />
        </span>
      ),
    },
    {
      key: "launches",
      header: "Launches",
      width: "90px",
      align: "right",
      sortValue: (t) => t.launches,
      render: (t) => num(t.launches),
    },
    {
      key: "users",
      header: "Users",
      width: "70px",
      align: "right",
      sortValue: (t) => t.users,
      render: (t) => num(t.users),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (t) => t.sessions,
      render: (t) => num(t.sessions),
    },
    {
      key: "avg_duration_s",
      header: "Avg duration",
      width: "110px",
      align: "right",
      sortValue: (t) => t.avg_duration_s,
      exportValue: (t) => t.avg_duration_s,
      render: (t) => dur(t.avg_duration_s),
    },
    {
      key: "total_duration_s",
      header: "Total duration",
      width: "110px",
      align: "right",
      sortValue: (t) => t.total_duration_s,
      exportValue: (t) => t.total_duration_s,
      render: (t) => dur(t.total_duration_s),
    },
    {
      key: "top_models",
      header: "Top models",
      width: "minmax(200px, 1.6fr)",
      exportValue: (t) => t.top_models.map((m) => m.model).join(" "),
      render: (t) => <TopModels models={t.top_models} />,
    },
  ];
}

function userColumns(search: string): Column<SubagentUserRow>[] {
  return [
    {
      key: "user_email",
      header: "User",
      width: "minmax(220px, 1.5fr)",
      exportValue: (u) => `${u.user_name} ${u.user_email}`,
      render: (u) => (
        <UserLink email={u.user_email} name={u.user_name} search={search} />
      ),
    },
    {
      key: "launches",
      header: "Launches",
      width: "90px",
      align: "right",
      sortValue: (u) => u.launches,
      render: (u) => num(u.launches),
    },
    {
      key: "distinct_types",
      header: "Types",
      width: "70px",
      align: "right",
      sortValue: (u) => u.distinct_types,
      render: (u) => num(u.distinct_types),
    },
    {
      key: "top_type",
      header: "Top type",
      width: "minmax(180px, 1.2fr)",
      exportValue: (u) => u.top_type,
      render: (u) => <TypeLink type={u.top_type} search={search} />,
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (u) => u.sessions,
      render: (u) => num(u.sessions),
    },
  ];
}

const UNKNOWN_REPO = "(unknown repo)";

function repoColumns(search: string): Column<SubagentRepoRow>[] {
  return [
    {
      key: "repo",
      header: "Repo",
      width: "minmax(220px, 1.5fr)",
      exportValue: (r) => r.repo || UNKNOWN_REPO,
      render: (r) =>
        r.repo ? (
          <span className="truncate font-mono text-[12px] font-medium text-primary">
            {r.repo}
          </span>
        ) : (
          <span className="text-faint">{UNKNOWN_REPO}</span>
        ),
    },
    {
      key: "launches",
      header: "Launches",
      width: "90px",
      align: "right",
      sortValue: (r) => r.launches,
      render: (r) => num(r.launches),
    },
    {
      key: "users",
      header: "Users",
      width: "70px",
      align: "right",
      sortValue: (r) => r.users,
      render: (r) => num(r.users),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (r) => r.sessions,
      render: (r) => num(r.sessions),
    },
    {
      key: "top_type",
      header: "Top type",
      width: "minmax(180px, 1.2fr)",
      exportValue: (r) => r.top_type,
      render: (r) => <TypeLink type={r.top_type} search={search} />,
    },
  ];
}

export function Subagents() {
  const range = useDateRange();
  const { group } = useGroupFilter();
  const location = useLocation();
  const navigate = useNavigate();
  const subagents = useSubagents(range, group ?? undefined);
  usePageTitle("Subagents");

  const header = (
    <div className="flex justify-end">
      <GroupFilter matchedCount={null} />
    </div>
  );
  const shell = (body: React.ReactNode) => (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      {header}
      {body}
    </div>
  );

  if (subagents.isLoading && !subagents.data)
    return shell(
      <>
        <ChartSkeleton height={190} />
        <TableSkeleton rows={6} />
      </>,
    );
  if (!subagents.data)
    return shell(
      <ErrorState
        label={
          subagents.error instanceof ApiError && subagents.error.status === 404
            ? `Unknown group: ${group}`
            : "Couldn't load subagents"
        }
      />,
    );

  const { kpis, trend, by_type, by_user, by_repo, model_mix } = subagents.data;
  if (kpis.launches === 0 && by_type.length === 0 && model_mix.length === 0)
    return shell(
      <EmptyState
        label="No subagent data yet for this range"
        sub="Data may be absent until the nightly rollup has run for the selected range."
      />,
    );

  const serverExport = (view: string) =>
    group
      ? undefined
      : () =>
          apiDownload("/api/export/subagents", {
            from: range.from,
            to: range.to,
            view,
          });

  return shell(
    <>
      <div
        role="region"
        aria-label="Subagent KPIs"
        className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6"
      >
        <StatTile
          label="Launches"
          value={kpis.launches.toLocaleString()}
          sub={`${kpis.completed.toLocaleString()} completed`}
        />
        <StatTile
          label="Active users"
          value={kpis.active_users.toLocaleString()}
          sub="launched at least one"
        />
        <StatTile
          label="% of active users"
          value={
            kpis.pct_of_active_users === null
              ? "—"
              : `${kpis.pct_of_active_users.toFixed(1)}%`
          }
          sub="of users with sessions"
        />
        <StatTile
          label="Sessions with subagents"
          value={kpis.sessions_with_subagents.toLocaleString()}
        />
        <StatTile
          label="Avg duration"
          value={fmtDuration(kpis.avg_duration_s)}
          sub="completed launches"
        />
        <StatTile
          label="Estimated share of requests"
          value={fmtPct(kpis.estimated_share_of_requests)}
          sub={
            kpis.subagent_share_of_requests === null
              ? "inferred by time window"
              : `inferred by time window; subagents run ${fmtPct(kpis.subagent_share_of_requests)} of requests`
          }
        />
      </div>

      <LaunchesTrend data={trend} />

      <Section label="By subagent type">
        <DataTable
          ariaLabel="By subagent type"
          className={EMBEDDED_TABLE}
          columns={typeColumns(location.search)}
          rows={by_type}
          defaultSort={{ key: "launches", direction: "desc" }}
          searchKeys={["type"]}
          searchLabel="Search subagent types"
          exportName="subagent-types"
          onExport={serverExport("types")}
          pageSize={25}
          rowKey={(t) => t.type}
          onRowClick={(t) =>
            navigate({ pathname: typeHref(t.type), search: location.search })
          }
          rowKeyboardNavigation={false}
        />
      </Section>

      <Section label="By user">
        <DataTable
          ariaLabel="By user"
          className={EMBEDDED_TABLE}
          columns={userColumns(location.search)}
          rows={by_user}
          defaultSort={{ key: "launches", direction: "desc" }}
          searchKeys={["user_email", "user_name"]}
          searchLabel="Search users"
          exportName="subagent-users"
          onExport={serverExport("users")}
          pageSize={25}
          rowKey={(u) => u.user_email}
          onRowClick={(u) =>
            navigate({
              pathname: userHref(u.user_email),
              search: location.search,
            })
          }
          rowKeyboardNavigation={false}
        />
      </Section>

      <Section label="By repo">
        <DataTable
          ariaLabel="By repo"
          className={EMBEDDED_TABLE}
          columns={repoColumns(location.search)}
          rows={by_repo}
          defaultSort={{ key: "launches", direction: "desc" }}
          searchKeys={["repo", "top_type"]}
          searchLabel="Search repos"
          exportName="subagent-repos"
          onExport={serverExport("repos")}
          pageSize={25}
          rowKey={(r) => r.repo}
        />
      </Section>

      {kpis.model_mix_scope === "sessions_with_subagents" && (
        <p className="text-[11.5px] text-faint">
          Model mix is scoped to sessions that launched subagents while a group
          filter is active.
        </p>
      )}
      <ModelRowsTable
        label="Model mix"
        rows={model_mix}
        exportName="subagent-model-mix"
        onExport={serverExport("models")}
      />
    </>,
  );
}
