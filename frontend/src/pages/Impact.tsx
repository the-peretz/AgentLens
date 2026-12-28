import { TelemetryLink } from "../components/TelemetryLink";
import { useTelemetry } from "../lib/telemetry";
import { useLocation, useNavigate } from "react-router";
import { useImpact, usePullRequests } from "../api/hooks";
import type { ImpactResponse, ImpactUserRow } from "../api/types";
import { ClaudePrsImpactCard } from "../components/ClaudePrsImpactCard";
import { PrReturn } from "../components/PrReturn";
import { useViewer } from "../lib/viewer";
import { ClaudePrsQuery } from "../components/ClaudePrsQuery";
import { DivergingBars } from "../components/charts/DivergingBars";
import { Avatar } from "../components/ui/Avatar";
import { BarInCell } from "../components/ui/BarInCell";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import {
  ChartSkeleton,
  StatTileRowSkeleton,
  TableSkeleton,
} from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtPct } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

function formatNumber(value: number): string {
  return value.toLocaleString("en-US");
}

function emailLocalPart(email: string): string {
  return email.split("@", 1)[0] || email;
}

function acceptRateColor(rate: number): string {
  if (rate >= 0.85) return "var(--green)";
  if (rate >= 0.7) return "var(--amber)";
  return "var(--red)";
}

function impactColumns(search: string): Column<ImpactUserRow>[] {
  return [
    {
      key: "user_email",
      header: "User",
      width: "minmax(240px, 1.5fr)",
      exportValue: (user) => user.user_email,
      render: (user) => {
        return (
          <TelemetryLink
            to={{
              pathname: `/users/${encodeURIComponent(user.user_email)}`,
              search,
            }}
            aria-label={user.user_email}
            className="flex min-w-0 items-center gap-2.5"
            onClick={(event) => event.stopPropagation()}
          >
            <Avatar email={user.user_email} />
            <span className="truncate font-medium text-primary">
              {emailLocalPart(user.user_email)}
            </span>
          </TelemetryLink>
        );
      },
    },
    {
      key: "loc_added",
      header: "LoC added",
      width: "110px",
      align: "right",
      sortValue: (user) => user.loc_added,
      exportValue: (user) => user.loc_added,
      render: (user) => (
        <span className="tabular-nums font-medium text-success">
          +{formatNumber(user.loc_added)}
        </span>
      ),
    },
    {
      key: "commits",
      header: "Commits",
      width: "90px",
      align: "right",
      sortValue: (user) => user.commits,
      exportValue: (user) => user.commits,
      render: (user) => (
        <span className="tabular-nums text-primary">
          {formatNumber(user.commits)}
        </span>
      ),
    },
    {
      key: "prs",
      header: "PRs",
      width: "70px",
      align: "right",
      sortValue: (user) => user.prs,
      exportValue: (user) => user.prs,
      render: (user) => (
        <span className="tabular-nums text-primary">
          {formatNumber(user.prs)}
        </span>
      ),
    },
    {
      key: "active_user_seconds",
      header: "Active hours",
      width: "110px",
      align: "right",
      sortValue: (user) => user.active_user_seconds,
      exportValue: (user) => `${(user.active_user_seconds / 3600).toFixed(1)}h`,
      render: (user) => (
        <span className="tabular-nums text-muted">
          {(user.active_user_seconds / 3600).toFixed(1)}h
        </span>
      ),
    },
    {
      key: "accept_rate",
      header: "Edit accept-rate",
      width: "minmax(170px, 1fr)",
      sortValue: (user) => user.accept_rate,
      exportValue: (user) => fmtPct(user.accept_rate),
      render: (user) => {
        const color = acceptRateColor(user.accept_rate);
        return (
          <BarInCell
            fraction={user.accept_rate}
            color={color}
            label={fmtPct(user.accept_rate)}
          />
        );
      },
    },
  ];
}

