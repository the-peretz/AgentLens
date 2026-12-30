import { TelemetryLink } from "../components/TelemetryLink";
import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation } from "react-router";
import { ApiError } from "../api/client";
import { useGroups, useOverview, useOverviewToday, useTelemetryCoverage } from "../api/hooks";
import type { OverviewResponse, TopModel, TopSkill } from "../api/types";
import { Card } from "../components/ui/Card";
import { StatTile } from "../components/ui/StatTile";
import { BarInCell } from "../components/ui/BarInCell";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { StatTileRowSkeleton, ChartSkeleton } from "../components/ui/Skeletons";
import { AreaTrend } from "../components/charts/AreaTrend";
import { Bars } from "../components/charts/Bars";
import { chartColor } from "../components/charts/chartTheme";
import { LiveBanner } from "../components/layout/LiveBanner";
import { OperationsPanel } from "../components/OperationsPanel";
import { NativeActivity } from "../components/NativeActivity";
import { DashboardViews } from "../components/DashboardViews";
import { storageKey } from "../lib/dashboardViews";
import { GroupFilter } from "../components/GroupFilter";
import { presetRange, useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";
import { fmtUsd, fmtPct, fmtRelative, fmtTokens } from "../lib/format";

/** Days in the range, both ends included, that have completed (UTC). */
function completedDays(from: string, to: string): number {
  const yesterday = presetRange(1).from;
  const last = to < yesterday ? to : yesterday;
  return Math.max(0, (Date.parse(last) - Date.parse(from)) / 86_400_000 + 1);
}

export function Overview() {
  usePageTitle("Overview");

  const viewer = useViewer();
  const { has, supports } = useTelemetry();
  const counts = has("session-counts");
  const errors = has("errors");
  const billing = viewer.isAdmin && has("billing");
  const kpis = counts || billing || has("input") || has("output") ||
    has("desktop-input") || has("desktop-output") || (errors && has("models")) ||
    (has("users") && has("subagents"));
  const models = has("models");
  const skills = has("skills");
  const { isAdmin, demo } = viewer;
  const key = storageKey(viewer);
  const range = useDateRange();
  const location = useLocation();
  const coverage = useTelemetryCoverage(range);
  const data = coverage.data;
  const days = completedDays(range.from, range.to);
  const { group } = useGroupFilter();
  const groups = useGroups();

  const today = useOverviewToday();
  const overview = useOverview(range, group ?? undefined);

  const todayDegraded =
    (today.data?.live_unavailable ?? false) || today.isError;

  const foundGroup = group
    ? groups.data?.groups.find((g) => g.name === group)
    : undefined;
  const matchedCount =
    counts && group && foundGroup && overview.data
      ? {
          members: foundGroup.member_count,
          withTelemetry: overview.data.kpis.active_users_30d,
        }
      : null;

  return (
    <DashboardViews
      key={key}
      viewerKey={key}
      checkingCoverage={coverage.isLoading}
      coverageFailed={coverage.isError}
      filter={
        <div className="flex flex-col items-end gap-1">
          <GroupFilter matchedCount={matchedCount} />
          {matchedCount && (
            <span className="text-[10.5px] text-faint">
              "with telemetry" = active in the last 30 days, not necessarily the
              viewed range
            </span>
          )}
        </div>
      }
    >
      {{
        native: data && (data.receiver_enabled || Object.values(data.native).some(s => s.latest_at)) && (
          <NativeActivity data={data} />
        ),
        today: counts && (
          <>
            <LiveBanner visible={todayDegraded} />
            {group && (
              <p className="text-[11.5px] text-faint">
                "Today" figures are fleet-wide — not group-scoped.
              </p>
            )}

            {/* "Today" strip */}
            {today.isLoading ? (
              <StatTileRowSkeleton count={3} />
            ) : (
              <div className="grid grid-cols-3 gap-3">
                <StatTile
                  label="Active users today"
                  value={
                    todayDegraded ? "—" : (today.data?.active_users ?? "—")
                  }
                  sub={
                    demo
                      ? "Simulated activity"
                      : today.data
                        ? `as of ${fmtRelative(today.data.as_of)} · live, ~5 min cache`
                        : undefined
                  }
                  live
                  liveDegraded={todayDegraded}
                />
                <StatTile
                  label="Sessions today"
                  value={todayDegraded ? "—" : (today.data?.sessions ?? "—")}
                  sub={
                    demo
                      ? "Simulated activity"
                      : today.data
                        ? `as of ${fmtRelative(today.data.as_of)} · live, ~5 min cache`
                        : undefined
                  }
                  live
                  liveDegraded={todayDegraded}
                />
                {billing && (
                  <StatTile
                    label="Cost today"
                    value={todayDegraded ? "—" : fmtUsd(today.data?.cost_usd)}
                    sub={
                      demo
                        ? "Simulated activity"
                        : today.data
                          ? `as of ${fmtRelative(today.data.as_of)} · live, ~5 min cache`
                          : undefined
                    }
                    live
                    liveDegraded={todayDegraded}
                  />
                )}
              </div>
            )}
          </>
        ),
        operations: isAdmin && <OperationsPanel />,

        kpis: !kpis ? null : overview.isLoading ? (
          <StatTileRowSkeleton count={isAdmin ? 8 : 7} />
        ) : overview.isError || !overview.data ? (
          <ErrorState
            label={
              overview.error instanceof ApiError &&
              overview.error.status === 404
                ? `Unknown group: ${group}`
                : "Couldn't load KPI data"
            }
          />
        ) : (
          <OverviewKpiRow data={overview.data} days={days} isAdmin={isAdmin} />
        ),

        charts: (billing || errors) && (
          <div
            className={
              billing && errors
                ? "grid grid-cols-[3fr_2fr] gap-3"
                : "grid grid-cols-1 gap-3"
            }
          >
            {billing && (
              <Card
                title="Cost trend"
                actions={
                  <span className="text-[11.5px] text-faint">
                    daily spend, USD
                  </span>
                }
              >
                {overview.isLoading ? (
                  <ChartSkeleton height={190} />
                ) : overview.isError || !overview.data ? (
                  <ErrorState label="Couldn't load cost data" />
                ) : overview.data.cost_trend.length === 0 ? (
                  <EmptyState label="No cost data in range" />
                ) : (
                  <figure className="m-0">
                    <AreaTrend
                      data={overview.data.cost_trend.map((p) => ({
                        date: p.date,
                        value: p.cost_usd,
                      }))}
                      formatValue={(n) => fmtUsd(n, { decimals: 0 })}
                    />
                    <ul className="sr-only" aria-label="Daily cost data">
                      {overview.data.cost_trend.map((p) => (
                        <li key={p.date}>
                          {p.date}: {fmtUsd(p.cost_usd)}
                        </li>
                      ))}
                    </ul>
                  </figure>
                )}
              </Card>
            )}
            {errors && <Card
              title="API errors"
              actions={
                <span className="text-[11.5px] text-faint">per day</span>
              }
            >
              {overview.isLoading ? (
                <ChartSkeleton height={190} />
              ) : overview.isError || !overview.data ? (
                <ErrorState label="Couldn't load error data" />
              ) : overview.data.error_trend.length === 0 ? (
                <EmptyState label="No error data in range" />
              ) : (
                <figure className="m-0">
                  <Bars
                    data={overview.data.error_trend.map((p) => ({ ...p }))}
                    dataKey="api_errors"
                    colorForRow={(row, defaultColor) => {
                      const v = row.api_errors as number;
                      if (v >= 30) return "var(--red)";
                      if (v >= 12) return "var(--amber)";
                      return defaultColor;
                    }}
                  />
                  <ul className="sr-only" aria-label="Daily API error data">
                    {overview.data.error_trend.map((p) => (
                      <li key={p.date}>
                        {p.date}: {p.api_errors.toLocaleString()} errors
                      </li>
                    ))}
                  </ul>
                </figure>
              )}
            </Card>}
          </div>
        ),
        rankings: (models || skills) && (
          <div className={models && skills ? "grid grid-cols-2 gap-3" : "grid gap-3"}>
            {models && <Card
              title="Top models"
              actions={
                supports("/usage") && <Link to={{ pathname: "/usage", search: location.search }} className="text-[11.5px] text-accent">
                  View usage →
                </Link>
              }
            >
              {overview.isLoading ? (
                <ChartSkeleton height={140} />
              ) : overview.isError || !overview.data ? (
                <ErrorState label="Couldn't load model usage" />
              ) : overview.data.top_models === undefined ? (
                <EmptyState label="Not group-scoped — model usage is fleet-wide only" />
              ) : overview.data.top_models.length === 0 ? (
                <EmptyState label="No model usage in range" />
              ) : (
                <TopModelsList
                  models={overview.data.top_models}
                  isAdmin={isAdmin && has("model-billing")}
                />
              )}
            </Card>}
            {skills && <Card
              title="Top skills"
              actions={
                <Link to={{ pathname: "/skills", search: location.search }} className="text-[11.5px] text-accent">
                  All skills →
                </Link>
              }
            >
              {overview.isLoading ? (
                <ChartSkeleton height={140} />
              ) : overview.isError || !overview.data ? (
                <ErrorState label="Couldn't load skill invocations" />
              ) : overview.data.top_skills.length === 0 ? (
                <EmptyState label="No skill invocations in range" />
              ) : (
                <TopSkillsList skills={overview.data.top_skills} />
              )}
            </Card>}
          </div>
        ),
      }}
    </DashboardViews>
  );
}

function OverviewKpiRow({
  data,
  days,
  isAdmin,
}: {
  data: OverviewResponse;
  days: number;
  isAdmin: boolean;
}) {
  const { has } = useTelemetry();
  const kpis = data.kpis;

  const hasPrevMonth = kpis.cost_prev_month > 0;
  const hasMtdData = kpis.cost_mtd > 0;
  const mtdMonth = kpis.cost_mtd_month;
  const mtdInRange = mtdMonth !== null;
  const mtdMonthLabel = mtdMonth
    ? new Date(`${mtdMonth}T00:00:00Z`).toLocaleString("en-US", {
        month: "long",
        timeZone: "UTC",
      })
    : null;
  const showCostDelta = hasPrevMonth && hasMtdData && mtdInRange;
  const costDelta = showCostDelta
    ? (kpis.cost_mtd - kpis.cost_prev_month) / kpis.cost_prev_month
    : 0;
  const costRose = costDelta > 0;

  const totalErrors = data.error_trend.reduce(
    (sum, p) => sum + p.api_errors,
    0,
  );
  const hasErrorRate = kpis.total_requests !== undefined;
  const errorRate =
    hasErrorRate && kpis.total_requests! > 0
      ? totalErrors / kpis.total_requests!
      : 0;

  const avgSessionsPerDay = days > 0 ? kpis.total_sessions / days : 0;

  return (
    <div
      className={
        isAdmin
          ? "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-8"
          : "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-7"
      }
    >
      {has("session-counts") && <StatTile label="Active users (7d)" value={kpis.active_users_7d} />}
      {has("session-counts") && <StatTile label="Active users (30d)" value={kpis.active_users_30d} />}
      {isAdmin && has("billing") && (
        <StatTile
          label={mtdMonthLabel ? `Cost MTD (${mtdMonthLabel})` : "Cost MTD"}
          value={mtdInRange ? fmtUsd(kpis.cost_mtd) : "Not in range"}
          delta={
            showCostDelta
              ? {
                  value: `${fmtPct(Math.abs(costDelta))} vs same days last month (${fmtUsd(kpis.cost_prev_month)})`,
                  direction: costRose ? "up" : "down",
                  good: !costRose,
                }
              : undefined
          }
          sub={
            hasMtdData ? "no data for the same days last month" : "no rollup data yet this month"
          }
        />
      )}
      {has("session-counts") && <StatTile
        label="Total sessions"
        value={kpis.total_sessions}
        sub={days > 0 ? `${avgSessionsPerDay.toFixed(0)} / day avg` : undefined}
      />}
      {has("subagents") && <StatTile label="Subagents" value={kpis.total_subagents} />}
      {has("models") && has("errors") && <StatTile
        label="Error rate"
        value={hasErrorRate ? fmtPct(errorRate) : "—"}
        sub={
          hasErrorRate
            ? `${totalErrors.toLocaleString()} errors`
            : "not group-scoped"
        }
      />}
      {/* Token counts are not cost data — visible to every viewer, so these
          two tiles sit outside the isAdmin gate above. */}
      {(has("input") || has("desktop-input")) && <StatTile
        label="Input tokens"
        value={fmtTokens(kpis.input_tokens)}
        sub={has("cache-read") ? `+ ${fmtTokens(kpis.cache_read_tokens)} cached` : undefined}
      />}
      {(has("output") || has("desktop-output")) && <StatTile
        label="Output tokens"
        value={fmtTokens(kpis.output_tokens)}
        sub={has("desktop-output") && has("output") ? `CLI ${fmtTokens(kpis.cli_output_tokens)} · Desktop ${fmtTokens(kpis.desktop_output_tokens)}` : undefined}
      />}
    </div>
  );
}

function TopModelsList({
  models,
  isAdmin,
}: {
  models: TopModel[];
  isAdmin: boolean;
}) {
  const { search } = useLocation();
  const maxCost = isAdmin ? Math.max(...models.map((m) => m.cost_usd), 1) : 1;
  return (
    <div className="flex flex-col">
      {models.map((m, i) => (
        <TelemetryLink
          key={m.model}
          to={{ pathname: "/usage", search }}
          className={
            isAdmin
              ? "grid grid-cols-[170px_1fr_90px_70px] items-center gap-3 rounded-[7px] px-1.5 py-2 text-[12px] hover:bg-card-alt"
              : "grid grid-cols-[170px_1fr] items-center gap-3 rounded-[7px] px-1.5 py-2 text-[12px] hover:bg-card-alt"
          }
        >
          <span className="truncate font-mono text-[11.5px] text-primary">
            {m.model}
          </span>
          {isAdmin && (
            <>
              <BarInCell
                fraction={m.cost_usd / maxCost}
                color={chartColor(i)}
              />
              <span className="text-right font-medium text-primary">
                {fmtUsd(m.cost_usd)}
              </span>
            </>
          )}
          <span className="text-right text-[11px] text-faint">
            {m.requests.toLocaleString()}
          </span>
        </TelemetryLink>
      ))}
    </div>
  );
}

function TopSkillsList({ skills }: { skills: TopSkill[] }) {
  const { search } = useLocation();
  const maxInvocations = Math.max(...skills.map((s) => s.invocations), 1);
  return (
    <div className="flex flex-col">
      {skills.map((s, i) => (
        <Link
          key={s.skill_name}
          to={{ pathname: `/skills/${encodeURIComponent(s.skill_name)}`, search }}
          className="grid grid-cols-[22px_1fr_1fr_80px] items-center gap-3 rounded-[7px] px-1.5 py-2 text-[12px] hover:bg-card-alt"
        >
          <span className="text-[11px] text-faint">{i + 1}</span>
          <span className="truncate font-medium text-primary">
            {s.skill_name}
          </span>
          <BarInCell fraction={s.invocations / maxInvocations} />
          <span className="text-right text-muted">
            {s.invocations.toLocaleString()}
          </span>
        </Link>
      ))}
    </div>
  );
}
