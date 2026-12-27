import type { MultiSeatTimeline } from "../../api/types";

export function SeatTimeline({ timeline }: { timeline: MultiSeatTimeline }) {
  const through = timeline.as_of;
  const dates = Array.from({ length: 30 }, (_, index) => {
    const date = new Date(`${through}T00:00:00Z`);
    date.setUTCDate(date.getUTCDate() - 29 + index);
    return date.toISOString().slice(0, 10);
  });
  return (
    <div
      className="space-y-2 px-4 py-3"
      aria-label={`${timeline.email} usage timeline`}
    >
      {timeline.orgs.map((org) => {
        const costs = new Map(org.daily.map((day) => [day.date, day.cost_usd]));
        const maxCost = Math.max(0, ...costs.values());
        const switches = timeline.switches.filter(
          (item) => item.to_org === org.org_id,
        );
        return (
          <div key={org.org_id} className="flex items-center gap-3">
            <span className="w-32 truncate text-xs text-muted">
              {org.team_name ?? org.org_id}
            </span>
            <div
              className="flex flex-1 gap-0.5"
              aria-label={`${org.team_name ?? org.org_id} daily costs`}
            >
              {dates.map((date) => {
                const cost = costs.get(date) ?? 0;
                const switchItem = switches.find(
                  (item) => item.ts.slice(0, 10) === date,
                );
                const teamName = (orgId: string) =>
                  timeline.orgs.find((item) => item.org_id === orgId)
                    ?.team_name ?? orgId;
                return (
                  <div
                    key={date}
                    title={`${date}: $${cost.toFixed(2)}`}
                    className="relative flex h-5 flex-1 items-center justify-center rounded-sm text-[10px]"
                    aria-label={`${date}: $${cost.toFixed(2)}${switchItem ? (switchItem.limit_driven ? ", limit-driven switch" : ", switch") : ""}`}
                  >
                    <span
                      aria-hidden="true"
                      className="absolute inset-0 rounded-sm bg-accent"
                      style={{ opacity: maxCost ? cost / maxCost : 0 }}
                    />
                    {switchItem && (
                      <span className="relative z-10 text-primary">
                        <span
                          title={`${teamName(switchItem.from_org)} → ${teamName(switchItem.to_org)}${switchItem.limit_kind ? ` · ${switchItem.limit_kind}` : ""}`}
                        >
                          {switchItem.limit_driven ? "▲" : "○"}
                        </span>
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
      <div className="flex items-center gap-3" aria-label="Timeline dates">
        <span className="w-32" />
        <div className="flex flex-1 justify-between text-[10px] text-muted">
          {dates
            .filter((_, index) => index % 7 === 0)
            .map((date) => (
              <span key={date}>
                {new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", {
                  month: "short",
                  day: "numeric",
                  timeZone: "UTC",
                })}
              </span>
            ))}
        </div>
      </div>
    </div>
  );
}
