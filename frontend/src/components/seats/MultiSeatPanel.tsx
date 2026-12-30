import { useState } from "react";
import { useMultiSeat, useMultiSeatTimeline } from "../../api/hooks";
import type { MultiSeatPerson, MultiSeatSeat } from "../../api/types";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { StatTile } from "../ui/StatTile";
import { fmtUsd } from "../../lib/format";
import { ApiError } from "../../api/client";
import { SeatTimeline } from "./SeatTimeline";

type SeatRow = MultiSeatSeat & {
  email: string;
  personIndex: number;
  personLast: boolean;
};

/** null/"" /unknown map to null: "—" means not on that team's roster, which
 *  is deliberately distinct from a real "unassigned" seat. */
function seatTierLabel(tier: string | null): string | null {
  switch (tier?.trim().toLowerCase()) {
    case "premium":
      return "Premium";
    case "standard":
      return "Standard";
    case "unassigned":
      return "No seat";
    default:
      return null;
  }
}

function badgeState(row: SeatRow, person: MultiSeatPerson) {
  if (person.status === "mapping_pending")
    return { label: "Pending", tone: "neutral" as const };
  if (row.role === "main") return { label: "Main", tone: "neutral" as const };
  if (row.verdict?.startsWith("remove_"))
    return { label: "Remove", tone: "danger" as const };
  if (row.verdict === "keep")
    return { label: "Keep", tone: "success" as const };
  if (row.team_name === null)
    return { label: "Unmapped", tone: "neutral" as const };
  if (person.status === "inactive_all_seats")
    return { label: "Inactive", tone: "neutral" as const };
  return { label: "—", tone: "neutral" as const };
}

function renderVerdict(
  row: SeatRow,
  person: MultiSeatPerson,
  coveredDays: number,
) {
  const state = badgeState(row, person);
  const title =
    person.status === "mapping_pending"
      ? "Team mapping pending"
      : person.status === "inactive_all_seats"
        ? `No usage on any seat in the last ${coveredDays} days`
        : row.reason || undefined;
  return (
    <span title={title} className="inline-flex items-center gap-1.5">
      <Badge tone={state.tone}>{state.label}</Badge>
      {row.is_new && (
        <span className="h-1.5 w-1.5 rounded-full bg-accent" title="New" />
      )}
    </span>
  );
}

