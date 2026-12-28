import { TelemetryLink } from "../components/TelemetryLink";
import { useTelemetry } from "../lib/telemetry";
import { useState } from "react";
import { useLocation, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useSkillDetail, useSkillFlow, useSkills } from "../api/hooks";
import type { SkillDetailResponse } from "../api/types";
import { Avatar } from "../components/ui/Avatar";
import { Bars } from "../components/charts/Bars";
import { SkillFlow } from "../components/charts/SkillFlow";
import { BarInCell } from "../components/ui/BarInCell";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtDurationMs, fmtPct, fmtTokens, fmtUsd } from "../lib/format";
import { hasSuccessSignal } from "../lib/skills";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function successRateClass(rate: number): string {
  if (rate >= 0.9) return "text-success";
  if (rate >= 0.7) return "text-warning";
  return "text-danger";
}

function SuccessRateStat({
  rate,
  hasSignal,
}: {
  rate: number;
  hasSignal: boolean;
}) {
  if (!hasSignal) return <>n/a</>;
  return (
    <span className={["tabular-nums", successRateClass(rate)].join(" ")}>
      {fmtPct(rate)}
    </span>
  );
}

function displayEmailLocalPart(email: string): string {
  return email.split("@")[0] || email;
}

function DailyInvocations({ data }: { data: SkillDetailResponse["daily"] }) {
  return (
    <figure
      aria-label="Daily invocations chart"
      aria-describedby="daily-invocations-description"
    >
      <p id="daily-invocations-description" className="sr-only">
        Daily skill invocations shown as bars.
      </p>
      <Bars
        data={data as unknown as Array<Record<string, unknown>>}
        dataKey="invocations"
        fillOpacity={0.7}
        formatValue={(value) => value.toLocaleString()}
      />
      <ul className="sr-only" aria-label="Daily invocation data">
        {data.map((point) => (
          <li key={point.date}>
            {point.date}: {point.invocations.toLocaleString()} invocations
          </li>
        ))}
      </ul>
    </figure>
  );
}

function TopUsers({
  data,
  search,
}: {
  data: SkillDetailResponse["users"];
  search: string;
}) {
  const maxInvocations = Math.max(...data.map((user) => user.invocations), 1);
  if (data.length === 0) return <EmptyState label="No users in range" />;
  return (
    <div className="flex flex-col">
      {data.map((user) => {
        const name = displayEmailLocalPart(user.user_email);
        return (
          <TelemetryLink
            key={user.user_email}
            to={{
              pathname: `/users/${encodeURIComponent(user.user_email)}`,
              search,
            }}
            className="flex items-center gap-2.5 border-b border-hairline px-4 py-2 text-[12.5px] hover:bg-card-alt"
          >
            <Avatar email={user.user_email} name={name} size={22} />
            <span className="min-w-0 flex-1 truncate font-medium text-primary">
              {name}
            </span>
            <BarInCell
              className="w-[120px]"
              fraction={user.invocations / maxInvocations}
            />
            <span className="w-11 text-right tabular-nums text-muted">
              {user.invocations.toLocaleString()}
            </span>
          </TelemetryLink>
        );
      })}
    </div>
  );
}

export function SkillDetail() {
  const { name = "" } = useParams();
  const location = useLocation();
  const range = useDateRange();
  const detail = useSkillDetail(name, range);
  const skills = useSkills(range);
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showTokens = has("skill-input") || has("skill-output");
  const showCost = isAdmin && has("skill-billing");
  const [flowFor, setFlowFor] = useState<string | null>(null);
  const showFlow = flowFor === name;
  const flow = useSkillFlow(name, range, { enabled: showFlow });
  const summary = skills.data?.skills.find(
    (skill) => skill.skill_name === name,
  );
  usePageTitle(name || "Skill detail", summary?.plugin || undefined);

  if (detail.isLoading && !detail.data) return <ChartSkeleton height={320} />;
  if (detail.isError && !detail.data) {
    if (detail.error instanceof ApiError && detail.error.status === 404) {
      return <EmptyState label="No activity for this skill in range" />;
    }
    return <ErrorState label="Couldn't load skill activity" />;
  }
  if (!detail.data) return <ErrorState label="Couldn't load skill activity" />;

  return (
    <div className="flex w-full max-w-[1200px] flex-col gap-3.5">
      <TelemetryLink
        to={{ pathname: "/skills", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← Skills
      </TelemetryLink>

      {summary && (
        <div
          className={[
            "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3",
            showCost ? "xl:grid-cols-6" : "xl:grid-cols-5",
          ].join(" ")}
        >
          <StatTile
            label="Invocations"
            value={summary.invocations.toLocaleString()}
          />
          <StatTile label="Users" value={summary.users.toLocaleString()} />
          <StatTile
            label="Success rate"
            value={
              <SuccessRateStat
                rate={summary.success_rate}
                hasSignal={hasSuccessSignal(summary)}
              />
            }
          />
          <StatTile
            label="Avg duration"
            value={fmtDurationMs(summary.avg_duration_ms)}
          />
          {showTokens && <StatTile
            label="Tokens (approx)"
            value={fmtTokens(summary.tokens)}
            sub="turns the skill ran in"
          />}
          {showCost && (
            <StatTile
              label="Cost (approx)"
              value={fmtUsd(summary.cost_usd)}
              sub="turns the skill ran in"
            />
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-[3fr_2fr]">
        <Card
          title="Daily invocations"
          actions={<span className="text-[11.5px] text-faint">in range</span>}
        >
          {detail.data.daily.length === 0 ? (
            <EmptyState label="No daily invocations in range" />
          ) : (
            <DailyInvocations data={detail.data.daily} />
          )}
        </Card>
        <div className="overflow-hidden rounded-card border border-hairline bg-card">
          <div className="border-b border-hairline px-4 py-3">
            <span className="text-[13px] font-semibold text-primary">
              Top users
            </span>
          </div>
          <TopUsers data={detail.data.users} search={location.search} />
        </div>
      </div>

      <Card
        title="How this skill operates"
        actions={
          <span className="text-[11.5px] text-faint">
            models · tools · MCP · repos
          </span>
        }
      >
        {!showFlow ? (
          <div className="flex flex-col items-start gap-2">
            <p className="text-[12.5px] text-muted">
              Runs a live query against Coralogix, then caches the result for 1
              hour.
            </p>
            <button
              type="button"
              onClick={() => setFlowFor(name)}
              className="rounded border border-hairline px-2 py-1 text-[11.5px] text-muted hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            >
              Load graph
            </button>
          </div>
        ) : flow.isLoading && !flow.data ? (
          <ChartSkeleton height={220} />
        ) : flow.isError || !flow.data ? (
          flow.error instanceof ApiError &&
          (flow.error.status === 404 || flow.error.status === 400) ? (
            <EmptyState label="No flow data for this skill in range" />
          ) : (
            <ErrorState label="Couldn't load skill flow" />
          )
        ) : (
          <SkillFlow data={flow.data} search={location.search} />
        )}
      </Card>
    </div>
  );
}
