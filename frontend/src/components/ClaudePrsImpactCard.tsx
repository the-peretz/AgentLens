import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation } from "react-router";
import type { PullRequestsResponse } from "../api/types";
import { fmtUsd } from "../lib/format";
import { prEmptyLabel, prLabel } from "../lib/pullRequests";
import { useViewer } from "../lib/viewer";
import { TicketKeyLinks } from "./TicketKeyLink";
import { Card } from "./ui/Card";
import { EmptyState } from "./ui/EmptyState";
import { StatTile } from "./ui/StatTile";

const TOP_SHOWN = 5;

/** Impact-page summary: PR / session / cost tiles, plus (admin only) the five costliest PRs. */
export function ClaudePrsImpactCard({ data }: { data: PullRequestsResponse }) {
  const { search } = useLocation();
  const { has } = useTelemetry();
  const { isAdmin } = useViewer();
  const showCost = isAdmin && has("session-model-billing");
  const { summary, tracking_since } = data;
  const top = showCost ? (data.top_by_cost ?? []).slice(0, TOP_SHOWN) : [];

  return (
    <section aria-label="PRs Claude opened">
      <Card title="PRs Claude opened">
        {tracking_since === null || summary.prs === 0 ? (
          <EmptyState label={prEmptyLabel(tracking_since)} />
        ) : (
          <>
            <div
              className={[
                "grid grid-cols-2 gap-3",
                showCost ? "xl:grid-cols-4" : "xl:grid-cols-2",
              ].join(" ")}
            >
              <StatTile label="PRs" value={summary.prs.toLocaleString()} />
              <StatTile
                label="Sessions"
                value={summary.sessions.toLocaleString()}
              />
              {showCost && (
                <>
                  <StatTile
                    label="Total cost"
                    value={fmtUsd(summary.cost_usd)}
                  />
                  <StatTile
                    label="Median cost"
                    value={fmtUsd(summary.median_cost_usd)}
                    sub="per PR"
                  />
                </>
              )}
            </div>
            {top.length > 0 && (
              <div className="flex flex-col gap-1.5">
                <h3 className="text-[11.5px] font-medium text-muted">
                  Most expensive PRs
                </h3>
                <ol className="flex flex-col">
                  {top.map((r) => (
                    <li
                      key={r.pr_url}
                      className="flex items-center gap-3 border-b border-hairline py-1.5 text-[12.5px] last:border-0"
                    >
                      <TicketKeyLinks keys={r.ticket_keys} />
                      <Link
                        to={{
                          pathname: `/pull-requests/${encodeURIComponent(r.pr_url)}`,
                          search,
                        }}
                        className="min-w-0 flex-1 truncate font-medium text-primary hover:text-accent"
                      >
                        {prLabel(r)}
                      </Link>
                      <span className="hidden min-w-0 max-w-[40%] truncate text-faint sm:block">
                        {r.repo} · {r.user_email.split("@")[0] || r.user_email}
                      </span>
                      <span className="w-20 text-right tabular-nums text-muted">
                        {fmtUsd(r.cost_usd)}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </>
        )}
      </Card>
    </section>
  );
}
