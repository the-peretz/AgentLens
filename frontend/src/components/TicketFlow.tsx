import { Link, useLocation, useNavigate } from "react-router";
import type { TicketDetailResponse } from "../api/types";
import { fmtDuration, fmtUsd, fmtUtcDateTime, parseUtc } from "../lib/format";
import { Card } from "./ui/Card";

type Sessions = TicketDetailResponse["sessions"];
type PullRequests = TicketDetailResponse["pull_requests"];

export interface TicketFlowProps {
  sessions: Sessions;
  pullRequests: PullRequests;
  /** Admin-only: adds the cost to a session bar's tooltip. */
  showCost: boolean;
}

/** Minimum bar width (percent of the axis) so an open-ended session stays visible. */
const MIN_BAR_PCT = 0.8;
const AXIS_PADDING = 0.05;
const HOUR_MS = 3_600_000;

interface FlowEvent {
  at: number;
  /** Tie-break at the same instant: started, then PR, then ended. */
  rank: number;
  text: string;
}

function ms(iso: string | null): number | null {
  if (!iso) return null;
  const t = parseUtc(iso).getTime();
  return Number.isFinite(t) ? t : null;
}

function personName(email: string): string {
  return email.split("@")[0] || email;
}

function buildEvents(sessions: Sessions, pullRequests: PullRequests) {
  const events: FlowEvent[] = [];
  for (const s of sessions) {
    const start = ms(s.started_at);
    const end = ms(s.ended_at);
    if (start !== null) {
      events.push({
        at: start,
        rank: 0,
        text: `Session started on ${s.branch} · ${s.user_email}`,
      });
    }
    if (start !== null && end !== null) {
      events.push({
        at: end,
        rank: 2,
        text: `Session ended · ${fmtDuration((end - start) / 1000)} wall clock, ${fmtDuration(s.active_user_seconds + s.active_cli_seconds)} active`,
      });
    }
  }
  const seenSessions = new Set<string>();
  const byTime = [...pullRequests].sort(
    (a, b) => (ms(a.created_at) ?? 0) - (ms(b.created_at) ?? 0),
  );
  for (const pr of byTime) {
    const at = ms(pr.created_at);
    if (at === null) continue;
    const behind = sessions
      .filter((s) => s.pr_urls.includes(pr.pr_url) && ms(s.started_at) !== null)
      .sort((a, b) => (ms(a.started_at) ?? 0) - (ms(b.started_at) ?? 0));
    let suffix = "";
    const session = behind[0];
    if (session) {
      if (seenSessions.has(session.session_id)) {
        suffix = " · same session";
      } else {
        const start = ms(session.started_at) as number;
        suffix = ` · ${fmtDuration(Math.max(0, at - start) / 1000)} after start`;
      }
      seenSessions.add(session.session_id);
    }
    events.push({ at, rank: 1, text: `PR opened: ${pr.title}${suffix}` });
  }
  return events.sort((a, b) => a.at - b.at || a.rank - b.rank);
}

/**
 * Time chart of a ticket's work: a lane of session bars per person and a lane
 * of PR diamonds, over an axis padded 5% either side, with the same story as a
 * list underneath. Plain divs with percentage positions.
 */
export function TicketFlow({
  sessions,
  pullRequests,
  showCost,
}: TicketFlowProps) {
  const { search } = useLocation();
  const navigate = useNavigate();

  const points: number[] = [];
  for (const s of sessions) {
    for (const t of [ms(s.started_at), ms(s.ended_at)]) {
      if (t !== null) points.push(t);
    }
  }
  for (const pr of pullRequests) {
    const t = ms(pr.created_at);
    if (t !== null) points.push(t);
  }
  if (points.length === 0) return null;

  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max > min ? max - min : HOUR_MS;
  const lo = min - span * AXIS_PADDING;
  const total = span * (1 + 2 * AXIS_PADDING);
  const pct = (t: number) => ((t - lo) / total) * 100;

  const people: string[] = [];
  for (const s of sessions) {
    if (!people.includes(s.user_email)) people.push(s.user_email);
  }
  const events = buildEvents(sessions, pullRequests);

  return (
    <Card title="Flow">
      <div className="flex flex-col gap-2">
        {people.map((email) => (
          <div key={email} className="flex items-center gap-3">
            <div className="w-[110px] flex-none truncate text-[11.5px] text-muted">
              {personName(email)}
            </div>
            <div className="relative h-6 flex-1 rounded-md bg-card-alt">
              {sessions
                .filter((s) => s.user_email === email && s.started_at)
                .map((s) => {
                  const start = ms(s.started_at) as number;
                  const end = ms(s.ended_at);
                  const left = pct(start);
                  const width = Math.max(
                    MIN_BAR_PCT,
                    end !== null ? pct(end) - left : 0,
                  );
                  const tip = [
                    `Started ${fmtUtcDateTime(s.started_at as string)} UTC`,
                    s.model ?? "unknown model",
                    ...(showCost ? [fmtUsd(s.cost_usd)] : []),
                  ].join(" · ");
                  return (
                    <button
                      key={s.session_id}
                      type="button"
                      data-testid="flow-bar"
                      title={tip}
                      aria-label={`Session by ${personName(email)}: ${tip}`}
                      onClick={() =>
                        navigate({
                          pathname: `/sessions/${encodeURIComponent(s.session_id)}`,
                          search,
                        })
                      }
                      className="absolute top-1 h-4 rounded-sm bg-accent hover:opacity-80"
                      style={{ left: `${left}%`, width: `${width}%` }}
                    />
                  );
                })}
            </div>
          </div>
        ))}
        <div className="flex items-center gap-3">
          <div className="w-[110px] flex-none text-[11.5px] text-muted">
            Pull requests
          </div>
          <div className="relative h-6 flex-1 rounded-md bg-card-alt">
            {pullRequests.map((pr) => {
              const at = ms(pr.created_at);
              if (at === null) return null;
              return (
                <Link
                  key={pr.pr_url}
                  data-testid="flow-diamond"
                  to={{
                    pathname: `/pull-requests/${encodeURIComponent(pr.pr_url)}`,
                    search,
                  }}
                  title={`PR #${pr.number} opened ${fmtUtcDateTime(pr.created_at)} UTC`}
                  aria-label={`PR #${pr.number}: ${pr.title}`}
                  className="absolute top-[6px] h-3 w-3 -translate-x-1/2 rotate-45 bg-success"
                  style={{ left: `${pct(at)}%` }}
                />
              );
            })}
          </div>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-faint">
          <div className="w-[110px] flex-none" />
          <div className="flex flex-1 justify-between">
            <span>{fmtUtcDateTime(new Date(min).toISOString())} UTC</span>
            <span>{fmtUtcDateTime(new Date(max).toISOString())} UTC</span>
          </div>
        </div>
      </div>
      <ol aria-label="Ticket events" className="flex flex-col gap-1.5">
        {events.map((e, i) => (
          <li key={i} className="flex gap-3 text-[12px] text-muted">
            <span className="w-[110px] flex-none tabular-nums text-faint">
              {fmtUtcDateTime(new Date(e.at).toISOString())}
            </span>
            <span>{e.text}</span>
          </li>
        ))}
      </ol>
    </Card>
  );
}
