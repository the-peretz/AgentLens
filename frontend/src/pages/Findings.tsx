import { useMemo, useState } from "react";
import { Link } from "react-router";
import { useFindings } from "../api/hooks";
import type {
  Finding,
  FindingCategory,
  FindingEntity,
  FindingSeverity,
} from "../api/types";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

const SEVERITY_TONE: Record<Finding["severity"], BadgeTone> = {
  high: "danger",
  medium: "warning",
  low: "neutral",
};

const CATEGORY_FILTERS: Array<{ key: FindingCategory | "all"; label: string }> =
  [
    { key: "all", label: "All" },
    { key: "skills", label: "Skills" },
    { key: "mcp", label: "MCP" },
    { key: "cost", label: "Cost" },
    { key: "adoption", label: "Adoption" },
  ];

const SEVERITY_FILTERS: Array<{ key: FindingSeverity | "all"; label: string }> =
  [
    { key: "all", label: "All severities" },
    { key: "high", label: "High" },
    { key: "medium", label: "Medium" },
    { key: "low", label: "Low" },
  ];


const RENDER_CAP = 100;

function entityHref(entity: FindingEntity): string | null {
  switch (entity.type) {
    case "skill":
      return `/skills/${encodeURIComponent(entity.key)}`;
    case "user":
      return `/users/${encodeURIComponent(entity.key)}`;
    case "seat":
      return "/seats";
    case "mcp_server":
      return "/mcp-health";
    case "session":
      return `/sessions/${encodeURIComponent(entity.key)}`;
    default:
      return null;
  }
}

function evidenceText(evidence: Record<string, unknown>): string {
  return Object.entries(evidence)
    .filter(
      ([, v]) =>
        typeof v === "number" ||
        typeof v === "string" ||
        (Array.isArray(v) && v.every((item) => typeof item === "string")),
    )
    .map(([k, v]) => {
      let rendered: string;
      if (typeof v === "number") {
        rendered = v.toLocaleString("en-US");
      } else if (Array.isArray(v)) {
        rendered = v.join(", ");
      } else {
        rendered = v as string;
      }
      return `${k.replaceAll("_", " ")}: ${rendered}`;
    })
    .join(" · ");
}

function FindingCard({ finding }: { finding: Finding }) {
  const href = entityHref(finding.entity);
  return (
    <div
      data-testid="finding-card"
      className="flex flex-col gap-1.5 rounded-card border border-hairline bg-card px-4 py-3"
    >
      <div className="flex items-center gap-2">
        <Badge tone={SEVERITY_TONE[finding.severity]}>{finding.severity}</Badge>
        <Badge>{finding.category}</Badge>
        <span className="truncate text-[13px] font-semibold text-primary">
          {finding.title}
        </span>
        <div className="flex-1" />
        {href && (
          <Link
            to={href}
            className="whitespace-nowrap text-[12px] font-medium text-accent no-underline hover:underline"
          >
            View →
          </Link>
        )}
      </div>
      <p className="text-[12px] text-muted">{finding.detail}</p>
      <p className="text-[11px] text-faint">{evidenceText(finding.evidence)}</p>
    </div>
  );
}

export function Findings() {
  const range = useDateRange();
  const findings = useFindings(range);
  usePageTitle("Findings");
  const [category, setCategory] = useState<FindingCategory | "all">("all");
  const [severity, setSeverity] = useState<FindingSeverity | "all">("all");

  const all = useMemo(() => findings.data?.findings ?? [], [findings.data]);

  const visible = useMemo(
    () =>
      all.filter(
        (f) =>
          (category === "all" || f.category === category) &&
          (severity === "all" || f.severity === severity),
      ),
    [all, category, severity],
  );

  const countsByCategory = useMemo(() => {
    const bySeverity = all.filter(
      (f) => severity === "all" || f.severity === severity,
    );
    const counts: Record<string, number> = { all: bySeverity.length };
    for (const f of bySeverity) {
      counts[f.category] = (counts[f.category] ?? 0) + 1;
    }
    return counts;
  }, [all, severity]);

  if (findings.isLoading && !findings.data) return <TableSkeleton rows={7} />;
  if (!findings.data) return <ErrorState label="Couldn't load findings" />;

  const { summary } = findings.data;
  return (
    <div className="flex w-full max-w-[1100px] flex-col gap-3.5">
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
        <StatTile label="High severity" value={summary.high} />
        <StatTile label="Medium severity" value={summary.medium} />
        <StatTile label="Low severity" value={summary.low} />
      </div>
      <div
        role="group"
        aria-label="Filter findings by category"
        className="flex items-center gap-1.5"
      >
        {CATEGORY_FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            aria-pressed={category === f.key}
            onClick={() => setCategory(f.key)}
            className={[
              "rounded-full border px-3 py-1 text-[12px] font-medium transition-colors",
              category === f.key
                ? "border-hairline bg-card-alt text-primary"
                : "border-transparent text-muted hover:bg-card-alt hover:text-primary",
            ].join(" ")}
          >
            {f.label}{" "}
            <span className="tabular-nums text-faint">
              {countsByCategory[f.key] ?? 0}
            </span>
          </button>
        ))}
      </div>
      <div
        role="group"
        aria-label="Filter findings by severity"
        className="flex items-center gap-1.5"
      >
        {SEVERITY_FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            aria-pressed={severity === f.key}
            onClick={() => setSeverity(f.key)}
            className={[
              "rounded-full border px-3 py-1 text-[12px] font-medium capitalize transition-colors",
              severity === f.key
                ? "border-hairline bg-card-alt text-primary"
                : "border-transparent text-muted hover:bg-card-alt hover:text-primary",
            ].join(" ")}
          >
            {f.label}
          </button>
        ))}
      </div>
      {visible.length === 0 ? (
        <EmptyState
          label={
            findings.data.findings.length === 0
              ? "No findings for this range — all clear"
              : "No findings in this category"
          }
        />
      ) : (
        <div className="flex flex-col gap-2">
          {visible.slice(0, RENDER_CAP).map((f) => (
            <FindingCard key={f.id} finding={f} />
          ))}
          {visible.length > RENDER_CAP && (
            <p className="px-1 py-2 text-[12px] text-faint">
              Showing the first {RENDER_CAP.toLocaleString()} of{" "}
              {visible.length.toLocaleString()} findings. Narrow by category or
              severity to see the rest.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
