import { useTelemetry } from "../lib/telemetry";
import { useState, type ReactNode } from "react";
import { Link, useLocation, useParams } from "react-router";
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError } from "../api/client";
import {
  usePullRequests,
  useUserDetail,
  useUserModels,
  useUsers,
} from "../api/hooks";
import type {
  UserDetailResponse,
  UserModelsResponse,
  UserSummary,
} from "../api/types";
import { ClaudePrsCard } from "../components/ClaudePrsCard";
import { ClaudePrsQuery } from "../components/ClaudePrsQuery";
import { UserSubagentsSection } from "../components/subagents/UserSubagentsSection";
import { Donut } from "../components/charts/Donut";
import { tooltipStyle, useChartTheme } from "../components/charts/chartTheme";
import { FAMILY_ORDER, familyColors } from "../components/modelFamilies";
import { Avatar } from "../components/ui/Avatar";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { fmtRelative, fmtUsd } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function displayName(user: UserSummary | undefined, email: string): string {
  return user?.user_name.trim() || email.split("@")[0] || email;
}

/** `null` means "no impact telemetry for this repo", never "zero". */
function repoCount(value: number | null, prefix = ""): ReactNode {
  if (value === null) return <span className="text-faint">—</span>;
  return (
    <span className="tabular-nums">
      {prefix}
      {value.toLocaleString()}
    </span>
  );
}

const repoColumns: Column<UserDetailResponse["repos"][number]>[] = [
  {
    key: "repo",
    header: "Repo",
    render: (repo) =>
      repo.repo === "unknown" ? (
        <span className="truncate text-[11.5px] text-faint">
          unknown <span className="text-[10.5px]">(repo not captured)</span>
        </span>
      ) : (
        <span className="truncate font-mono text-[11.5px] text-primary">
          {repo.repo}
        </span>
      ),
  },
  {
    key: "sessions",
    header: "Sessions",
    width: "80px",
    align: "right",
    sortValue: (repo) => repo.sessions,
    render: (repo) => (
      <span className="tabular-nums">{repo.sessions.toLocaleString()}</span>
    ),
  },
  {
    key: "edits",
    header: "Edits",
    width: "70px",
    align: "right",
    sortValue: (repo) => repo.edits,
    render: (repo) => (
      <span className="tabular-nums">{repo.edits.toLocaleString()}</span>
    ),
  },
  {
    key: "prs_created",
    header: "PRs",
    width: "70px",
    align: "right",
    sortValue: (repo) => repo.prs_created,
    render: (repo) => repoCount(repo.prs_created),
  },
  {
    key: "loc_added",
    header: "+LOC",
    width: "80px",
    align: "right",
    sortValue: (repo) => repo.loc_added,
    render: (repo) => repoCount(repo.loc_added, "+"),
  },
  {
    key: "loc_removed",
    header: "−LOC",
    width: "80px",
    align: "right",
    sortValue: (repo) => repo.loc_removed,
    render: (repo) => repoCount(repo.loc_removed, "−"),
  },
  {
    key: "commits",
    header: "Commits",
    width: "85px",
    align: "right",
    sortValue: (repo) => repo.commits,
    render: (repo) => repoCount(repo.commits),
  },
];

function skillColumns(
  search: string,
): Column<UserDetailResponse["skills"][number]>[] {
  return [
    {
      key: "skill_name",
      header: "Skill",
      render: (skill) => (
        <Link
          className="truncate font-medium text-primary hover:text-accent"
          to={{
            pathname: `/skills/${encodeURIComponent(skill.skill_name)}`,
            search,
          }}
        >
          {skill.skill_name}
        </Link>
      ),
    },
    {
      key: "invocations",
      header: "Invocations",
      width: "100px",
      align: "right",
      sortValue: (skill) => skill.invocations,
      render: (skill) => (
        <span className="tabular-nums">
          {skill.invocations.toLocaleString()}
        </span>
      ),
    },
  ];
}

