import { useState } from "react";
import type { PullRequestsSummary } from "../api/types";
import { fmtUsd } from "../lib/format";
import { Card } from "./ui/Card";

const field = "mt-1 block w-full rounded-md border border-hairline bg-card-alt p-2 text-primary";

function estimate(prs: number, cost: number, minutes: number, hourly: number) {
  if (!Number.isFinite(minutes) || minutes < 0 || !Number.isFinite(hourly) || hourly <= 0) {
    return null;
  }
  const value = prs * minutes / 60 * hourly;
  const net = value - cost;
  const roi = cost > 0 ? net / cost * 100 : null;
  const breakEven = cost / prs / hourly * 60;
  if (![value, net, breakEven, roi ?? 0].every(Number.isFinite)) return null;
  return { value, net, roi, breakEven };
}

function rounded(value: number) {
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

export function PrReturn({ summary }: { summary: PullRequestsSummary }) {
  const [minutes, setMinutes] = useState("");
  const [hourly, setHourly] = useState("");
  const { prs, sessions, cost_usd: cost } = summary;
  const linked = Number.isSafeInteger(sessions) && sessions > 0;
  const available = Number.isSafeInteger(prs) && prs > 0 && linked &&
    cost !== null && Number.isFinite(cost) && cost >= 0;
  const result = available && minutes && hourly
    ? estimate(prs, cost, Number(minutes), Number(hourly))
    : null;

  return (
    <section aria-label="PR ROI scenario">
      <Card title="PR ROI scenario" className="text-xs text-muted">
        {!available ? (
          <p>{prs > 0 && !linked
            ? "No sessions linked to these PRs. Cost and ROI are unavailable."
            : "Select a range with PRs and available linked session costs."}</p>
        ) : (
          <>
            <p>
              {prs.toLocaleString()} PRs · {fmtUsd(cost)} across distinct linked sessions.
              Excludes non-PR costs, subscriptions and overhead. Assumptions stay in this tab.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <label>Minutes saved per PR
                <input type="number" min={0} step="any" autoComplete="off" className={field}
                  value={minutes} onChange={e => setMinutes(e.target.value)} />
              </label>
              <label>Hourly value (USD)
                <input type="number" min={0} step="any" autoComplete="off" className={field}
                  value={hourly} onChange={e => setHourly(e.target.value)} />
              </label>
            </div>
            <div aria-live="polite" className="flex flex-wrap gap-x-6 gap-y-2 rounded-md bg-card-alt p-3 tabular-nums [overflow-wrap:anywhere]">
              {result ? (
                <>
                  <span>Time value <strong className="text-primary">{fmtUsd(result.value)}</strong></span>
                  <span>Net value <strong className="text-primary">{fmtUsd(result.net)}</strong></span>
                  <span>ROI <strong className="text-primary">{result.roi === null ? "unavailable at zero cost" : rounded(result.roi) + "%"}</strong></span>
                  <span>Break-even <strong className="text-primary">{rounded(result.breakEven)} min/PR</strong></span>
                </>
              ) : (
                <span>Enter zero or more minutes and a positive hourly value within the calculation range.</span>
              )}
            </div>
          </>
        )}
      </Card>
    </section>
  );
}
