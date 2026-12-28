import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation, useNavigate } from "react-router";
import { useSkills } from "../api/hooks";
import type { SkillSummary } from "../api/types";
import { BarInCell } from "../components/ui/BarInCell";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { fmtDurationMs, fmtPct, fmtTokens, fmtUsd } from "../lib/format";
import { hasSuccessSignal, successRateColor } from "../lib/skills";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

const NO_SUCCESS_SIGNAL = "slash-command runs carry no success signal";

export function SkillRate({ skill }: { skill: SkillSummary }) {
  if (!hasSuccessSignal(skill)) {
    return (
      <span title={NO_SUCCESS_SIGNAL} className="font-semibold text-faint">
        n/a
      </span>
    );
  }
  const color = successRateColor(skill.success_rate);
  return (
    <BarInCell
      fraction={skill.success_rate}
      color={color}
      label={fmtPct(skill.success_rate)}
    />
  );
}

function skillColumns(search: string): Column<SkillSummary>[] {
  return [
    {
      key: "skill_name",
      header: "Skill",
      width: "minmax(240px, 1.5fr)",
      exportValue: (skill) =>
        [skill.skill_name, skill.plugin].filter(Boolean).join(" "),
      render: (skill) => (
        <span className="flex min-w-0 items-center gap-2">
          <Link
            to={{
              pathname: `/skills/${encodeURIComponent(skill.skill_name)}`,
              search,
            }}
            onClick={(event) => event.stopPropagation()}
            className="truncate font-medium text-primary hover:text-accent"
          >
            {skill.skill_name}
          </Link>
          {skill.plugin && (
            <span className="rounded-full border border-hairline px-1.5 py-px font-mono text-[10.5px] text-faint">
              {skill.plugin}
            </span>
          )}
        </span>
      ),
    },
    {
      key: "invocations",
      header: "Invocations",
      width: "110px",
      align: "right",
      sortValue: (skill) => skill.invocations,
      render: (skill) => (
        <span className="tabular-nums font-medium">
          {skill.invocations.toLocaleString()}
        </span>
      ),
    },
    {
      key: "users",
      header: "Users",
      width: "80px",
      align: "right",
      sortValue: (skill) => skill.users,
      render: (skill) => (
        <span className="tabular-nums text-muted">
          {skill.users.toLocaleString()}
        </span>
      ),
    },
    {
      key: "success_rate",
      header: "Success rate",
      width: "minmax(170px, 1fr)",
      sortValue: (skill) =>
        hasSuccessSignal(skill) ? skill.success_rate : null,
      exportValue: (skill) =>
        hasSuccessSignal(skill) ? fmtPct(skill.success_rate) : "n/a",
      render: (skill) => <SkillRate skill={skill} />,
    },
    {
      key: "avg_duration_ms",
      header: "Avg duration",
      width: "110px",
      align: "right",
      sortValue: (skill) => skill.avg_duration_ms,
      render: (skill) => (
        <span className="tabular-nums text-muted">
          {fmtDurationMs(skill.avg_duration_ms)}
        </span>
      ),
    },
    {
      key: "tokens",
      header: "Tokens (approx)",
      width: "120px",
      align: "right",
      sortValue: (skill) => skill.tokens,
      exportValue: (skill) => skill.tokens,
      render: (skill) => (
        <span
          className="tabular-nums text-muted"
          title="Tokens of prompt-turns in which the skill ran; a turn running several skills is credited to each."
        >
          {fmtTokens(skill.tokens)}
        </span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost (approx)",
      width: "110px",
      align: "right",
      sortValue: (skill) => skill.cost_usd,
      exportValue: (skill) => skill.cost_usd,
      render: (skill) => (
        <span
          className="tabular-nums text-muted"
          title="Cost of prompt-turns in which the skill ran; a turn running several skills is credited to each."
        >
          {fmtUsd(skill.cost_usd)}
        </span>
      ),
    },
  ];
}

export function Skills() {
  const range = useDateRange();
  const location = useLocation();
  const navigate = useNavigate();
  const skills = useSkills(range);
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showTokens = has("skill-input") || has("skill-output");
  const showCost = isAdmin && has("skill-billing");
  usePageTitle(
    "Skills",
    skills.data ? `${skills.data.skills.length} skills` : undefined,
  );

  if (skills.isLoading && !skills.data)
    return (
      <div className="w-full max-w-[1300px]">
        <TableSkeleton rows={8} />
      </div>
    );
  if (skills.isError && !skills.data)
    return (
      <div className="w-full max-w-[1300px]">
        <ErrorState label="Couldn't load skills" />
      </div>
    );
  if (!skills.data)
    return (
      <div className="w-full max-w-[1300px]">
        <ErrorState label="Couldn't load skills" />
      </div>
    );
  if (skills.data.skills.length === 0)
    return (
      <div className="w-full max-w-[1300px]">
        <EmptyState label="No skills in range" />
      </div>
    );

  return (
    <div className="flex w-full max-w-[1300px] flex-col gap-3.5">
      <DataTable
        columns={skillColumns(location.search).filter(
          (c) => (showCost || c.key !== "cost_usd") && (showTokens || c.key !== "tokens"),
        )}
        rows={skills.data.skills}
        defaultSort={{ key: "invocations", direction: "desc" }}
        searchKeys={["skill_name", "plugin"]}
        searchLabel="Search skills"
        exportName="skills"
        pageSize={25}
        rowKey={(skill) => skill.skill_name}
        onRowClick={(skill) =>
          navigate({
            pathname: `/skills/${encodeURIComponent(skill.skill_name)}`,
            search: location.search,
          })
        }
        rowKeyboardNavigation={false}
        caption={`${skills.data.skills.length} skills in range`}
      />
      <p className="text-[11px] text-faint">
        * slash-command runs carry no success signal
      </p>
    </div>
  );
}
