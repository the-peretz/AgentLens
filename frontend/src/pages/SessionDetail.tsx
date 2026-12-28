import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation, useParams } from "react-router";
import { useState } from "react";
import {
  Bot,
  CircleAlert,
  CircleDot,
  CirclePlay,
  CircleStop,
  Cable,
  FileText,
  MessageSquare,
  Sparkles,
  Terminal,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import { useSessionDetail } from "../api/hooks";
import type { SessionSpan, SessionSummary } from "../api/types";
import { TicketKeyLinks } from "../components/TicketKeyLink";
import { Avatar } from "../components/ui/Avatar";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { fmtDuration, fmtTokens, fmtUsd, parseUtc } from "../lib/format";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function displayName(summary: SessionSummary): string {
  return (
    summary.user_name.trim() ||
    summary.user_email.split("@")[0] ||
    summary.user_email
  );
}

function sessionDuration(summary: SessionSummary): number | null {
  if (!summary.started_at || !summary.ended_at) return null;
  return (
    (parseUtc(summary.ended_at).getTime() -
      parseUtc(summary.started_at).getTime()) /
    1000
  );
}

/** True when two Dates fall on different LOCAL calendar days (viewer's timezone, matching the rest of this display). */
function isDifferentLocalDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() !== b.getFullYear() ||
    a.getMonth() !== b.getMonth() ||
    a.getDate() !== b.getDate()
  );
}

function dateRange(summary: SessionSummary): string {
  if (!summary.started_at) return summary.terminal_type || "";
  const start = parseUtc(summary.started_at);
  const started = start.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
  let end = "active";
  if (summary.ended_at) {
    const endDate = parseUtc(summary.ended_at);
    end = isDifferentLocalDay(start, endDate)
      ? endDate.toLocaleString(undefined, {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        })
      : endDate.toLocaleTimeString(undefined, {
          hour: "2-digit",
          minute: "2-digit",
        });
  }
  return ["" + started + " – " + end + " local", summary.terminal_type]
    .filter(Boolean)
    .join(" · ");
}

interface SpanStyle {
  Icon: LucideIcon;
  tone: string;
  background: string;
}

const spanStyles: Record<string, SpanStyle> = {
  "session.start": {
    Icon: CirclePlay,
    tone: "text-accent",
    background: "bg-accent-bg",
  },
  "session.stop": {
    Icon: CircleStop,
    tone: "text-muted",
    background: "bg-card-alt",
  },
  "user.prompt": {
    Icon: MessageSquare,
    tone: "text-muted",
    background: "bg-card-alt",
  },
  "api.request": {
    Icon: Terminal,
    tone: "text-accent",
    background: "bg-accent-bg",
  },
  "tool.result": {
    Icon: Wrench,
    tone: "text-muted",
    background: "bg-card-alt",
  },
  "skill.invoke": {
    Icon: Sparkles,
    tone: "text-chart-2",
    background: "bg-card-alt",
  },
  "skill.result": {
    Icon: Sparkles,
    tone: "text-chart-2",
    background: "bg-card-alt",
  },
  "subagent.start": {
    Icon: Bot,
    tone: "text-chart-3",
    background: "bg-card-alt",
  },
  "api.error": {
    Icon: CircleAlert,
    tone: "text-danger",
    background: "bg-danger-bg",
  },
  "mcp.connection": {
    Icon: Cable,
    tone: "text-chart-4",
    background: "bg-card-alt",
  },
  "context.loaded": {
    Icon: FileText,
    tone: "text-muted",
    background: "bg-card-alt",
  },
};


const UNKNOWN_SPAN_STYLE: SpanStyle = {
  Icon: CircleDot,
  tone: "text-muted",
  background: "bg-card-alt",
};

function spanMeta(span: SessionSpan): string {
  const fields = [
    span.tool_name,
    span.model,
    span.skill_name,
    span.subagent_type,
  ].filter((field): field is string => Boolean(field));
  return fields.join(" · ");
}

/**
 * Renders a span timestamp as 24h HH:MM in the viewer's LOCAL timezone.
 *
 * The locale is pinned to en-US rather than left as `undefined`: the mockup
 * (Session Detail.dc.html:112-125) shows Latin-digit 24h times, and a host
 * locale like ar-EG would otherwise render Arabic-Indic digits (٠٩:٠٥).
 * `hourCycle: "h23"` is the unambiguous spelling of "00:05, not 24:05"
 * across ICU builds. Only the digits and clock are fixed — the timezone
 * still follows the viewer.
 *
 * `timestamp` is null when the backend could not parse the underlying span
 * timestamp (`_iso_from_span_ts` returning None) — render an em dash rather
 * than feeding `null` to `parseUtc` and getting "Invalid Date" in the UI.
 */
function spanTime(timestamp: string | null): string {
  if (!timestamp) return "—";
  return parseUtc(timestamp).toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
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
      <span className="text-[10.5px] text-faint">{label}</span>
      <span
        className={[
          "tabular-nums text-[14px] font-semibold",
          danger ? "text-danger" : "text-primary",
        ].join(" ")}
      >
        {value}
      </span>
    </div>
  );
}

const INITIAL_SPAN_COUNT = 14;

