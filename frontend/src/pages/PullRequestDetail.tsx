import { TelemetryLink } from "../components/TelemetryLink";
import { useTelemetry } from "../lib/telemetry";
import { useLocation, useParams } from "react-router";
import { usePullRequestDetail } from "../api/hooks";
import { ModelsBreakdown } from "../components/ModelsBreakdown";
import { SessionsTable } from "../components/SessionsTable";
import { TicketKeyLinks } from "../components/TicketKeyLink";
import { Avatar } from "../components/ui/Avatar";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtDuration, fmtTokens, fmtUsd, fmtUtcDateTime } from "../lib/format";
import { prLabel } from "../lib/pullRequests";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

export function PullRequestDetail() {
  const { prUrl = "" } = useParams();
  const location = useLocation();
  const detail = usePullRequestDetail(prUrl);
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const input = has("session-model-input");
  const output = has("session-model-output");
  const showCost = isAdmin && has("session-model-billing");
  usePageTitle(detail.data ? prLabel(detail.data) : "Pull request");

  if (detail.isLoading && !detail.data) return <ChartSkeleton height={320} />;
  if (!detail.data) return <ErrorState label="Couldn't load pull request" />;

  const pr = detail.data;

  return (
    <div className="flex w-full max-w-[1100px] flex-col gap-3.5">
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-start gap-3">
          <h1 className="min-w-0 flex-1 text-[18px] font-semibold text-primary">
            {prLabel(pr)}
          </h1>
          {import.meta.env.MODE !== "tour" && <a
            href={pr.pr_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-md border border-hairline px-2.5 py-1 text-[12px] font-medium text-accent hover:bg-card-alt"
          >
            Open on GitHub ↗
          </a>}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12px] text-muted">
          <TelemetryLink
            to={{
              pathname: `/repos/${encodeURIComponent(pr.repo)}`,
              search: location.search,
            }}
            className="font-medium hover:text-accent"
          >
            {pr.repo}
          </TelemetryLink>
          {pr.head_branch && (
            <span className="font-mono text-[11.5px]">{pr.head_branch}</span>
          )}
          <TicketKeyLinks keys={pr.ticket_keys} />
          <span>opened {fmtUtcDateTime(pr.created_at)} UTC</span>
          {pr.first_session_at && pr.last_session_at && (
            <span>
              First session {fmtUtcDateTime(pr.first_session_at)} UTC · Last
              session {fmtUtcDateTime(pr.last_session_at)} UTC
            </span>
          )}
          <TelemetryLink
            to={{
              pathname: `/users/${encodeURIComponent(pr.user_email)}`,
              search: location.search,
            }}
            className="inline-flex items-center gap-1.5 hover:text-accent"
          >
            <Avatar
              email={pr.user_email}
              name={pr.user_email.split("@")[0] || pr.user_email}
              size={18}
            />
            {pr.user_email}
          </TelemetryLink>
        </div>
      </div>

      <div
        className={[
          "grid grid-cols-2 gap-3 sm:grid-cols-3",
          showCost ? "xl:grid-cols-5" : "xl:grid-cols-4",
        ].join(" ")}
      >
        {showCost && (
          <StatTile
            label="Cost"
            value={fmtUsd(pr.cost_usd)}
            sub={`${pr.sessions.length.toLocaleString()} sessions`}
          />
        )}
        {(input || output) && <StatTile
          label={input && output ? "Tokens in / out" : input ? "Input tokens" : "Output tokens"}
          value={[
            input && fmtTokens(pr.input_tokens),
            output && fmtTokens(pr.output_tokens),
          ].filter(Boolean).join(" / ")}
        />}
        <StatTile
          label="Active time"
          value={fmtDuration(pr.active_user_seconds + pr.active_cli_seconds)}
          sub={`person ${fmtDuration(pr.active_user_seconds)} · Claude ${fmtDuration(pr.active_cli_seconds)}`}
        />
        <StatTile
          label="Prompts"
          value={pr.prompts.toLocaleString()}
          sub={`${pr.tool_calls.toLocaleString()} tool calls`}
        />
        {!showCost && (
          <StatTile
            label="Sessions"
            value={pr.sessions.length.toLocaleString()}
          />
        )}
      </div>

      <ModelsBreakdown models={pr.models} showCost={showCost} />

      {has("sessions") && <SessionsTable
        rows={pr.sessions}
        showCost={showCost}
        description={showCost ? "Each session's full cost counts toward this PR, so a session behind several PRs is counted in each of them." : "Sessions linked to this PR."}
        ariaLabel="PR sessions"
        emptyLabel="No sessions found for this PR"
      />}
    </div>
  );
}
