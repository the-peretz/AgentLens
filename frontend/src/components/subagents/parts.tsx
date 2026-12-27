import type { ReactNode } from "react";
import { Link } from "react-router";
import type {
  SubagentAttribution,
  SubagentKind,
  SubagentTopModel,
} from "../../api/types";
import { Badge, type BadgeTone } from "../ui/Badge";
import { Bars } from "../charts/Bars";
import { Card } from "../ui/Card";
import { KIND_LABEL, typeHref, userHref } from "./cells";

const KIND_TONE: Record<SubagentKind, BadgeTone> = {
  builtin: "neutral",
  custom: "success",
  plugin: "accent",
  unknown: "warning",
};

export function KindBadge({ kind }: { kind: SubagentKind }) {
  return <Badge tone={KIND_TONE[kind] ?? "neutral"}>{KIND_LABEL[kind]}</Badge>;
}

const ATTRIBUTION_TITLE: Record<SubagentAttribution, string> = {
  exact: "Exact: the request carried the subagent id.",
  estimated:
    "Estimated: attributed by time window, because the request carried no subagent id.",
  mixed: "Mixed: some requests exact, some estimated by time window.",
};

export function AttributionBadge({
  attribution,
}: {
  attribution: SubagentAttribution;
}) {
  return (
    <span title={ATTRIBUTION_TITLE[attribution]}>
      <Badge tone={attribution === "exact" ? "success" : "warning"}>
        {attribution}
      </Badge>
    </span>
  );
}

/** One-line explainer shown wherever a model-mix table appears. */
export function EstimatedExplainer() {
  return (
    <p data-testid="model-mix-explainer" className="text-[11.5px] text-faint">
      <strong className="font-semibold text-muted">estimated</strong> means the
      request carried no subagent id, so its type was inferred from the time
      window of the launches in that session;{" "}
      <strong className="font-semibold text-muted">exact</strong> means the
      request carried the subagent id. Requests that cannot be attributed show
      as (main loop) or (ambiguous).
    </p>
  );
}

export function TypeLink({ type, search }: { type: string; search: string }) {
  return (
    <Link
      to={{ pathname: typeHref(type), search }}
      onClick={(event) => event.stopPropagation()}
      className="truncate font-mono text-[12px] font-medium text-primary hover:text-accent"
    >
      {type}
    </Link>
  );
}

export function UserLink({
  email,
  name,
  search,
}: {
  email: string;
  name: string;
  search: string;
}) {
  return (
    <Link
      to={{ pathname: userHref(email), search }}
      onClick={(event) => event.stopPropagation()}
      className="flex min-w-0 flex-col hover:text-accent"
    >
      <span className="truncate font-medium text-primary">
        {name.trim() || email.split("@")[0]}
      </span>
      <span className="truncate font-mono text-[11px] text-faint">{email}</span>
    </Link>
  );
}

/** Models cell for the by-type table: names only, estimated ones flagged. */
export function TopModels({ models }: { models: SubagentTopModel[] }) {
  if (models.length === 0) return <span className="text-faint">—</span>;
  return (
    <span className="flex min-w-0 flex-wrap gap-x-2 gap-y-0.5">
      {models.map((m) => (
        <span key={m.model} className="whitespace-nowrap font-mono text-[11px]">
          <span className="text-muted">{m.model}</span>
          {m.attribution !== "exact" && (
            <span
              className="ml-0.5 text-warning"
              title={ATTRIBUTION_TITLE[m.attribution]}
            >
              ~
            </span>
          )}
        </span>
      ))}
    </span>
  );
}

export function LaunchesTrend({
  data,
  label = "Daily subagent launches",
}: {
  data: Array<{ date: string; launches: number }>;
  label?: string;
}) {
  return (
    <Card title={label}>
      {data.length === 0 ? (
        <p className="text-[12px] text-faint">No launches in range.</p>
      ) : (
        <>
          <Bars
            data={data as unknown as Array<Record<string, unknown>>}
            dataKey="launches"
            fillOpacity={0.7}
            formatValue={(value) => value.toLocaleString()}
          />
          <ul className="sr-only" aria-label="Daily launch data">
            {data.map((point) => (
              <li key={point.date}>
                {point.date}: {point.launches.toLocaleString()} launches
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

export function Section({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={label}
      className="overflow-hidden rounded-card border border-hairline bg-card"
    >
      <div className="border-b border-hairline px-4 py-3">
        <h2 className="text-[13px] font-semibold text-primary">{label}</h2>
        {hint && <div className="mt-1">{hint}</div>}
      </div>
      {children}
    </section>
  );
}

/** Flattens DataTable's own chrome into a Section, same className trick as McpDetail. */
export const EMBEDDED_TABLE =
  "!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-2.5 [&>div:last-child]:rounded-none [&>div:last-child]:border-0";
