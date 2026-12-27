import { Link, useLocation, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useSubagentUser } from "../api/hooks";
import { ModelRowsTable } from "../components/subagents/ModelRowsTable";
import { UserTypesTable } from "../components/subagents/TypesTable";
import {
  EMBEDDED_TABLE,
  LaunchesTrend,
  Section,
} from "../components/subagents/parts";
import { num } from "../components/subagents/cells";
import { DataTable } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtDuration } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

export function SubagentUser() {
  const { email = "" } = useParams();
  const location = useLocation();
  const range = useDateRange();
  const detail = useSubagentUser(email, range);
  usePageTitle(email || "Subagent user");

  const shell = (body: React.ReactNode) => (
    <div className="flex w-full max-w-[1300px] flex-col gap-3.5">
      <Link
        to={{ pathname: "/subagents", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← Subagents
      </Link>
      {body}
    </div>
  );

  if (detail.isLoading && !detail.data) return shell(<ChartSkeleton />);
  if (!detail.data) {
    if (detail.error instanceof ApiError && detail.error.status === 404)
      return shell(
        <EmptyState label="No subagent activity for this user in range" />,
      );
    return shell(<ErrorState label="Couldn't load subagent activity" />);
  }

  const { kpis, trend, types, repos, models } = detail.data;
  const name = detail.data.user_name.trim() || detail.data.user_email;
  return shell(
    <>
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="text-[16px] font-semibold text-primary">{name}</span>
        <span className="font-mono text-[12px] text-faint">
          {detail.data.user_email}
        </span>
        <Link
          to={{
            pathname: `/users/${encodeURIComponent(detail.data.user_email)}`,
            search: location.search,
          }}
          className="text-[12px] text-faint hover:text-accent"
        >
          Full user activity →
        </Link>
      </div>
      <div
        role="region"
        aria-label="Subagent user KPIs"
        className="grid grid-cols-2 gap-3 sm:grid-cols-5"
      >
        <StatTile label="Launches" value={kpis.launches.toLocaleString()} />
        <StatTile label="Completed" value={kpis.completed.toLocaleString()} />
        <StatTile label="Sessions" value={kpis.sessions.toLocaleString()} />
        <StatTile
          label="Types used"
          value={kpis.distinct_types.toLocaleString()}
        />
        <StatTile
          label="Avg duration"
          value={fmtDuration(kpis.avg_duration_s)}
        />
      </div>

      <LaunchesTrend data={trend} />

      <Section label="Types used">
        <UserTypesTable
          types={types}
          search={location.search}
          exportName={`subagent-user-types-${email}`}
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
          exportName={`subagent-user-repos-${email}`}
          pageSize={25}
          rowKey={(r) => r.repo}
        />
      </Section>

      <ModelRowsTable
        label="Models"
        rows={models}
        exportName={`subagent-user-models-${email}`}
      />
    </>,
  );
}
