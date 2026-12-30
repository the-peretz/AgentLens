import { Link } from "react-router";
import { useTelemetry } from "../lib/telemetry";
import { useOperations } from "../api/hooks";
import type { OperationsResponse } from "../api/types";
import { fmtUsd } from "../lib/format";
import { Card } from "./ui/Card";
import { ErrorState } from "./ui/ErrorState";

function Budget({ budget }: Pick<OperationsResponse, "budget">) {
  const { spent_usd: spent, limit_usd: limit, state } = budget;
  const reached = state === "reached";
  const warning = state === "warning";
  const color = reached ? "bg-danger" : warning ? "bg-warning" : "bg-accent";
  const fraction = limit > 0 ? Math.min(spent / limit, 1) : 0;

  return (
    <div className="min-w-0 space-y-1 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-primary">Monthly CLI budget</h3>
        {(warning || reached) && (
          <span role="alert" className={`rounded px-2 py-0.5 font-semibold ${reached ? "bg-danger-bg text-danger" : "bg-warning-bg text-warning"}`}>
            Budget {state} · {reached ? "100%+" : `${budget.warning_percent ?? 80}%+`}
          </span>
        )}
      </div>
      {budget.measured === false ? (
        <p>Spend unavailable · {state === "off" ? "Budget off" : `Budget ${fmtUsd(limit)}`}</p>
      ) : state === "off" ? (
        <>
          <p>{fmtUsd(spent)} spent · Budget off</p>
          <p>Set a budget for CLI rollups on the <Link to="/workspace" className="text-accent">Workspace page</Link> to enable warnings.</p>
        </>
      ) : (
        <>
          <p>{fmtUsd(spent)} of {fmtUsd(limit)} · {fmtUsd(Math.abs(limit - spent))} {spent > limit ? "over" : "remaining"}</p>
          <div role="progressbar" aria-label="Monthly budget used" aria-valuenow={Math.floor(fraction * 100)}
            className="h-1.5 overflow-hidden rounded-full bg-hairline">
            <div className={`h-full rounded-full ${color}`} style={{ width: `${fraction * 100}%` }} />
          </div>
        </>
      )}
    </div>
  );
}

export function OperationsPanel() {
  const { has } = useTelemetry();
  const { data, isError } = useOperations();
  if (isError) return <ErrorState label="Couldn't load operations data" />;
  if (!data) return <p role="status" className="text-xs text-muted">Loading operations…</p>;

  const { recent, stale, waiting } = data.collectors;
  const { expected_days: days, completed_days: done, failed_days: failed } = data;
  const missing = days - done - failed;

  return (
    <section aria-label="Operations">
      <Card title="Operations" className="text-xs text-muted tabular-nums"
        actions={<span>Organization-wide · Current UTC month through yesterday · Filters don’t apply</span>}>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <div className="space-y-1">
            <h3 className="font-semibold text-primary">CLI history</h3>
            <p>Last successful rollup · {data.last_rollup ?? "No retained history"}</p>
            {days === 0 ? <p>No complete days this month.</p> : (
              <p>{done} of {days} days complete · {failed} failed · {missing} missing</p>
            )}
          </div>
          <div className="space-y-1">
            <h3 className="font-semibold text-primary">Unexpired collectors</h3>
            {recent + stale + waiting === 0 ? <p>No unexpired collectors.</p> : (
              <>
                <p>{recent} recent · {stale} stale · {waiting} with no retained report</p>
                <p>Recent reports arrived in the last 24 hours.</p>
              </>
            )}
          </div>
          {has("billing") && <div className="space-y-1 md:col-span-2 xl:col-span-1">
            <Budget budget={data.budget} />
            {data.budget.measured !== false && done < days && <p className="text-warning">Partial spend · CLI history is incomplete.</p>}
          </div>}
        </div>
      </Card>
    </section>
  );
}