function Timeline({
  spans,
  showCost,
}: {
  spans: SessionSpan[];
  showCost: boolean;
}) {
  const [visibleCount, setVisibleCount] = useState(INITIAL_SPAN_COUNT);
  const visibleSpans = spans.slice(0, visibleCount);
  const timelineId = "session-timeline";
  const canReveal = spans.length > INITIAL_SPAN_COUNT;
  const expanded = visibleCount >= spans.length;
  return (
    <Card
      title="Timeline"
      actions={
        <span className="text-[11.5px] text-faint">
          {spans.length} spans · showing {visibleSpans.length}
        </span>
      }
    >
      <div
        id={timelineId}
        role="region"
        aria-label="Timeline"
        className="flex flex-col gap-0.5"
      >
        {visibleSpans.map((span, index) => {
          const style = spanStyles[span.op] ?? UNKNOWN_SPAN_STYLE;
          const { Icon } = style;
          const meta = spanMeta(span);
          return (
            <div
              key={`${span.ts}-${span.op}-${index}`}
              className="flex min-h-[34px] gap-3"
            >
              <time className="w-11 flex-none pt-1 text-right font-mono text-[10.5px] text-faint">
                {spanTime(span.ts)}
              </time>
              <div className="flex w-[22px] flex-none flex-col items-center">
                <span
                  className={[
                    "flex h-[22px] w-[22px] items-center justify-center rounded-full border border-hairline",
                    style.tone,
                    style.background,
                  ].join(" ")}
                >
                  <Icon size={11} strokeWidth={1.6} />
                </span>
                {index < visibleSpans.length - 1 && (
                  <span className="w-px flex-1 bg-hairline" />
                )}
              </div>
              <div className="flex min-w-0 flex-1 flex-col gap-1 pb-2.5 pt-0.5">
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-semibold text-primary">
                    {span.op}
                  </span>
                  {meta && (
                    <span className="truncate text-[11px] text-muted">
                      {meta}
                    </span>
                  )}
                  <span className="flex-1" />
                  {showCost &&
                    span.op === "api.request" &&
                    span.cost_usd !== null && (
                      <span className="tabular-nums text-[11px] text-faint">
                        {fmtUsd(span.cost_usd, { decimals: 4 })}
                      </span>
                    )}
                </div>
                {span.command_family && (
                  <code className="max-w-[640px] truncate rounded-md border border-hairline bg-card-alt px-2 py-1 font-mono text-[11px] text-muted">
                    {span.command_family}
                  </code>
                )}
              </div>
            </div>
          );
        })}
      </div>
      {canReveal && (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={timelineId}
          onClick={() => setVisibleCount(spans.length)}
          className="self-center pt-2 text-[12px] text-accent hover:opacity-80"
        >
          {expanded
            ? `Showing all ${spans.length} spans`
            : `Show all ${spans.length} spans ↓`}
        </button>
      )}
    </Card>
  );
}

export function SessionDetail() {
  const { id = "" } = useParams();
  const location = useLocation();
  const detail = useSessionDetail(id);
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showTokens = has("session-input") || has("session-output");
  const showCost = isAdmin && has("session-billing");
  usePageTitle(
    detail.data?.summary ? displayName(detail.data.summary) : "Session detail",
  );

  if (detail.isLoading && !detail.data) return <ChartSkeleton height={320} />;
  if (detail.isError && !detail.data)
    return <ErrorState label="Couldn't load session" />;
  if (!detail.data) return <ErrorState label="Couldn't load session" />;

  const { summary, spans, live_unavailable: liveUnavailable } = detail.data;
  return (
    <div className="flex w-full max-w-[1100px] flex-col gap-3.5">
      <Link
        to={{ pathname: "/sessions", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← Sessions
      </Link>
      {liveUnavailable && (
        <div
          role="alert"
          className="rounded-card border border-hairline bg-warning-bg px-4 py-2.5 text-[12.5px] text-warning"
        >
          Live span detail temporarily unavailable
        </div>
      )}
      {summary && (
        <Card className="!flex-row flex-wrap items-center gap-3 px-[18px] py-4">
          <Avatar
            email={summary.user_email}
            name={displayName(summary)}
            size={34}
          />
          <div className="flex min-w-[180px] flex-col gap-0.5">
            <p className="text-[14px] font-semibold text-primary">
              {displayName(summary)}
            </p>
            <span className="text-[11px] text-faint">{dateRange(summary)}</span>
          </div>
          <span className="rounded border border-hairline bg-card-alt px-2 py-0.5 font-mono text-[11px] text-primary">
            {summary.repo || "—"}
          </span>
          <span className="font-mono text-[11px] text-faint">
            {summary.branch || "—"}
          </span>
          <TicketKeyLinks keys={summary.ticket_keys} />
          <span className="font-mono text-[11px] text-muted">
            {summary.model || "—"}
          </span>
          <div className="flex-1" />
          <div className="flex flex-wrap gap-x-6 gap-y-3">
            <InlineTotal
              label="Duration"
              value={
                summary.ended_at
                  ? fmtDuration(sessionDuration(summary))
                  : "active"
              }
            />
            <InlineTotal
              label="Prompts"
              value={summary.prompts.toLocaleString()}
            />
            <InlineTotal
              label="Tool calls"
              value={summary.tool_calls.toLocaleString()}
            />
            {showTokens && <InlineTotal
              label="Tokens"
              value={fmtTokens(summary.input_tokens + summary.output_tokens)}
            />}
            {showCost && (
              <InlineTotal label="Cost" value={fmtUsd(summary.cost_usd)} />
            )}
            <InlineTotal
              label="Errors"
              value={summary.api_errors.toLocaleString()}
              danger={summary.api_errors > 0}
            />
          </div>
        </Card>
      )}
      {spans.length > 0 ? (
        <Timeline spans={spans} showCost={showCost} />
      ) : liveUnavailable ? (
        <EmptyState label="No live spans returned" />
      ) : (
        <EmptyState label="Span detail no longer retained" />
      )}
    </div>
  );
}
