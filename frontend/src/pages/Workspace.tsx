import { Check, RefreshCw } from "lucide-react";
import { Link } from "react-router";
import { useWorkspaceDiagnostics } from "../api/hooks";
import type { WorkspaceDiagnostics } from "../api/types";
import { AutomationPanel } from "../components/AutomationPanel";
import { Card } from "../components/ui/Card";
import { fmtRelative } from "../lib/format";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

const links = [
  { to: "/connections", label: "Review sign-in" },
  { to: "/personal", label: "Pair a collector" },
  { to: "/telemetry-coverage", label: "Inspect coverage" },
];

function Setup({ data }: { data: WorkspaceDiagnostics }) {
  const { workspace, steps, configured } = data;
  const next = steps.findIndex(step => !step.complete);
  return <Card title="Workspace setup" actions={
    <span className="text-xs text-muted">{steps.filter(step => step.complete).length} of {steps.length} complete</span>
  }>
    <div>
      <h2 className="text-xl font-semibold tracking-tight text-primary">
        {[workspace.org, workspace.team].filter(Boolean).join(" / ") || "Self-hosted workspace"}
      </h2>
      <p>History retention · {configured.retention_days ? `${configured.retention_days} days` : "Unlimited"}</p>
    </div>
    <ol className="grid gap-3 lg:grid-cols-3">
      {steps.map((step, i) => <li key={step.title} aria-current={next === i ? "step" : undefined}
        className="flex gap-3 rounded-lg border border-hairline bg-card-alt p-3 aria-[current=step]:border-accent">
        <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${step.complete ? "bg-success-bg text-success" : "bg-accent-bg text-accent"}`}>
          {step.complete ? <Check size={15} aria-label="Complete" /> : i + 1}
        </span>
        <div className="flex flex-col items-start gap-1">
          <h3 className="text-[13px] font-semibold text-primary">{i + 1}. {step.title}</h3>
          <p className="mb-1 grow">{step.action}</p>
          {links[i] && <Link className="text-accent" to={links[i].to}>{links[i].label} →</Link>}
        </div>
      </li>)}
    </ol>
  </Card>;
}

const statusLabels = { fresh: "Fresh", stale: "Stale", missing: "Missing" };
const colors = {
  fresh: "bg-success-bg text-success",
  stale: "bg-warning-bg text-warning",
  missing: "bg-surface text-muted",
};

function Signal({ row }: { row: WorkspaceDiagnostics["signals"][number] }) {
  return <article className="min-w-0 space-y-1.5 rounded-lg border border-hairline p-3">
    <div className="flex items-center justify-between">
      <h3 className="font-semibold capitalize text-primary">{row.signal}</h3>
      <span className={`rounded-full px-2 py-0.5 font-medium ${colors[row.status]}`}>{statusLabels[row.status]}</span>
    </div>
    <p>{row.exports} {row.exports === 1 ? "export" : "exports"} · {row.accepted} accepted · {row.rejected} rejected</p>
    <p>Last received · {row.last_received_at ? fmtRelative(row.last_received_at) : "Unavailable"}</p>
    <p>Last accepted · {row.last_accepted_at ? fmtRelative(row.last_accepted_at) : "Unavailable"}</p>
    {row.malformed + row.unsupported + row.too_large > 0 &&
      <p className="text-warning">{row.malformed} malformed · {row.unsupported} unsupported · {row.too_large} oversized</p>}
    {row.missing_fields.length > 0 &&
      <p>Unavailable · <span className="font-mono text-[11px]">{row.missing_fields.join(", ")}</span></p>}
    {row.issues.map(issue => <p className="text-warning" key={issue}>{issue}</p>)}
  </article>;
}

function Diagnostics() {
  const { data, isError, isFetching, refetch } = useWorkspaceDiagnostics();
  const refresh = <button type="button" onClick={() => void refetch()} disabled={isFetching}
    className="inline-flex items-center gap-1.5 text-accent disabled:opacity-60">
    <RefreshCw size={13} className={isFetching ? "animate-spin" : ""} /> Refresh diagnostics
  </button>;
  if (isError) return <Card title="Diagnostics" actions={refresh}>
    <p role="alert">Couldn’t load diagnostics. Check your connection and try again.</p>
  </Card>;
  if (!data) return <p role="status">Checking workspace…</p>;
  const { configured, operations: { collectors, last_rollup, failed_days } } = data;
  return <>
    <Setup data={data} />
    <Card title="Diagnostics" actions={refresh}>
      <p>Since {data.window_start} UTC · OTLP receiver {configured.otlp ? "enabled" : "off"} ·
        Ingest {configured.ingest ? "enabled" : "off"} · Coralogix {configured.coralogix ? "configured" : "off"}</p>
      <div className="grid gap-3 lg:grid-cols-3">
        {data.signals.map(row => <Signal row={row} key={row.signal} />)}
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <p>Collectors · {collectors.recent} recent · {collectors.waiting} waiting · {collectors.stale} stale</p>
        <p>Last CLI rollup · {last_rollup ?? "Unavailable"} · {failed_days} failed days this month</p>
      </div>
    </Card>
  </>;
}

export function Workspace() {
  usePageTitle("Workspace");
  const { isAdmin, demo, isLoading } = useViewer();
  if (isLoading) return <p role="status">Checking access…</p>;
  if (!isAdmin || demo) return <p role="alert">Self-hosted admins only</p>;
  return <div className="grid max-w-7xl gap-4 text-xs leading-relaxed text-muted [overflow-wrap:anywhere]">
    <Diagnostics />
    <AutomationPanel />
  </div>;
}