function DailyChart({ data }: { data: ImpactResponse["daily"] }) {
  const rows = data.map((day) => ({ ...day }));
  return (
    <Card
      title="Daily code churn"
      actions={
        <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 text-[11px] text-muted">
          <span>LoC added ↑ / removed ↓</span>
          <span className="flex items-center gap-1">
            <i
              aria-hidden
              className="h-2 w-2 rounded-sm bg-success opacity-70"
            />
            Added
          </span>
          <span className="flex items-center gap-1">
            <i
              aria-hidden
              className="h-2 w-2 rounded-sm bg-danger opacity-70"
            />
            Removed
          </span>
          <span className="flex items-center gap-1">
            <i aria-hidden className="h-0.5 w-2.5 bg-[var(--c2)]" />
            Commits
          </span>
          <span className="flex items-center gap-1">
            <i aria-hidden className="h-0.5 w-2.5 bg-[var(--c3)]" />
            PRs
          </span>
        </div>
      }
    >
      <DivergingBars
        up={rows}
        down={rows}
        upKey="loc_added"
        downKey="loc_removed"
        overlays={[
          { key: "commits", label: "Commits", color: "var(--c2)" },
          { key: "prs", label: "PRs", color: "var(--c3)" },
        ]}
      />
      <table className="sr-only" aria-label="Daily code churn chart data">
        <thead>
          <tr>
            <th>Date</th>
            <th>LoC added</th>
            <th>LoC removed</th>
            <th>Commits</th>
            <th>PRs</th>
          </tr>
        </thead>
        <tbody>
          {data.map((day) => (
            <tr key={day.date}>
              <td>{day.date}</td>
              <td>{day.loc_added}</td>
              <td>{day.loc_removed}</td>
              <td>{day.commits}</td>
              <td>{day.prs}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function hasNoImpactData(data: ImpactResponse): boolean {
  return (
    data.daily.length === 0 &&
    data.users.length === 0 &&
    Object.values(data.totals).every((total) => total === 0)
  );
}

const IMPACT_SUB =
  "edit accept-rate is the trust metric — accepted vs rejected AI edits";

/** Title node for the joined toolbar row (Impact.dc.html:88-97: title + sub + flex:1 spacer + Export on ONE row). */
function ImpactToolbarTitle() {
  return (
    <>
      <h2 className="whitespace-nowrap text-[13px] font-semibold text-primary">
        Per-user impact
      </h2>
      <span className="text-[11.5px] text-faint">{IMPACT_SUB}</span>
    </>
  );
}

export function Impact() {
  const { isAdmin } = useViewer();
  const range = useDateRange();
  const location = useLocation();
  const navigate = useNavigate();
  const { has } = useTelemetry();
  const showCost = isAdmin && has("session-model-billing");
  const impact = useImpact(range);
  const pullRequests = usePullRequests(range);
  usePageTitle("Impact");

  const prsCard = has("pull-requests") && (
    <ClaudePrsQuery query={pullRequests}>
      {(data) => (
        <>
          <ClaudePrsImpactCard data={data} />
          {showCost && <PrReturn summary={data.summary} />}
        </>
      )}
    </ClaudePrsQuery>
  );
  if (!has("impact")) return prsCard;
  if (impact.isLoading && !impact.data) {
    return (
      <>
        <StatTileRowSkeleton count={4} />
        <ChartSkeleton />
        <TableSkeleton rows={8} />
      </>
    );
  }
  if (impact.isError && !impact.data)
    return <ErrorState label="Couldn't load impact data" />;
  if (!impact.data) return <ErrorState label="Couldn't load impact data" />;
  if (hasNoImpactData(impact.data))
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <EmptyState label="No impact data in range" />
        {prsCard}
      </div>
    );

  const { totals, daily, users } = impact.data;
  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label="Lines added"
          value={
            <span className="text-success">
              +{formatNumber(totals.loc_added)}
            </span>
          }
        />
        <StatTile
          label="Lines removed"
          value={
            <span className="text-danger">
              −{formatNumber(totals.loc_removed)}
            </span>
          }
        />
        <StatTile label="Commits" value={formatNumber(totals.commits)} />
        <StatTile label="Pull requests" value={formatNumber(totals.prs)} />
      </div>

      {prsCard}

      {daily.length === 0 ? (
        <EmptyState label="No daily impact data in range" />
      ) : (
        <DailyChart data={daily} />
      )}

      <section
        aria-label="Per-user impact"
        className="overflow-hidden rounded-card border border-hairline bg-card"
      >
        {users.length === 0 ? (
          <>
            <div className="border-b border-hairline px-4 py-3">
              <h2 className="text-[13px] font-semibold text-primary">
                Per-user impact
              </h2>
              <p className="mt-0.5 text-[11.5px] text-faint">{IMPACT_SUB}</p>
            </div>
            <EmptyState label="No user impact in range" />
          </>
        ) : (
          <DataTable
            ariaLabel="Per-user impact"
            toolbarLeading={<ImpactToolbarTitle />}
            className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-[13px] [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
            columns={impactColumns(location.search)}
            rows={users}
            defaultSort={{ key: "loc_added", direction: "desc" }}
            searchKeys={["user_email"]}
            searchLabel="Search users"
            exportName="impact"
            pageSize={25}
            rowKey={(user) => user.user_email}
            onRowClick={has("users") ? (user) =>
              navigate({
                pathname: `/users/${encodeURIComponent(user.user_email)}`,
                search: location.search,
              }) : undefined
            }
            rowKeyboardNavigation={false}
            emptyLabel="No user impact matches your search"
          />
        )}
      </section>
    </div>
  );
}
