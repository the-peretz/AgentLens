import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useExtraUsage, useExtraUsageMonths } from "../api/hooks";
import { monthSuffix } from "../components/extra_usage/monthStatus";
import type {
  ExtraUsageMember,
  ExtraUsageMonthResponse,
  ExtraUsageMonthTeam,
  ExtraUsagePeriod,
  ExtraUsageResponse,
  ExtraUsageTeam,
  ExtraUsageUploadResultResponse,
  ExtraUsageWindow,
} from "../api/types";
import { MonthlyTrend } from "../components/extra_usage/MonthlyTrend";
import { UploadModal } from "../components/extra_usage/UploadModal";
import { Avatar } from "../components/ui/Avatar";
import { Badge } from "../components/ui/Badge";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { StatTileRowSkeleton, TableSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import {
  fmtMonthYear,
  fmtRelative,
  fmtUsd,
  fmtUtcDate,
  fmtUtcDateTime,
  parseUtc,
} from "../lib/format";
import { usePageTitle } from "../lib/usePageHeader";

const WINDOWS: ExtraUsageWindow[] = import.meta.env.MODE === "tour" ? [30] : [30, 60, 90];

/** Below this, a team's summed export spend and claude.ai's budget total are
 *  treated as agreeing (rounding, and the budget being post-discount). */
const BUDGET_TOLERANCE_USD = 1;

function isMonthReport(
  report: ExtraUsageResponse,
): report is ExtraUsageMonthResponse {
  return "month" in report;
}

/** Spend and budget describe the same span only when the month is final, or
 *  the budget was read no later than the export was fetched. The budget is
 *  claude.ai's LIVE month-to-date total; the export stops at `uploaded_at`
 *  (`data_until` is a bare date, too coarse to compare against a timestamp). */
function sameSpan(team: ExtraUsageMonthTeam): boolean {
  if (team.complete) return true;
  if (team.budget_as_of === null) return false;
  return (
    parseUtc(team.budget_as_of).getTime() <=
    parseUtc(team.uploaded_at).getTime()
  );
}

/** A mismatch warning when the export's spend and claude.ai's budget total
 *  disagree over the same span; otherwise the budget as neutral info (it is
 *  ahead of the export, so a gap proves nothing). Null without a snapshot. */
function budgetNote(team: ExtraUsageMonthTeam): string | null {
  if (team.budget_used_usd === null) return null;
  if (!sameSpan(team)) {
    const asOf = team.budget_as_of
      ? ` as of ${fmtUtcDateTime(team.budget_as_of)} UTC`
      : "";
    return `claude.ai budget ${fmtUsd(team.budget_used_usd)}${asOf} (snapshot)`;
  }
  const gap = team.budget_used_usd - team.spend_usd;
  if (Math.abs(gap) < BUDGET_TOLERANCE_USD) return null;
  return `claude.ai budget says ${fmtUsd(team.budget_used_usd)}`;
}

/** "corp: data through Sep 30, 04:00 UTC · corp 2: data through Sep 27" for
 *  the teams whose export stops on or before the month's end. Teams sharing a
 *  cut-off are grouped. The time comes from `uploaded_at` (same UTC day as
 *  `data_until` whenever a team is incomplete). Null when none qualify. */
function unfinishedNote(teams: ExtraUsageMonthTeam[]): string | null {
  const byCutoff = new Map<string, string[]>();
  for (const t of teams) {
    if (t.complete) continue;
    const label = t.uploaded_at.startsWith(t.data_until)
      ? `${fmtUtcDateTime(t.uploaded_at)} UTC`
      : fmtUtcDate(t.data_until);
    byCutoff.set(label, [...(byCutoff.get(label) ?? []), t.org_name]);
  }
  if (byCutoff.size === 0) return null;
  return [...byCutoff]
    .map(([label, orgs]) => `${orgs.join(", ")}: data through ${label}`)
    .join(" · ");
}

function isPremium(member: ExtraUsageMember): boolean {
  return member.seat_tier === "premium";
}
function memberName(member: ExtraUsageMember): string {
  return member.name.trim() || member.email;
}
function titleCase(value: string): string {
  return value.replace(/\b\w/g, (character) => character.toUpperCase());
}

/** Emails appearing on more than one team plan's row set. Their api_cost_usd
 *  is the person's FULL cost on each row (cost is keyed by email, not team),
 *  so those cells get a tooltip saying so. */
function multiTeamEmails(members: ExtraUsageMember[]): Set<string> {
  const teamsByEmail = new Map<string, Set<string>>();
  for (const m of members) {
    const seen = teamsByEmail.get(m.email) ?? new Set<string>();
    seen.add(m.org_name);
    teamsByEmail.set(m.email, seen);
  }
  return new Set(
    [...teamsByEmail]
      .filter(([, teams]) => teams.size > 1)
      .map(([email]) => email),
  );
}

function extraUsageColumns(multiTeam: Set<string>): Column<ExtraUsageMember>[] {
  return [
    {
      key: "email",
      header: "Member",
      width: "minmax(220px, 1.5fr)",
      exportValue: (m) => `${memberName(m)} ${m.email}`,
      render: (m) => (
        <span className="flex min-w-0 items-center gap-2.5">
          <Avatar email={m.email} name={memberName(m)} />
          <span className="flex min-w-0 flex-col">
            <span className="truncate font-medium text-primary">
              {memberName(m)}
            </span>
            <span className="truncate font-mono text-[11px] text-faint">
              {m.email}
            </span>
          </span>
        </span>
      ),
    },
    {
      key: "org_name",
      header: "Team",
      width: "minmax(120px, 1fr)",
      exportValue: (m) => m.org_name,
      render: (m) => <span className="text-muted">{m.org_name}</span>,
    },
    {
      key: "seat_tier",
      header: "Seat tier",
      width: "100px",
      exportValue: (m) => m.seat_tier,
      render: (m) => (
        <Badge tone={isPremium(m) ? "accent" : "neutral"}>
          {m.seat_tier ? titleCase(m.seat_tier) : "—"}
        </Badge>
      ),
    },
    {
      key: "spend_usd",
      header: "Extra spend",
      width: "110px",
      align: "right",
      sortValue: (m) => m.spend_usd,
      exportValue: (m) => m.spend_usd,
      render: (m) => (
        <span className="tabular-nums font-medium text-primary">
          {fmtUsd(m.spend_usd)}
        </span>
      ),
    },
    {
      key: "last_active",
      header: "Last active",
      width: "110px",
      align: "right",
      sortValue: (m) =>
        m.last_active ? parseUtc(m.last_active).getTime() : null,
      exportValue: (m) =>
        m.last_active ? fmtRelative(m.last_active) : "Never",
      render: (m) =>
        m.last_active ? (
          <span className="text-muted">{fmtRelative(m.last_active)}</span>
        ) : (
          <Badge tone="neutral">Never</Badge>
        ),
    },
    {
      key: "days_active",
      header: "Days active",
      width: "90px",
      align: "right",
      sortValue: (m) => m.days_active,
      exportValue: (m) => m.days_active,
      render: (m) => <span className="tabular-nums">{m.days_active}</span>,
    },
    {
      key: "chats",
      header: "Chats",
      width: "80px",
      align: "right",
      sortValue: (m) => m.chats,
      exportValue: (m) => m.chats,
      render: (m) => (
        <span className="tabular-nums">{m.chats.toLocaleString()}</span>
      ),
    },
    {
      key: "messages",
      header: "Messages",
      width: "90px",
      align: "right",
      sortValue: (m) => m.messages,
      exportValue: (m) => m.messages,
      render: (m) => (
        <span className="tabular-nums">{m.messages.toLocaleString()}</span>
      ),
    },
    {
      key: "code_sessions",
      header: "Code sessions",
      width: "110px",
      align: "right",
      sortValue: (m) => m.code_sessions,
      exportValue: (m) => m.code_sessions,
      render: (m) => (
        <span className="tabular-nums">{m.code_sessions.toLocaleString()}</span>
      ),
    },
    {
      key: "file_edits",
      header: "File edits",
      width: "90px",
      align: "right",
      sortValue: (m) => m.file_edits,
      exportValue: (m) => m.file_edits,
      render: (m) => (
        <span className="tabular-nums">{m.file_edits.toLocaleString()}</span>
      ),
    },
    {
      key: "cowork_sessions",
      header: "Cowork",
      width: "90px",
      align: "right",
      sortValue: (m) => m.cowork_sessions,
      exportValue: (m) => m.cowork_sessions,
      render: (m) => (
        <span className="tabular-nums">
          {m.cowork_sessions.toLocaleString()}
        </span>
      ),
    },
    {
      key: "artifacts_created",
      header: "Artifacts",
      width: "80px",
      align: "right",
      sortValue: (m) => m.artifacts_created,
      exportValue: (m) => m.artifacts_created,
      render: (m) => (
        <span className="tabular-nums">
          {m.artifacts_created.toLocaleString()}
        </span>
      ),
    },
    {
      key: "total_cost_usd",
      header: "Total cost",
      width: "110px",
      align: "right",
      sortValue: (m) => m.total_cost_usd,
      exportValue: (m) => m.total_cost_usd,
      render: (m) => {
        const shared = multiTeam.has(m.email);
        return (
          <span
            className="flex flex-col items-end"
            title={
              shared
                ? "API cost is per person, not per team — this user appears on several team plans, and each row shows their full cost."
                : undefined
            }
          >
            <span className="tabular-nums font-medium text-primary">
              {fmtUsd(m.total_cost_usd)}
              {shared && <span className="ml-1 text-faint">*</span>}
            </span>
            <span className="tabular-nums text-[10.5px] text-faint">
              {/* fmtUsd(null) is already an em dash, so absent telemetry
                  reads "— api" while a real zero reads "$0.00 api" —
                  absent is never displayed as having spent nothing. */}
              {`${fmtUsd(m.api_cost_usd)} api`}
            </span>
          </span>
        );
      },
    },
  ];
}

/** States the dates "Total cost" actually covers. The API-cost half is summed
 *  over each upload's own snapshot period, which ends when the CSV was
 *  uploaded — NOT the trailing N days from today. When teams were uploaded at
 *  different times their windows differ, so the widest span is shown. */
function costWindowCaption(teams: ExtraUsageTeam[]): string | null {
  const windows = teams.map((t) => t.cost_window).filter(Boolean);
  if (windows.length === 0) return null;
  const since = windows.map((w) => w.since).sort()[0];
  const until = windows
    .map((w) => w.until)
    .sort()
    .at(-1)!;
  return `Total cost covers ${since} → ${until} (the uploaded report's window)`;
}

export function ExtraUsage() {
  const [period, setPeriodState] = useState<ExtraUsagePeriod>(30);
  const [team, setTeam] = useState<string | null>(null);
  const [withSpendOnly, setWithSpendOnly] = useState(false);
  const report = useExtraUsage(period);
  const months = useExtraUsageMonths();
  const queryClient = useQueryClient();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const uploadOpener = useRef<HTMLButtonElement>(null);
  usePageTitle("Extra Usage");

  const members = useMemo(
    () => report.data?.members ?? [],
    [report.data?.members],
  );
  const multiTeam = useMemo(() => multiTeamEmails(members), [members]);
  const filteredMembers = useMemo(
    () =>
      members.filter(
        (m) =>
          (team === null || m.org_name === team) &&
          (!withSpendOnly || m.spend_usd > 0),
      ),
    [members, team, withSpendOnly],
  );

  if (report.isLoading && !report.data)
    return (
      <>
        <StatTileRowSkeleton count={4} />
        <TableSkeleton rows={8} />
      </>
    );
  if (!report.data) return <ErrorState label="Couldn't load extra usage" />;
  const { summary, teams } = report.data;
  const monthReport = isMonthReport(report.data) ? report.data : null;
  const monthList = months.data?.months ?? [];
  const periodLabel = monthReport
    ? `${fmtMonthYear(monthReport.month)}${monthReport.is_partial ? " so far" : ""}`
    : `last ${period} days`;
  const unfinished =
    monthReport !== null && !monthReport.is_partial
      ? unfinishedNote(monthReport.teams)
      : null;

  function setPeriod(next: ExtraUsagePeriod) {
    setPeriodState(next);
    setTeam(null);
  }

  function committed(result: ExtraUsageUploadResultResponse) {
    setUploadOpen(false);
    setToast(
      `${result.rows} rows imported for ${result.org_name} (${result.window_days}d)`,
    );
    void queryClient.invalidateQueries({ queryKey: ["extra-usage"] });
  }

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      {toast && (
        <div
          role="status"
          className="rounded border border-success/30 bg-success-bg px-3 py-2 text-sm text-success"
        >
          {toast}
        </div>
      )}
      <section className="flex flex-wrap items-center justify-between gap-3">
        <div
          className="flex gap-1 rounded-lg border border-hairline bg-card p-1"
          role="group"
          aria-label="Report window"
        >
          {WINDOWS.map((w) => (
            <button
              key={w}
              type="button"
              aria-pressed={period === w}
              onClick={() => setPeriod(w)}
              className={[
                "rounded-md px-3 py-1 text-[12px] font-medium",
                period === w
                  ? "bg-accent-bg text-accent"
                  : "text-muted hover:text-primary",
              ].join(" ")}
            >
              {w}d
            </button>
          ))}
          {monthList.length > 0 && (
            <select
              aria-label="Calendar month"
              value={typeof period === "string" ? period : ""}
              onChange={(e) => e.target.value && setPeriod(e.target.value)}
              className={[
                "rounded-md border-0 bg-transparent px-2 py-1 text-[12px] font-medium",
                typeof period === "string"
                  ? "bg-accent-bg text-accent"
                  : "text-muted hover:text-primary",
              ].join(" ")}
            >
              <option value="" disabled>
                Month…
              </option>
              {[...monthList].reverse().map((m) => (
                <option key={m.month} value={m.month}>
                  {fmtMonthYear(m.month)}
                  {monthSuffix(m)}
                </option>
              ))}
            </select>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {teams.length > 0 && (
            <p className="text-[11.5px] text-faint">
              {teams
                .map(
                  (t) =>
                    `${t.org_name} — uploaded ${fmtRelative(t.uploaded_at)}`,
                )
                .join(" · ")}
            </p>
          )}
          {import.meta.env.MODE !== "tour" && <button
            ref={uploadOpener}
            type="button"
            onClick={() => setUploadOpen(true)}
            className="inline-flex items-center gap-2 rounded bg-accent px-3 py-2 text-sm font-medium text-[color:var(--accent-foreground)]"
          >
            <Upload size={15} aria-hidden="true" />
            Upload report CSV
          </button>}
        </div>
      </section>

      {import.meta.env.MODE !== "tour" && (
        <p className="text-[11.5px] text-faint">
          A calendar month is listed only when a report covers exactly that
          month. Reports from this page or the sync extension cover 30, 60 or 90
          days, so they can add only April, June, September and November: a
          30-day report uploaded on the month&apos;s last day (UTC). Other
          months are missing, even if you sync every day.
        </p>
      )}

      {monthList.length > 0 && (
        <MonthlyTrend
          months={monthList}
          selected={monthReport?.month ?? null}
          onSelect={setPeriod}
        />
      )}

      {teams.length === 0 ? (
        <EmptyState
          label={
            monthReport
              ? `No export covers ${fmtMonthYear(monthReport.month)} yet`
              : "No extra-usage reports uploaded for this window yet"
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile
              label="Total extra spend"
              value={fmtUsd(summary.total_spend_usd)}
              sub={`${periodLabel} · all teams`}
            />
            <StatTile
              label="Users with extra spend"
              value={summary.spenders.toLocaleString()}
              sub={`of ${summary.members} report rows`}
            />
            <StatTile
              label="Premium vs Standard"
              value={`${fmtUsd(summary.premium_spend_usd)} / ${fmtUsd(summary.standard_spend_usd)}`}
              sub="spend by seat tier"
            />
            <StatTile
              label="Top spender"
              value={
                summary.top_spender
                  ? fmtUsd(summary.top_spender.spend_usd)
                  : "—"
              }
              sub={
                summary.top_spender
                  ? `${summary.top_spender.name || summary.top_spender.email} · ${summary.top_spender.email}`
                  : "no extra spend"
              }
            />
          </div>
          <section
            aria-label="Spend by team"
            className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
          >
            {teams.map((t) => {
              const note = monthReport
                ? budgetNote(t as ExtraUsageMonthTeam)
                : null;
              return (
                <StatTile
                  key={t.org_name}
                  label={t.org_name}
                  value={fmtUsd(t.spend_usd)}
                  sub={
                    note
                      ? `${t.spenders} with spend · ${note}`
                      : `${t.spenders} with spend`
                  }
                />
              );
            })}
          </section>
          {unfinished && (
            <p role="note" className="text-[11.5px] text-faint">
              Provisional — these figures come from an export taken at or before
              the month&apos;s end. claude.ai&apos;s export runs about 1–2 days
              behind, so the last days of the month are probably missing and the
              real total is likely higher. {unfinished}
            </p>
          )}
          <section
            aria-label="Extra usage members"
            className="overflow-hidden rounded-card border border-hairline bg-card"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-4 py-3">
              <div>
                <h2 className="text-[13px] font-semibold text-primary">
                  Members
                </h2>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <div
                    className="flex flex-wrap gap-2"
                    role="group"
                    aria-label="Team filter"
                  >
                    {[null, ...teams.map((t) => t.org_name)].map((name) => (
                      <button
                        key={name ?? "all"}
                        type="button"
                        aria-pressed={team === name}
                        onClick={() => setTeam(name)}
                        className={[
                          "rounded-full border px-2.5 py-1 text-[11px] font-medium",
                          team === name
                            ? "border-accent bg-accent-bg text-accent"
                            : "border-hairline text-muted hover:bg-card-alt",
                        ].join(" ")}
                      >
                        {name ?? "All teams"}
                      </button>
                    ))}
                  </div>
                  <div role="group" aria-label="Spend filter">
                    <button
                      type="button"
                      aria-pressed={withSpendOnly}
                      onClick={() => setWithSpendOnly((v) => !v)}
                      className={[
                        "rounded-full border px-2.5 py-1 text-[11px] font-medium",
                        withSpendOnly
                          ? "border-accent bg-accent-bg text-accent"
                          : "border-hairline text-muted hover:bg-card-alt",
                      ].join(" ")}
                    >
                      With spend only
                    </button>
                  </div>
                </div>
              </div>
            </div>
            <DataTable
              caption={costWindowCaption(teams)}
              ariaLabel="Extra usage members"
              className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-2.5 [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
              columns={extraUsageColumns(multiTeam)}
              rows={filteredMembers}
              defaultSort={{ key: "spend_usd", direction: "desc" }}
              searchKeys={["email", "name", "org_name"]}
              searchLabel="Search members"
              exportName={
                monthReport
                  ? `extra-usage-${monthReport.month}`
                  : `extra-usage-${period}d`
              }
              pageSize={25}
              rowKey={(m) => `${m.org_name}:${m.email}`}
              emptyLabel="No members match this filter"
            />
          </section>
        </>
      )}
      {import.meta.env.MODE !== "tour" && uploadOpen && (
        <UploadModal
          opener={uploadOpener.current}
          onClose={() => setUploadOpen(false)}
          onCommitted={committed}
        />
      )}
    </div>
  );
}
