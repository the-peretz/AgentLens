import { Link, useLocation, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useSubagentType } from "../api/hooks";
import { GroupFilter } from "../components/GroupFilter";
import { ModelRowsTable } from "../components/subagents/ModelRowsTable";
import {
  EMBEDDED_TABLE,
  KindBadge,
  LaunchesTrend,
  Section,
  UserLink,
} from "../components/subagents/parts";
import { dur, num } from "../components/subagents/cells";
import { DataTable } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtDuration } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";

export function SubagentType() {
  const { type = "" } = useParams();
  const location = useLocation();
  const range = useDateRange();
  const { group } = useGroupFilter();
  const detail = useSubagentType(type, range, group ?? undefined);
  usePageTitle(type || "Subagent type");

  const back = (
    <div className="flex items-center justify-between">
      <Link
        to={{ pathname: "/subagents", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← Subagents
      </Link>
      <GroupFilter matchedCount={null} />
    </div>
  );
  const shell = (body: React.ReactNode) => (
    <div className="flex w-full max-w-[1300px] flex-col gap-3.5">
      {back}
      {body}
    </div>
  );

  if (detail.isLoading && !detail.data) return shell(<ChartSkeleton />);
  if (!detail.data) {
    if (detail.error instanceof ApiError && detail.error.status === 404)
      return shell(
        <EmptyState label="No subagent activity for this type in range" />,
      );
    return shell(<ErrorState label="Couldn't load subagent type" />);
  }

  const { kpis, trend, users, repos, models } = detail.data;
  return shell(
    <>
      <div className="flex items-center gap-2">
        <span className="font-mono text-[15px] font-semibold text-primary">
          {detail.data.type}
        </span>
        <KindBadge kind={detail.data.kind} />
      </div>
      <div
        role="region"
        aria-label="Subagent type KPIs"
        className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6"
      >
        <StatTile label="Launches" value={kpis.launches.toLocaleString()} />
        <StatTile label="Completed" value={kpis.completed.toLocaleString()} />
        <StatTile label="Users" value={kpis.users.toLocaleString()} />
        <StatTile label="Sessions" value={kpis.sessions.toLocaleString()} />
        <StatTile
          label="Avg duration"
          value={fmtDuration(kpis.avg_duration_s)}
        />
        <StatTile
          label="Total duration"
          value={fmtDuration(kpis.total_duration_s)}
        />
      </div>

      <LaunchesTrend data={trend} />

      <Section label="Users of this type">
        <DataTable
          ariaLabel="Users of this type"
          className={EMBEDDED_TABLE}
          columns={[
            {
              key: "user_email",
              header: "User",
              width: "minmax(220px, 1.5fr)",
              exportValue: (u) => u.user_email,
              render: (u) => (
                <UserLink
                  email={u.user_email}
                  name={u.user_name}
                  search={location.search}
                />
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
              key: "sessions",
              header: "Sessions",
              width: "90px",
              align: "right",
              sortValue: (u) => u.sessions,
              render: (u) => num(u.sessions),
            },
            {
              key: "avg_duration_s",
              header: "Avg duration",
              width: "110px",
              align: "right",
              sortValue: (u) => u.avg_duration_s,
              exportValue: (u) => u.avg_duration_s,
              render: (u) => dur(u.avg_duration_s),
            },
          ]}
          rows={users}
          defaultSort={{ key: "launches", direction: "desc" }}
          searchKeys={["user_email", "user_name"]}
          searchLabel="Search users"
          exportName={`subagent-type-users-${type}`}
          pageSize={25}
          rowKey={(u) => u.user_email}
        />
      </Section>

      <Section label="Repos">
        <DataTable
          ariaLabel="Repos"
          className={EMBEDDED_TABLE}
          columns={[
            {
              key: "repo",
              header: "Repo",
              width: "minmax(220px, 1fr)",
              exportValue: (r) => r.repo || "(unknown repo)",
              render: (r) =>
                r.repo ? (
                  <span className="truncate font-mono text-[12px]">
                    {r.repo}
                  </span>
                ) : (
                  <span className="text-faint">(unknown repo)</span>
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
          ]}
          rows={repos}
          defaultSort={{ key: "launches", direction: "desc" }}
          exportName={`subagent-type-repos-${type}`}
          pageSize={25}
          rowKey={(r) => r.repo}
        />
      </Section>

      <ModelRowsTable
        label="Models"
        rows={models}
        exportName={`subagent-type-models-${type}`}
      />
    </>,
  );
}
