import { ExternalLink } from "lucide-react";
import { useTelemetryCoverage } from "../api/hooks";
import { NativeActivity } from "../components/NativeActivity";
import { Card } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

export function TelemetryCoverage() {
  usePageTitle("Telemetry Coverage");
  const { demo, email, isLoading, isAdmin, isSecurity } = useViewer();
  const { data, isError } = useTelemetryCoverage(useDateRange());
  if (!isLoading && !email) return <ErrorState label="Sign in to check telemetry coverage" />;
  if (isError) return <ErrorState label="Couldn't load telemetry coverage" />;
  if (!data) return <p role="status">Checking telemetry coverage…</p>;

  const custom = data.custom_signals.filter(key =>
    (isAdmin || !key.endsWith("billing")) && (isSecurity || !key.startsWith("security-"))
  );
  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-4 text-xs">
      {demo ? (
        <Card title="Read-only demo">
          <p className="text-muted">
            This demo uses synthetic data. Deploy AgentLens for your team to receive live Claude Code telemetry.
          </p>
          <a className="inline-flex items-center gap-1 self-start text-accent" target="_blank" rel="noreferrer"
             href="https://github.com/the-peretz/AgentLens/blob/main/docs/self-hosting.md">
            Team deployment guide <ExternalLink size={12} aria-hidden />
          </a>
        </Card>
      ) : (
        <Card title="Claude Code · OpenTelemetry" actions={
          <a className="inline-flex items-center gap-1 text-accent" target="_blank" rel="noreferrer"
             href="https://github.com/the-peretz/AgentLens/blob/main/docs/native-telemetry.md">
            Setup guide <ExternalLink size={12} aria-hidden />
          </a>
        }>
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full px-2 py-1 font-medium ${data.receiver_enabled
              ? "bg-success-bg text-success" : "bg-card-alt text-muted"}`}>
              Receiver {data.receiver_enabled ? "enabled" : "disabled"}
            </span>
            <p className="text-muted">{data.receiver_enabled
              ? "Only measured fields appear below. A zero means the exporter reported zero."
              : "Ask an administrator to enable native ingestion. Retained records remain visible."}</p>
          </div>
        </Card>
      )}
      {!demo && <NativeActivity data={data} detail />}
      <Card title={demo ? "Synthetic rollups" : "Coralogix rollups · retained history"}>
        {!demo && (
          <p className="text-muted">
            These reports require custom events from your instrumentation and scheduled Coralogix queries.
            Native OTLP exports and personal collector uploads do not populate these rollups.
          </p>
        )}
        {custom.length ? (
          <ul className="flex flex-wrap gap-1.5">
            {custom.map(key => (
              <li key={key} className="rounded-md bg-card-alt px-2 py-1 capitalize">
                {key.replaceAll("-", " ")}
              </li>
            ))}
          </ul>
        ) : <p className="text-muted">No rollups available.</p>}
        {!demo && <ul className="space-y-1.5 text-muted">
          {!custom.includes("pull-requests") && (
            <li>Native PR counters only report totals. For searchable pull requests, collect individual pull request records.</li>
          )}
          {!custom.includes("sessions") && (
            <li>For session details, send session events with a session ID to Coralogix.</li>
          )}
          {!custom.includes("users") && (
            <li>For user and group breakdowns, collect daily user rollups.</li>
          )}
        </ul>}
      </Card>
    </div>
  );
}
