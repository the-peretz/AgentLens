import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import { useGroups, useSeatAdoption } from "../api/hooks";
import type {
  SeatMember,
  SeatRosterSource,
  SeatsUploadResultResponse,
} from "../api/types";
import { Donut } from "../components/charts/Donut";
import { GroupFilter } from "../components/GroupFilter";
import { UploadModal } from "../components/seats/UploadModal";
import { MultiSeatPanel } from "../components/seats/MultiSeatPanel";
import { Avatar } from "../components/ui/Avatar";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { StatTileRowSkeleton, TableSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import {
  fmtMonthShort,
  fmtMonthYear,
  fmtRelative,
  fmtUsd,
  parseUtc,
} from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

type SeatFilter = "all" | "inactive" | "inactive-premium";

function rangeDays(from: string, to: string): number {
  const start = Date.parse(`${from}T00:00:00Z`);
  const end = Date.parse(`${to}T00:00:00Z`);
  return Number.isNaN(start) || Number.isNaN(end)
    ? 30
    : Math.min(730, Math.max(1, Math.round((end - start) / 86_400_000)));
}

const MONTH_RE = /^\d{4}-\d{2}$/;

/** Current calendar month as `YYYY-MM`, computed at call time, in UTC --
 *  the backend decides "current" vs "future" by its own (UTC) date, so a
 *  local-time month would offer a month the backend 422s as future to a
 *  viewer east of UTC just after local midnight on the 1st. */
function currentMonth(): string {
  const now = new Date();
  return `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
}

/**
 * Validates a `?month=` URL param: must match `YYYY-MM`, name a real month
 * (01-12), and not be in the future -- the backend 422s on a future month,
 * so a stale/hand-edited URL falls back to the default ("Last 30 days")
 * client-side rather than surfacing that as a page-level error.
 */
function isValidMonth(value: string | null): value is string {
  if (!value || !MONTH_RE.test(value)) return false;
  const month = Number(value.slice(5, 7));
  if (month < 1 || month > 12) return false;
  return value <= currentMonth();
}

/** Naive-UTC ISO timestamp -> "Sep 27", for a roster source's upload date. */
function fmtUploadedDay(iso: string): string {
  return parseUtc(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

/** The default option ("Last 30 days") plus the current month and the
 *  previous 11 calendar months, newest first. */
function monthOptions(): { value: string; label: string }[] {
  const now = new Date();
  const options: { value: string; label: string }[] = [];
  for (let i = 0; i < 12; i++) {
    const d = new Date(
      Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i, 1),
    );
    const value = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
    options.push({ value, label: fmtMonthYear(value) });
  }
  return options;
}

interface MonthFilterProps {
  month: string;
  onChange(month: string): void;
}

/**
 * Month selector for the Seat Adoption page, mirroring `GroupFilter`'s role
 * and styling as a URL-search-param-backed control. "Last 30 days"
 * (`value=""`) REMOVES the `month` param rather than setting it empty,
 * matching `GroupFilter`'s "All groups" convention.
 */
function MonthFilter({ month, onChange }: MonthFilterProps) {
  if (import.meta.env.MODE === "tour") return null;
  return (
    <select
      aria-label="Month"
      value={month}
      onChange={(e) => onChange(e.target.value)}
      className="rounded border border-hairline bg-card px-2 py-1.5 text-[12.5px] text-primary"
    >
      <option value="">Last 30 days</option>
      {monthOptions().map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

function isPremium(member: SeatMember): boolean {
  return member.seat_tier.trim().toLowerCase() === "premium";
}
function memberName(member: SeatMember): string {
  return member.name.trim() || member.email;
}
function titleCase(value: string): string {
  return value.replace(/\b\w/g, (character) => character.toUpperCase());
}

function seatColumns(): Column<SeatMember>[] {
  return [
    {
      key: "email",
      header: "Member",
      width: "minmax(230px, 1.5fr)",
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
          {m.team_count > 1 && (
            <span title={m.teams.join(", ")}>
              <Badge tone="neutral">{m.team_count} teams</Badge>
            </span>
          )}
        </span>
      ),
    },
    {
      key: "org_name",
      header: "Organization",
      width: "minmax(130px, 1fr)",
      exportValue: (m) => m.org_name,
      render: (m) => <span className="text-muted">{m.org_name || "—"}</span>,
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
      key: "status",
      header: "Status",
      width: "90px",
      exportValue: (m) => m.status,
      render: (m) => (
        <Badge
          tone={
            m.status.trim().toLowerCase() === "active" ? "success" : "neutral"
          }
        >
          {m.status ? titleCase(m.status) : "—"}
        </Badge>
      ),
    },
    {
      key: "source",
      header: "Source",
      width: "90px",
      sortValue: (row) => row.source,
      render: (row) =>
        row.source === "none" ? (
          <span aria-label="No activity">—</span>
        ) : (
          <Badge tone={row.source === "desktop" ? "accent" : "neutral"}>
            {row.source === "both"
              ? "Both"
              : row.source === "desktop"
                ? "Desktop"
                : "CLI"}
          </Badge>
        ),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (m) => m.sessions,
      exportValue: (m) => m.sessions,
      render: (m) => (
        <span className="tabular-nums">{m.sessions.toLocaleString()}</span>
      ),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (m) => m.cost_usd,
      exportValue: (m) => m.cost_usd,
      render: (m) => (
        <span className="tabular-nums text-muted">{fmtUsd(m.cost_usd)}</span>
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
          <Badge tone="danger">Never</Badge>
        ),
    },
  ];
}

export function Seats() {
  const { isAdmin } = useViewer();
  const range = useDateRange();
  const days = rangeDays(range.from, range.to);
  const { group } = useGroupFilter();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawMonth = import.meta.env.MODE === "tour" ? null : searchParams.get("month");
  const month = isValidMonth(rawMonth) ? rawMonth : "";
  function setMonth(next: string) {
    setSearchParams((prev) => {
      const nextParams = new URLSearchParams(prev);
      if (!next) {
        nextParams.delete("month");
      } else {
        nextParams.set("month", next);
      }
      return nextParams;
    });
  }
  const adoption = useSeatAdoption(
    days,
    group ?? undefined,
    month || undefined,
  );
  const groups = useGroups();
  const foundGroup = group
    ? groups.data?.groups.find((g) => g.name === group)
    : undefined;
  const matchedCount =
    group && foundGroup && adoption.data
      ? {
          members: foundGroup.member_count,
          withTelemetry: adoption.data.summary.active_seats,
        }
      : null;
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<SeatFilter>("all");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const uploadOpener = useRef<HTMLButtonElement>(null);
  usePageTitle("Seat Adoption");

  const members = useMemo(
    () => adoption.data?.members ?? [],
    [adoption.data?.members],
  );
  const activeMembers = useMemo(
    () => members.filter((m) => m.status.trim().toLowerCase() === "active"),
    [members],
  );
  const organizations = useMemo(
    () => new Set(activeMembers.flatMap((m) => m.teams)).size,
    [activeMembers],
  );
  const idlePremium = useMemo(
    () =>
      activeMembers.filter((m) => isPremium(m) && m.source === "none").length,
    [activeMembers],
  );
  const filteredMembers = useMemo(
    () =>
      filter === "inactive"
        ? activeMembers.filter((m) => m.source === "none")
        : filter === "inactive-premium"
          ? activeMembers.filter((m) => m.source === "none" && isPremium(m))
          : members,
    [filter, members, activeMembers],
  );

  if (adoption.isLoading && !adoption.data)
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <div className="flex justify-end gap-2">
          <MonthFilter month={month} onChange={setMonth} />
          <GroupFilter matchedCount={matchedCount} />
        </div>
        <StatTileRowSkeleton count={isAdmin ? 4 : 3} />
        <TableSkeleton rows={8} />
      </div>
    );
  if (adoption.isError && !adoption.data)
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        {/* Rendered even on error -- a typo'd group name must be
            recoverable by picking a different option, not just by
            hand-editing the URL. */}
        <div className="flex justify-end gap-2">
          <MonthFilter month={month} onChange={setMonth} />
          <GroupFilter matchedCount={matchedCount} />
        </div>
        <ErrorState
          label={
            adoption.error instanceof ApiError && adoption.error.status === 404
              ? `Unknown group: ${group}`
              : "Couldn't load seat adoption"
          }
        />
      </div>
    );
  if (!adoption.data) return <ErrorState label="Couldn't load seat adoption" />;
  const { summary, roster_sources: rosterSources } = adoption.data;
  const filters: { key: SeatFilter; label: string }[] = [
    { key: "all", label: "All" },
    { key: "inactive", label: "Inactive" },
    { key: "inactive-premium", label: "Inactive Premium" },
  ];
  function committed(result: SeatsUploadResultResponse) {
    setUploadOpen(false);
    setToast(`${result.new} new, ${result.updated} updated`);
    void queryClient.invalidateQueries({ queryKey: ["seat-adoption"] });
  }

  if (month && rosterSources !== null && rosterSources.length === 0) {
    return (
      <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
        <div className="flex justify-end gap-2">
          <MonthFilter month={month} onChange={setMonth} />
          <GroupFilter matchedCount={matchedCount} />
        </div>
        <EmptyState label={`No roster uploaded as of ${fmtMonthYear(month)}`} />
      </div>
    );
  }

  const monthIsCurrent = month === currentMonth();
  const rosterNote: SeatRosterSource[] | null =
    rosterSources && rosterSources.length > 0 ? rosterSources : null;

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      <div className="flex justify-end gap-2">
        <MonthFilter month={month} onChange={setMonth} />
        <GroupFilter matchedCount={matchedCount} />
      </div>
      {toast && (
        <div
          role="status"
          className="rounded border border-success/30 bg-success-bg px-3 py-2 text-sm text-success"
        >
          {toast}
        </div>
      )}
      <section className="flex flex-col gap-3">
        <Card title="Adoption">
          <div className="flex items-center justify-center gap-3">
            <Donut pct={summary.adoption_rate} color="var(--green)" size={92} />
            <p className="text-[11.5px] text-muted">
              {summary.active_seats} of {summary.total_seats} seats used · in{" "}
              {month
                ? monthIsCurrent
                  ? `${fmtMonthYear(month)} so far`
                  : fmtMonthYear(month)
                : `the last ${days} days`}
            </p>
          </div>
        </Card>
        {rosterNote && (
          <p className="text-[11px] text-faint">
            Roster from{" "}
            {rosterNote
              .map(
                (s) =>
                  `${s.org_name} (uploaded ${fmtUploadedDay(s.uploaded_at)})`,
              )
              .join(", ")}
            {group && " · group membership is current"}
          </p>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile
            label="Total active seats"
            value={summary.total_seats.toLocaleString()}
            sub={`across ${organizations} ${organizations === 1 ? "org" : "orgs"}`}
          />
          <StatTile
            label={
              month ? `Active in ${fmtMonthShort(month)}` : "Active in window"
            }
            value={
              <span className="text-success">
                {summary.active_seats.toLocaleString()}
              </span>
            }
            sub="used Claude Code ≥ 1 session"
          />
          <StatTile
            label="Inactive"
            value={
              <span className="text-warning">
                {summary.inactive_seats.toLocaleString()}
              </span>
            }
            sub={
              <>
                <span>{idlePremium} idle Premium seats</span>
                {isAdmin && (
                  <span>
                    {" "}
                    · {fmtUsd(summary.idle_seat_cost_usd)} wasted /mo
                  </span>
                )}
              </>
            }
          />
          {isAdmin && (
            <StatTile
              label="Seat cost /mo"
              value={fmtUsd(summary.seat_cost_usd)}
              sub={
                summary.unassigned_seats > 0
                  ? `${summary.premium_seats} premium · ${summary.standard_seats} standard · ${summary.unassigned_seats} unassigned`
                  : `${summary.premium_seats} premium · ${summary.standard_seats} standard`
              }
            />
          )}
          {/*
            Two different questions, so two tiles rather than one number that
            silently answers the wrong one. "Seat cost" is per PERSON at their
            highest tier -- it matches `total_seats` and is what a licence
            estimate should be. "Billed cost" is per (person, team) seat, which
            is what the vendor actually invoices: someone Premium on two plans
            is one seat above and two below. The overlap line only appears when
            it is non-zero, so a fleet with no multi-team members sees two
            identical figures and no unexplained delta.
          */}
          {isAdmin && (
            <StatTile
              label="Billed cost /mo"
              value={fmtUsd(summary.billed_cost_usd)}
              sub={
                summary.multi_team_cost_usd > 0
                  ? `incl. ${fmtUsd(summary.multi_team_cost_usd)} multi-team overlap`
                  : "matches seat cost · no multi-team overlap"
              }
            />
          )}
        </div>
      </section>
      {isAdmin && <MultiSeatPanel enabled={isAdmin} />}
      <section
        aria-label="Seat members"
        className="overflow-hidden rounded-card border border-hairline bg-card"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <div>
            <h2 className="text-[13px] font-semibold text-primary">Members</h2>
            <div
              className="mt-2 flex flex-wrap gap-2"
              role="group"
              aria-label="Member filter"
            >
              {filters.map(({ key, label }) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={filter === key}
                  onClick={() => setFilter(key)}
                  className={[
                    "rounded-full border px-2.5 py-1 text-[11px] font-medium",
                    filter === key
                      ? "border-accent bg-accent-bg text-accent"
                      : "border-hairline text-muted hover:bg-card-alt",
                  ].join(" ")}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          {import.meta.env.MODE !== "tour" && <button
            ref={uploadOpener}
            type="button"
            onClick={() => setUploadOpen(true)}
            className="inline-flex items-center gap-2 rounded bg-accent px-3 py-2 text-sm font-medium text-[color:var(--accent-foreground)]"
          >
            <Upload size={15} aria-hidden="true" />
            Upload members CSV
          </button>}
        </div>
        {members.length === 0 ? (
          <EmptyState label="No seat members found" />
        ) : (
          <DataTable
            ariaLabel="Seat members"
            className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-2.5 [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
            columns={seatColumns()}
            rows={filteredMembers}
            defaultSort={{ key: "sessions", direction: "desc" }}
            searchKeys={["email", "org_name"]}
            searchLabel="Search members"
            exportName="seat-adoption"
            pageSize={25}
            rowKey={(m) => m.email}
            emptyLabel="No members match this filter"
          />
        )}
      </section>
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
