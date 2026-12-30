import { useState } from "react";
import { Link } from "react-router";
import type {
  SecurityAreaKey,
  SecurityBoardResponse,
  SecurityFinding,
  SecuritySeverity,
} from "../../api/types";
import { fmtUtcDate, parseUtc } from "../../lib/format";
import { Badge, type BadgeTone } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { StatTile } from "../ui/StatTile";
import { useGroupFilter } from "../../lib/useGroupFilter";
import { ExternalCodeTable } from "./ExternalCodeTable";
import { TeamHeatmap } from "./TeamHeatmap";

const SEVERITY_TONE: Record<SecuritySeverity, BadgeTone> = {
  high: "danger",
  medium: "warning",
  low: "accent",
};

const TILE_ACCENT: Record<SecuritySeverity, string> = {
  high: "border-l-4 border-danger",
  medium: "border-l-4 border-warning",
  low: "border-l-4 border-accent",
};

const AREA_LABEL: Record<SecurityAreaKey, string> = {
  identity: "Identity",
  commands: "Commands",
  mcp: "MCP servers",
  external_code: "Code outside the org",
  coverage: "Coverage",
};

const DRAWER_AREA = "commands";

function windowLine(week_start: string, week_end: string) {
  const start = fmtUtcDate(week_start);
  const end = fmtUtcDate(week_end);
  const sameMonth = start.split(" ")[0] === end.split(" ")[0];
  const endText = sameMonth ? end.split(" ")[1] : end;
  return `Week of ${start}–${endText}, compared with the 8 weeks before`;
}