function ActivityChart({
  data,
  showCost,
}: {
  data: UserDetailResponse["daily"];
  showCost: boolean;
}) {
  const { has } = useTelemetry();
  const theme = useChartTheme();
  return (
    <figure
      aria-label="Activity chart"
      aria-describedby="activity-chart-description"
    >
      <p id="activity-chart-description" className="sr-only">
        {showCost
          ? "Daily activity shown as bars and daily cost shown as a line."
          : "Daily activity shown as bars."}
      </p>
      <div className="h-[190px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            accessibilityLayer
            data={data}
            margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
          >
            <CartesianGrid stroke={theme.grid} vertical={false} />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 10, fill: theme.axis }}
              axisLine={{ stroke: theme.grid }}
              tickLine={false}
            />
            <YAxis
              yAxisId="sessions"
              tick={{ fontSize: 10, fill: theme.axis }}
              axisLine={false}
              tickLine={false}
              width={34}
            />
            {showCost && (
              <YAxis
                yAxisId="cost"
                orientation="right"
                tick={{ fontSize: 10, fill: theme.axis }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(value) => fmtUsd(value, { decimals: 0 })}
                width={48}
              />
            )}
            <Tooltip
              {...tooltipStyle(theme)}
              formatter={(value: number, name: string) => [
                name === "Cost" ? fmtUsd(value) : value.toLocaleString(),
                name,
              ]}
            />
            <Bar
              yAxisId="sessions"
              dataKey="sessions"
              name="Sessions"
              fill={theme.palette[0]}
              fillOpacity={0.45}
              radius={[2, 2, 0, 0]}
              maxBarSize={18}
              isAnimationActive={false}
            />
            {has("subagents") && <Bar
              yAxisId="sessions"
              dataKey="subagents"
              name="Subagents"
              fill={theme.palette[1]}
              fillOpacity={0.45}
              radius={[2, 2, 0, 0]}
              maxBarSize={18}
              isAnimationActive={false}
            />}
            {showCost && (
              <Line
                yAxisId="cost"
                type="monotone"
                dataKey="cost_usd"
                name="Cost"
                stroke={theme.palette[2]}
                strokeWidth={1.8}
                dot={false}
                activeDot={{ r: 3 }}
                isAnimationActive={false}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <ul className="sr-only" aria-label="Daily activity data">
        {data.map((point) => (
          <li key={point.date}>
            {point.date}: {point.sessions.toLocaleString()} sessions
            {has("subagents") && `, ${point.subagents.toLocaleString()} subagents`}
            {showCost && <>, {fmtUsd(point.cost_usd)}</>}
          </li>
        ))}
      </ul>
    </figure>
  );
}

/**
 * Stacked area chart answering "is this user ALWAYS on Fable" over time —
 * one <Area stackId> per model family, in the same fixed order and color
 * mapping as ModelMixBar so a user's band stays visually consistent between
 * the Users table's mix bar and this per-day breakdown.
 */
type ModelsChartMode = "volume" | "share";

/**
 * Volume answers "how busy was this person"; share answers "what was this
 * person ON". Stacked volume alone conflates the two -- a heavy Opus day and a
 * heavy Sonnet day are both just a tall band, so a model switch hides behind
 * busy-vs-quiet variation. Share normalizes each day to 100% so the mix is
 * readable independently of activity.
 */
function ModelsChartModeToggle({
  mode,
  onChange,
}: {
  mode: ModelsChartMode;
  onChange: (mode: ModelsChartMode) => void;
}) {
  return (
    <div
      role="group"
      aria-label="Models chart mode"
      className="inline-flex rounded-lg border border-hairline bg-page p-0.5 text-[11px] font-medium"
    >
      {(["volume", "share"] as const).map((option) => {
        const active = option === mode;
        return (
          <button
            key={option}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(option)}
            className={[
              "rounded-md px-2.5 py-1 capitalize transition-colors",
              active
                ? "bg-accent-soft text-accent"
                : "text-muted hover:bg-card-alt hover:text-primary",
            ].join(" ")}
          >
            {option}
          </button>
        );
      })}
    </div>
  );
}

