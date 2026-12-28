import { ChartColumn, GitBranch, ScrollText } from "lucide-react";
import { Link } from "react-router";
import type { NativeSignal, TelemetryCoverageResponse } from "../api/types";
import { useDateRange } from "../lib/useDateRange";
import { useViewer } from "../lib/viewer";
import { Card } from "./ui/Card";

const signals = [
  { key: "logs", label: "Logs", icon: ScrollText, unit: "event" },
  { key: "metrics", label: "Metrics", icon: ChartColumn, unit: "point" },
  { key: "traces", label: "Traces", icon: GitBranch, unit: "span" },
] as const;

const fields = {
  requests: "Requests",
  api_errors: "API errors",
  input_tokens: "Input tokens",
  output_tokens: "Output tokens",
  cache_read_tokens: "Cache read tokens",
  cache_creation_tokens: "Cache creation tokens",
  timed_requests: "Timed requests",
  avg_request_duration_ms: "Mean request time",
  distinct_sessions: "Distinct sessions",
  sessions: "Session count",
  prompts: "Prompts",
  tool_calls: "Tool calls",
  skills: "Skill activations",
  skill_calls: "Skill calls",
  subagents: "Agent tool calls",
  subagent_completions: "Subagent completions",
  mcp_connections: "MCP connections",
  mcp_failures: "MCP failures",
  mcp_disconnects: "MCP disconnects",
  interactions: "Interactions",
  hooks: "Hooks",
  pull_requests: "Pull requests",
  commits: "Commits",
  lines_added: "Lines added",
  lines_removed: "Lines removed",
};

function formatMeasure(key: string, value: number) {
  if (key === "cost_usd") {
    return value > 0 && value < 0.000001 ? "<$0.000001" :
      value.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 6 });
  }
  if (key === "avg_request_duration_ms") return value.toLocaleString() + " ms";
  return value.toLocaleString();
}

function SignalDetails({ signal }: { signal: NativeSignal }) {
  const { isAdmin, isSecurity } = useViewer();
  const labels = {
    ...fields,
    ...(isAdmin && { cost_usd: "Cost" }),
    ...(isSecurity && {
      permission_changes: "Permission changes",
      safety_events: "Safety events",
      tool_decisions: "Tool decisions",
      rejections: "Rejections",
    }),
  };
  const measured = Object.entries(labels).filter(([key]) => typeof signal.measures[key] === "number");
  return (
    <>
      <p className="text-[11.5px] text-muted">
        {signal.latest_at ? (
          <>Last activity · <time dateTime={signal.latest_at}>
            {new Date(signal.latest_at).toISOString().slice(0, 16).replace("T", " ")} UTC
          </time></>
        ) : "No retained activity"}
      </p>
      {measured.length > 0 && (
        <dl className="mt-2 divide-y divide-hairline">
          {measured.map(([key, label]) => (
            <div key={key} className="flex flex-wrap justify-between gap-x-2 py-1.5">
              <dt className="text-muted">{label}</dt>
              <dd className="font-semibold tabular-nums">{formatMeasure(key, signal.measures[key])}</dd>
            </div>
          ))}
        </dl>
      )}
    </>
  );
}

export function NativeActivity({ data, detail = false }: {
  data: TelemetryCoverageResponse;
  detail?: boolean;
}) {
  const { from, to } = useDateRange();
  const shown = signals.filter(({ key }) => detail || data.native[key].latest_at);
  return (
    <Card
      title="Native Claude activity"
      actions={!detail && (
        <Link className="text-xs text-accent" to={`/telemetry-coverage?from=${from}&to=${to}`}>
          Coverage →
        </Link>
      )}
    >
      <p className="text-xs text-muted">
        Organization-wide · {from} – {to} UTC. Last activity covers all retained history.
        {" "}Sources can overlap. Each signal is shown separately from other signals and Coralogix rollups.
      </p>
      {shown.length === 0 && (
        <p className="text-sm text-muted">Waiting for the first native records. Check Coverage for setup steps.</p>
      )}
      <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr))]">
        {shown.map(({ key, label, icon: Icon, unit }) => {
          const signal = data.native[key];
          return (
            <section key={key} aria-label={label} className="rounded-lg border border-hairline bg-card-alt p-3 text-xs">
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                <h3 className="flex items-center gap-2 font-semibold">
                  <Icon size={15} className="text-accent" aria-hidden />{label}
                </h3>
                {signal.count > 0 ? (
                  <span className="rounded-full bg-success-bg px-2 py-0.5 font-medium text-success">
                    {signal.count.toLocaleString()} {unit}{signal.count !== 1 && "s"}
                  </span>
                ) : signal.latest_at && <span className="text-warning">No records in range</span>}
              </div>
              <SignalDetails signal={signal} />
              {detail && !signal.count && (
                <p className="mt-3 text-muted">
                  {signal.latest_at ? "Choose a range that includes the last activity." :
                    data.receiver_enabled ? `Check the Claude Code ${key} exporter and its OTLP endpoint.` :
                    "Enable the receiver to start collecting this signal."}
                </p>
              )}
            </section>
          );
        })}
      </div>
    </Card>
  );
}