function fullDate(iso: string) {
  return parseUtc(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

function IdentityEvidence({ finding }: { finding: SecurityFinding }) {
  const e = finding.evidence;
  const parts: string[] = [];
  if (typeof e.org_ids === "object" && Array.isArray(e.org_ids))
    parts.push(`org ${(e.org_ids as string[]).join(", ")}`);
  if (typeof e.requests === "number") parts.push(`${e.requests} requests`);
  if (typeof e.days_active === "number")
    parts.push(`${e.days_active} days active`);
  if (typeof e.first_seen === "string")
    parts.push(`first seen ${e.first_seen}`);
  if (typeof e.last_seen === "string") parts.push(`last seen ${e.last_seen}`);
  if (typeof e.deactivated_at === "string")
    parts.push(`deactivated ${e.deactivated_at.slice(0, 10)}`);
  if (typeof e.first_after === "string")
    parts.push(`active ${e.first_after} to ${String(e.last_after)}`);
  return (
    <div className="flex flex-col gap-0.5">
      <span className="font-mono">
        {typeof e.domain === "string"
          ? `${finding.entity_key} · ${e.domain}`
          : finding.entity_key}
      </span>
      <span className="text-muted">{finding.detail}</span>
      {parts.length > 0 && (
        <span className="text-faint">{parts.join(" · ")}</span>
      )}
    </div>
  );
}

function FindingRow({
  finding,
  onOpenUser,
}: {
  finding: SecurityFinding;
  onOpenUser?: (email: string) => void;
}) {
  if (finding.area === DRAWER_AREA && onOpenUser)
    return (
      <button
        type="button"
        onClick={() => onOpenUser(finding.entity_key)}
        className="flex w-full flex-col items-start gap-0.5 text-left hover:bg-card-alt"
      >
        <span className="font-mono">{finding.entity_key}</span>
        <span className="text-muted">{finding.detail}</span>
      </button>
    );
  if (finding.area === "identity")
    return <IdentityEvidence finding={finding} />;
  return (
    <div className="flex flex-col gap-0.5">
      <span className="font-mono">{finding.entity_key}</span>
      <span className="text-muted">{finding.detail}</span>
    </div>
  );
}

function FindingGroup({
  title,
  severity,
  findings,
  onOpenUser,
}: {
  title: string;
  severity: SecuritySeverity;
  findings: SecurityFinding[];
  onOpenUser?: (email: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <li className="flex flex-col gap-2 py-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 text-left text-[12.5px]"
      >
        <Badge tone={SEVERITY_TONE[severity]}>{severity}</Badge>
        <span className="font-medium text-primary">{title}</span>
        <span className="text-faint">{findings.length}</span>
      </button>
      {open && (
        <ul className="flex flex-col gap-2 pl-4 text-[12px]">
          {findings.map((f) => (
            <li key={f.id}>
              <FindingRow finding={f} onOpenUser={onOpenUser} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function PostureBoard({
  board,
  onOpenUser,
}: {
  board: SecurityBoardResponse;
  onOpenUser?: (email: string) => void;
}) {
  const [filter, setFilter] = useState<SecurityAreaKey | null>(null);
  const { setGroup } = useGroupFilter();
  if (!board.window)
    return (
      <section aria-label="Security posture">
        <EmptyState label="No security data yet. The board fills in after the nightly rollup." />
      </section>
    );

  const { notes, window } = board;
  const byRule = new Map<string, SecurityFinding[]>();
  for (const f of board.findings) {
    if (filter && f.area !== filter) continue;
    byRule.set(f.rule, [...(byRule.get(f.rule) ?? []), f]);
  }

  const tile = (key: SecurityAreaKey) => {
    const area = board.areas.find((a) => a.key === key);
    if (!area) return null;
    const s = area.stats;
    let value: string | number = area.count;
    let sub: React.ReactNode = null;
    if (key === "identity")
      sub = (
        <div className="flex flex-col">
          <span>
            {s.external_accounts ?? 0} outside ·{" "}
            {s.active_after_deactivation ?? 0} active after deactivation ·{" "}
            {s.holds_seat ?? 0} hold a seat
          </span>
          {(s.approved_external_accounts ?? 0) > 0 && (
            <span>
              {s.approved_external_accounts} approved outside account
              {s.approved_external_accounts === 1 ? "" : "s"} hidden
            </span>
          )}
        </div>
      );
    else if (key === "commands")
      sub = `findings this week: ${s.command_spike ?? 0} jump · ${s.credential_tool_first_use ?? 0} first use · ${s.credential_plus_network ?? 0} credential + network · ${s.team_outlier ?? 0} odd one out`;
    else if (key === "mcp")
      sub = `new this week · ${s.servers_30d ?? 0} servers in 30 days · ${s.rare_servers_30d ?? 0} used by 2 or fewer people`;
    else if (key === "external_code")
      sub = `${s.owners ?? 0} owners · ${s.prs_60d ?? 0} PRs in 60 days`;
    else {
      const total = s.total_seats ?? 0;
      const active = s.active_seats ?? 0;
      value = total === 0 ? "—" : `${Math.round((active / total) * 100)}%`;
      sub = `${total - active} seats without telemetry · ${s.no_team_users ?? 0} people in no team`;
    }
    return (
      <div key={key} className="flex flex-col gap-1">
        {/* Accent lives on a wrapper: StatTile always sets border-hairline,
            which would out-rank a border colour passed through its className. */}
        <div
          data-accent={area.severity ?? "none"}
          className={[
            "rounded-card",
            area.severity ? TILE_ACCENT[area.severity] : "",
          ].join(" ")}
        >
          <button
            type="button"
            aria-pressed={filter === key}
            onClick={() => setFilter((cur) => (cur === key ? null : key))}
            className="text-left"
          >
            <StatTile
              label={AREA_LABEL[key]}
              value={value}
              sub={sub}
              className={filter === key ? "bg-card-alt" : ""}
            />
          </button>
        </div>
        {key === "coverage" && (
          <Link
            to="/seats"
            className="text-[11.5px] text-accent hover:underline"
          >
            Seat adoption
          </Link>
        )}
      </div>
    );
  };

  const noTeam = board.areas.find((a) => a.key === "coverage")?.stats
    .no_team_users;

  return (
    <section aria-label="Security posture" className="flex flex-col gap-3">
      <p className="text-[12px] text-muted">
        {windowLine(window.week_start, window.week_end)}
      </p>
      {notes.command_window === null && (
        <p className="text-[12px] text-warning">
          No command data for this period, so command checks are off.
        </p>
      )}
      {notes.command_window && notes.command_window.week_end !== window.week_end && (
        <p className="text-[12px] text-warning">
          Command checks and the heatmap stop earlier.{" "}
          {windowLine(notes.command_window.week_start, notes.command_window.week_end)}
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {(Object.keys(AREA_LABEL) as SecurityAreaKey[]).map(tile)}
      </div>
      {filter === "external_code" && (
        <ExternalCodeTable data={board.external_code} />
      )}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
        <TeamHeatmap
          heatmap={board.heatmap}
          noTeamUsers={noTeam ?? 0}
          onSelectTeam={setGroup}
        />
        <div className="min-w-0 flex-1">
          <ul
            aria-label="Findings"
            className="flex flex-col divide-y divide-hairline"
          >
            {byRule.size === 0 && (
              <li className="py-2 text-[12.5px] text-faint">
                No findings{filter ? " in this area" : ""}.
              </li>
            )}
            {[...byRule.entries()].map(([rule, list]) => (
              <FindingGroup
                key={rule}
                title={list[0]!.title}
                severity={list[0]!.severity}
                findings={list}
                onOpenUser={onOpenUser}
              />
            ))}
          </ul>
        </div>
      </div>
      <div className="flex flex-col gap-0.5 text-[11.5px] text-faint">
        <p>Commands are CLI only and identified by their first word.</p>
        {noTeam !== undefined && (
          <p>
            Teams come from identity provider groups. {noTeam} active people are in no
            team.
          </p>
        )}
        {notes.org_list_updated_at && (
          <p>Org list last updated {fullDate(notes.org_list_updated_at)}.</p>
        )}
        <p>
          Coverage counts seats that send telemetry; an unused seat and an
          unmonitored one look the same.
        </p>
        {!notes.baseline_ok && (
          <p className="text-warning">
            The baseline is too short for jump, first-use and odd-one-out
            findings.
          </p>
        )}
        {!notes.mcp_history_ok && (
          <p className="text-warning">
            MCP history is too short; new-server findings are off.
          </p>
        )}
        {!notes.unknown_org_check && (
          <p className="text-warning">
            Org list is empty; unknown-org check skipped.
          </p>
        )}
      </div>
    </section>
  );
}