function ModelsChart({
  daily,
  mode,
}: {
  daily: UserModelsResponse["daily"];
  mode: ModelsChartMode;
}) {
  const theme = useChartTheme();
  const colors = familyColors(theme);
  const present = FAMILY_ORDER.filter((f) =>
    daily.some((point) => (point.families[f] ?? 0) > 0),
  );
  const share = mode === "share";
  const data = daily.map((point) => {
    const denominator = share ? point.total || 1 : 1;
    return {
      date: point.date,
      ...Object.fromEntries(
        present.map((f) => [f, (point.families[f] ?? 0) / denominator]),
      ),
    };
  });
  return (
    <div className="h-[190px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          accessibilityLayer
          data={data}
          margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
        >
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={{ stroke: theme.grid }}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 10, fill: theme.axis }}
            axisLine={false}
            tickLine={false}
            width={share ? 40 : 34}
            domain={share ? [0, 1] : undefined}
            ticks={share ? [0, 0.25, 0.5, 0.75, 1] : undefined}
            tickFormatter={
              share
                ? (value: number) => `${Math.round(value * 100)}%`
                : undefined
            }
          />
          <Tooltip
            {...tooltipStyle(theme)}
            formatter={(value: number, name: string) => [
              share ? `${(value * 100).toFixed(1)}%` : value.toLocaleString(),
              name,
            ]}
          />
          {present.map((f) => (
            <Area
              key={f}
              type="monotone"
              dataKey={f}
              name={f}
              stackId="1"
              fill={colors[f]}
              stroke={colors[f]}
              fillOpacity={0.55}
              isAnimationActive={false}
            />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

export function UserDetail() {
  const { email: rawEmail = "" } = useParams();
  const [modelsMode, setModelsMode] = useState<ModelsChartMode>("volume");
  const email = rawEmail;
  const location = useLocation();
  const range = useDateRange();
  const detail = useUserDetail(email, range);
  const models = useUserModels(email, range);
  const pullRequests = usePullRequests(range, { user: email });
  const viewer = useViewer();
  const { has } = useTelemetry();
  const isAdmin = viewer.isAdmin && has("billing");
  const users = useUsers(range, isAdmin ? "cost_usd" : "sessions");
  const listUser = users.data?.users.find(
    (user) => user.user_email.toLowerCase() === email.toLowerCase(),
  );
  usePageTitle(displayName(listUser, email || "User Detail"));

  if (detail.isLoading && !detail.data) return <ChartSkeleton height={320} />;
  if (detail.isError && !detail.data) {
    if (detail.error instanceof ApiError && detail.error.status === 404) {
      return <EmptyState label="No activity for this user in range" />;
    }
    return <ErrorState label="Couldn't load user activity" />;
  }
  if (!detail.data) return <ErrorState label="Couldn't load user activity" />;

  const name = displayName(listUser, detail.data.totals.user_email);
  const { totals, impact } = detail.data;
  const editTotal = impact.edit_accepts + impact.edit_rejects;
  const acceptRate = editTotal > 0 ? impact.edit_accepts / editTotal : 0;

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      <Link
        to={{ pathname: "/users", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← Users
      </Link>

      <Card className="!flex-row flex-wrap items-center gap-4 px-[18px] py-4">
        <Avatar email={totals.user_email} name={name} size={44} />
        <div className="flex min-w-[180px] flex-col gap-0.5">
          <span className="text-[16px] font-semibold tracking-tight text-primary">
            {name}
          </span>
          <span className="font-mono text-[12px] text-faint">
            {totals.user_email}
          </span>
          {listUser?.last_seen && (
            <span className="text-[11px] text-faint">
              Last seen {fmtRelative(listUser.last_seen)}
            </span>
          )}
          {has("subagents") && <Link
            to={{
              pathname: `/subagents/users/${encodeURIComponent(totals.user_email)}`,
              search: location.search,
            }}
            className="text-[11px] text-faint hover:text-accent"
          >
            Subagent activity →
          </Link>}
        </div>
        <div className="flex-1" />
        <div className="flex flex-wrap gap-x-7 gap-y-3">
          {has("session-counts") && <InlineTotal
            label="Sessions"
            value={totals.sessions.toLocaleString()}
          />}
          {has("prompts") && <InlineTotal
            label="Prompts"
            value={totals.prompts.toLocaleString()}
          />}
          {has("subagents") && <InlineTotal
            label="Subagents"
            value={totals.subagents.toLocaleString()}
          />}
          {has("tool-calls") && <InlineTotal
            label="Tool calls"
            value={totals.tool_calls.toLocaleString()}
          />}
          {isAdmin && (
            <InlineTotal label="Cost" value={fmtUsd(totals.cost_usd)} />
          )}
          {has("errors") && <InlineTotal
            label="API errors"
            value={totals.api_errors.toLocaleString()}
            danger
          />}
        </div>
      </Card>

      {has("session-counts") && <Card
        title="Activity"
        actions={
          <span className="text-[11.5px] text-faint">
            {isAdmin
              ? "daily activity · cost"
              : "daily activity"}
          </span>
        }
      >
        {detail.data.daily.length === 0 ? (
          <EmptyState label="No activity in range" />
        ) : (
          <ActivityChart data={detail.data.daily} showCost={isAdmin} />
        )}
      </Card>}

      {has("user-models") && <Card
        title="Models over time"
        actions={
          <div className="flex items-center gap-2.5">
            <span className="text-[11.5px] text-faint">
              {modelsMode === "share"
                ? "share of requests per day"
                : "requests per day by model family"}
            </span>
            <ModelsChartModeToggle mode={modelsMode} onChange={setModelsMode} />
          </div>
        }
      >
        {models.isLoading && !models.data ? (
          <ChartSkeleton height={190} />
        ) : models.isError && !models.data ? (
          <ErrorState label="Couldn't load model usage" />
        ) : !models.data || models.data.daily.length === 0 ? (
          <EmptyState label="No model data in range" />
        ) : (
          <>
            <ModelsChart daily={models.data.daily} mode={modelsMode} />
            <p className="text-[11.5px] text-faint">
              Session-declared:{" "}
              {(
                models.data.sessions.sessions -
                models.data.sessions.unknown_sessions
              ).toLocaleString()}{" "}
              of {models.data.sessions.sessions.toLocaleString()} sessions
              reported a model
            </p>
          </>
        )}
      </Card>}

      {has("subagents") && <UserSubagentsSection email={email} />}

      {has("repos") && <Card title="Repos">
        <DataTable
          columns={repoColumns}
          rows={detail.data.repos}
          rowKey={(repo) => repo.repo}
          emptyLabel="No repositories in range"
        />
      </Card>}

      {has("pull-requests") && <Card title="PRs Claude opened">
        <ClaudePrsQuery query={pullRequests}>
          {(data) => (
            <ClaudePrsCard
              rows={data.pull_requests}
              trackingSince={data.tracking_since}
              showRepo
            />
          )}
        </ClaudePrsQuery>
      </Card>}

      <div className="grid grid-cols-1 gap-3">
        {has("skills") && <Card title="Skills">
          <DataTable
            columns={skillColumns(location.search)}
            rows={detail.data.skills}
            rowKey={(skill) => skill.skill_name}
            emptyLabel="No skills in range"
          />
        </Card>}
      </div>

      {has("impact") && <Card title="Impact">
        <div className="flex flex-wrap items-stretch gap-3">
          <ImpactStat
            label="Lines added"
            value={`+${impact.loc_added.toLocaleString()}`}
            tone="text-success"
          />
          <ImpactStat
            label="Lines removed"
            value={`−${impact.loc_removed.toLocaleString()}`}
            tone="text-danger"
          />
          <ImpactStat label="Commits" value={impact.commits.toLocaleString()} />
          <ImpactStat label="PRs" value={impact.prs.toLocaleString()} />
          <ImpactStat
            label="Active hours"
            value={`${(impact.active_user_seconds / 3600).toFixed(1)}h`}
          />
          <div className="flex min-w-[170px] flex-1 items-center gap-3.5 rounded-[9px] border border-hairline bg-card-alt px-3.5 py-3">
            <Donut
              pct={acceptRate}
              color="var(--green)"
              size={56}
              thickness={6}
            />
            <div className="flex flex-col gap-0.5">
              <span className="text-[11px] text-faint">Edit accept rate</span>
              <span className="tabular-nums text-[12px] text-muted">
                {impact.edit_accepts.toLocaleString()} ✓ ·{" "}
                {impact.edit_rejects.toLocaleString()} ✗
              </span>
            </div>
          </div>
        </div>
      </Card>}
    </div>
  );
}

function InlineTotal({
  label,
  value,
  danger = false,
}: {
  label: string;
  value: string;
  danger?: boolean;
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[11px] text-faint">{label}</span>
      <span
        className={[
          "tabular-nums text-[17px] font-semibold",
          danger ? "text-danger" : "text-primary",
        ].join(" ")}
      >
        {value}
      </span>
    </div>
  );
}

function ImpactStat({
  label,
  value,
  tone = "text-primary",
}: {
  label: string;
  value: string;
  tone?: string;
}) {
  return (
    <div className="flex min-w-[110px] flex-1 flex-col gap-1 rounded-[9px] border border-hairline bg-card-alt px-3.5 py-3">
      <span className="text-[11px] text-faint">{label}</span>
      <span
        className={["tabular-nums text-[19px] font-semibold", tone].join(" ")}
      >
        {value}
      </span>
    </div>
  );
}