export function MultiSeatPanel({ enabled }: { enabled: boolean }) {
  const query = useMultiSeat(enabled);
  const [showAll, setShowAll] = useState(false);
  const [selectedEmail, setSelectedEmail] = useState<string | null>(null);
  const timeline = useMultiSeatTimeline(selectedEmail);
  if (query.isLoading)
    return (
      <Card title="Multi-seat">
        <div
          aria-hidden="true"
          className="grid grid-cols-1 gap-3 sm:grid-cols-3"
        >
          {[0, 1, 2].map((item) => (
            <div
              key={item}
              className="h-20 animate-pulse rounded-card border border-hairline bg-card-alt"
            />
          ))}
        </div>
      </Card>
    );
  if (query.isError)
    return (
      <ErrorState
        label="Couldn't load multi-seat data"
        sub={
          query.error instanceof Error
            ? query.error.message
            : String(query.error)
        }
      />
    );
  const data = query.data;
  if (data?.mapping_pending)
    return (
      <Card title="Multi-seat">
        <p className="text-sm text-muted">
          Team mapping pending — run the Claude Admin Sync extension.
        </p>
      </Card>
    );
  if (!data || data.people.length === 0)
    return (
      <Card title="Multi-seat">
        <EmptyState
          label={
            data?.data_through
              ? "No multi-seat users found."
              : "No multi-seat data yet — the org_usage rollup has not run."
          }
        />
      </Card>
    );

  const rows: SeatRow[] = data.people.flatMap(
    (person: MultiSeatPerson, personIndex) =>
      person.seats
        .filter((seat) => showAll || seat.verdict?.startsWith("remove_"))
        .map((seat, index, selectedSeats) => ({
          ...seat,
          email: index === 0 ? person.email : "",
          personIndex,
          personLast: index === selectedSeats.length - 1,
        })),
  );
  const columns: Column<SeatRow>[] = [
    { key: "email", header: "Person", width: "minmax(190px, 1.4fr)" },
    {
      key: "team_name",
      header: "Team",
      width: "minmax(110px, 1fr)",
      render: (row) => row.team_name ?? "—",
    },
    {
      key: "seat_tier",
      header: "Seat",
      width: "90px",
      render: (row) => {
        const label = seatTierLabel(row.seat_tier);
        if (label === null) return "—";
        return (
          <Badge
            tone={label === "Premium" ? "accent" : "neutral"}
            className={label === "No seat" ? "opacity-60" : undefined}
          >
            {label}
          </Badge>
        );
      },
    },
    { key: "role", header: "Role", width: "75px" },
    {
      key: "cost_30d",
      header: "30d cost",
      width: "90px",
      align: "right",
      render: (row) => fmtUsd(row.cost_30d),
    },
    {
      key: "share_pct",
      header: "Share",
      width: "75px",
      align: "right",
      render: (row) =>
        row.share_pct === null ? "—" : `${row.share_pct.toFixed(1)}%`,
    },
    {
      key: "last_used",
      header: "Last used",
      width: "95px",
      render: (row) =>
        row.last_used
          ? `${Math.max(0, Math.floor((Date.now() - Date.parse(`${row.last_used}T00:00:00Z`)) / 86400000))}d ago`
          : "Never",
    },
    {
      key: "limit_hits_30d",
      header: "Limit hits",
      width: "75px",
      align: "right",
    },
    {
      key: "switches_in_30d",
      header: "Switches in",
      width: "95px",
      align: "right",
      render: (row) => `${row.limit_switches_in_30d}/${row.switches_in_30d}`,
    },
    {
      key: "verdict",
      header: "Verdict",
      width: "145px",
      render: (row) =>
        renderVerdict(
          row,
          data.people[row.personIndex],
          Math.min(data.idle_days, data.history_days),
        ),
    },
  ];
  return (
    <Card title="Multi-seat">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatTile label="People" value={data.summary.people} />
        <StatTile label="Removable seats" value={data.summary.removable} />
        <StatTile
          label="Recoverable $/mo"
          value={fmtUsd(data.summary.recoverable_usd_month)}
        />
      </div>
      <div className="flex gap-2" role="group" aria-label="Multi-seat filter">
        {[
          { all: false, label: "Removable only" },
          { all: true, label: "All multi-seat" },
        ].map((option) => (
          <button
            key={option.label}
            type="button"
            aria-pressed={showAll === option.all}
            onClick={() => setShowAll(option.all)}
            className={`rounded-full border px-2.5 py-1 text-[11px] ${showAll === option.all ? "border-accent bg-accent-bg text-accent" : "border-hairline text-muted"}`}
          >
            {option.label}
          </button>
        ))}
      </div>
      {data.history_days < data.idle_days && (
        <p className="text-xs text-muted">
          Only {data.history_days} days of usage history. Seats are marked for
          removal once it covers {data.idle_days} days.
        </p>
      )}
      {data.unmapped_teams.length > 0 && (
        <p className="text-xs text-muted">
          {data.unmapped_teams.length} teams not mapped to an org ID yet. Run
          the extension sync.
        </p>
      )}
      <DataTable
        ariaLabel="Multi-seat usage"
        columns={columns}
        rows={rows}
        pageSize={Number.MAX_SAFE_INTEGER}
        emptyLabel="No removable seats"
        rowKey={(row) => `${row.personIndex}-${row.org_id}`}
        renderAfterRow={(row) => {
          if (
            !row.personLast ||
            selectedEmail !== data.people[row.personIndex].email
          ) {
            return null;
          }
          return (
            <div role="row">
              <div role="cell">
                {timeline.data ? (
                  <SeatTimeline timeline={timeline.data} />
                ) : timeline.isLoading ? (
                  <div role="status" className="text-xs text-muted">
                    Loading timeline…
                  </div>
                ) : timeline.isError ? (
                  timeline.error instanceof ApiError &&
                  timeline.error.status === 404 ? (
                    <p role="status" className="text-xs text-muted">
                      No activity in the last 30 days
                    </p>
                  ) : (
                    <ErrorState
                      label="Couldn't load usage timeline"
                      sub={
                        timeline.error instanceof Error
                          ? timeline.error.message
                          : String(timeline.error)
                      }
                    />
                  )
                ) : null}
              </div>
            </div>
          );
        }}
        onRowClick={(row) =>
          setSelectedEmail((current) =>
            current === data.people[row.personIndex].email
              ? null
              : data.people[row.personIndex].email,
          )
        }
      />
    </Card>
  );
}
