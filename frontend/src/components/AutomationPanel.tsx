import { useState } from "react";
import { useAutomation, useAutomationPreview, useSaveAutomation } from "../api/hooks";
import type { AutomationPreferences, AutomationSummary } from "../api/types";
import { fmtRelative, fmtUsd } from "../lib/format";
import { Card } from "./ui/Card";

const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const channels = { email: "Email", slack: "Slack" };
const field = "mt-1 block w-full min-w-0 rounded-md border border-hairline bg-card-alt p-2 text-[13px] text-primary";
const button = "rounded-md border border-hairline bg-accent-bg px-3 py-2 font-medium text-accent disabled:opacity-50";

function Editor({ preferences, configured }: AutomationSummary) {
  const [edits, setEdits] = useState<AutomationPreferences | null>(null);
  const draft = edits ?? preferences;
  const save = useSaveAutomation();
  function change(patch: Partial<AutomationPreferences>) {
    save.reset();
    setEdits({ ...draft, ...patch });
  }

  const deliveryEnabled = preferences.alert_email || preferences.alert_slack ||
    preferences.report_email || preferences.report_slack;
  function pauseDelivery() {
    save.mutate({
      ...preferences,
      alert_email: false, alert_slack: false,
      report_email: false, report_slack: false,
    }, { onSuccess: () => setEdits(null) });
  }

  const { source, frequency, monthly_budget_usd: limit, warning_percent: warning } = draft;
  const valid = limit >= 0 && limit <= 1e9 && Number(limit.toFixed(2)) === limit &&
    Number.isInteger(warning) && warning >= 1 && warning <= 99;
  const preview = useAutomationPreview({
    source, frequency, monthly_budget_usd: limit, warning_percent: warning,
  }, valid);
  const ready = valid && preview.isSuccess;
  const budget = ready ? preview.data.budget : null;
  const blocked = (!configured.email && (draft.alert_email || draft.report_email)) ||
    (!configured.slack && (draft.alert_slack || draft.report_slack));

  return <form onSubmit={event => {
    event.preventDefault();
    if (ready && !blocked && !save.isPending) save.mutate(draft, { onSuccess: () => setEdits(null) });
  }}>
    <fieldset disabled={save.isPending} className="grid min-w-0 gap-4 xl:grid-cols-2">
      <Card title="Budget & schedule">
        <div className="grid gap-3 sm:grid-cols-3">
          <label>Spend source
            <select className={field} value={source}
              onChange={e => change({ source: e.target.value as AutomationPreferences["source"] })}>
              <option value="cli">CLI rollups</option>
              <option value="logs">Native logs</option>
              <option value="metrics">Native metrics</option>
            </select>
          </label>
          <label>Monthly budget (USD)
            <input className={field} type="number" required min={0} max={1e9} step="0.01"
              value={Number.isNaN(limit) ? "" : limit}
              onChange={e => change({ monthly_budget_usd: e.target.valueAsNumber })} />
          </label>
          <label>Warning (%)
            <input className={field} type="number" min={1} max={99} required
              value={Number.isNaN(warning) ? "" : warning}
              onChange={e => change({ warning_percent: e.target.valueAsNumber })} />
          </label>
        </div>
        {!valid ? <p role="alert">Enter a budget from $0 to $1 billion in whole cents and a warning from 1 to 99%.</p>
          : <p>{limit ? `Warn at ${fmtUsd(limit * warning / 100)} and alert again at ${fmtUsd(limit)}.` : "A zero budget turns off alerts."}</p>}
        {budget && <div className="space-y-1 rounded-lg border border-hairline bg-card-alt p-3 tabular-nums">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong className="text-base text-primary">
              {budget.spent_usd === null ? "Spend unavailable" : `${fmtUsd(budget.spent_usd)} spent`}
            </strong>
            <span className={budget.state === "reached" ? "text-danger" : budget.state === "warning" ? "text-warning" : ""}>
              Budget {budget.state}
            </span>
          </div>
          {limit > 0 && budget.spent_usd !== null && <div className="h-1.5 overflow-hidden rounded-full bg-hairline">
            <div className="h-full bg-accent" style={{ width: `${Math.min(100, 100 * budget.spent_usd / limit)}%` }} />
          </div>}
          <p>UTC month through yesterday · {budget.covered_days}/{budget.expected_days} days measured{budget.partial && " · Partial coverage"}</p>
        </div>}
        <h3 className="mt-auto font-semibold text-primary">Report schedule</h3>
        <div className="grid gap-3 sm:grid-cols-3">
          <label>Frequency
            <select className={field} value={frequency}
              onChange={e => change({ frequency: e.target.value as AutomationPreferences["frequency"] })}>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
            </select>
          </label>
          {frequency === "weekly" && <label>Weekday
            <select className={field} value={draft.weekday_utc}
              onChange={e => change({ weekday_utc: Number(e.target.value) })}>
              {weekdays.map((day, i) => <option key={day} value={i}>{day}</option>)}
            </select>
          </label>}
          <label>Hour (UTC)
            <select className={field} value={draft.hour_utc}
              onChange={e => change({ hour_utc: Number(e.target.value) })}>
              {Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{String(i).padStart(2, "0")}:00</option>)}
            </select>
          </label>
        </div>
      </Card>
      <Card title="Report preview" actions={<span>Aggregate only</span>}>
        {ready ? <pre className="whitespace-pre-wrap rounded-lg border border-hairline bg-card-alt p-3 font-mono text-[11px] leading-relaxed text-primary">
          {preview.data.body}
        </pre> : valid && preview.isError ? <div role="alert">
          Preview unavailable. <button type="button" className="text-accent" onClick={() => void preview.refetch()}>Retry preview</button>
        </div> : <p role="status">{valid ? "Preparing preview…" : "Check budget settings to preview."}</p>}
        <h3 className="font-semibold text-primary">Delivery channels</h3>
        {(["email", "slack"] as const).map(key => {
          const name = channels[key];
          return <div key={key} className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="mr-auto">{name} · {configured[key] ? <span className="text-success">Ready</span> : "Not configured"}</span>
            {(["report", "alert"] as const).map(kind => {
              const prop = `${kind}_${key}` as const;
              return <label className="flex items-center gap-2 capitalize" key={kind}>
                <input type="checkbox" aria-label={`${name} ${kind}s`} checked={draft[prop]}
                  disabled={!draft[prop] && (!ready || !configured[key] || (kind === "alert" && limit === 0))}
                  onChange={e => change({ [prop]: e.target.checked })} />
                {kind}s
              </label>;
            })}
          </div>;
        })}
        {(!configured.email || !configured.slack) && <p>Configure destinations in team.env and restart the service.</p>}
        {blocked && <p role="alert">Clear selections for unconfigured channels to save.</p>}
        <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-3">
          <span className="w-full">Saving applies your selections without sending a test message.</span>
          {deliveryEnabled && <button type="button" className="py-2 font-medium text-warning"
            onClick={pauseDelivery}>Pause all delivery</button>}
          <button className={button} disabled={!ready || blocked}>{save.isPending ? "Saving…" : "Save changes"}</button>
        </div>
        {save.isError && <p role="alert" className="text-danger">Couldn’t save changes. Check channel settings and try again.</p>}
        {save.isSuccess && <p role="status" className="text-success">Changes saved</p>}
      </Card>
    </fieldset>
  </form>;
}

export function AutomationPanel() {
  const { data, isError, refetch } = useAutomation();
  if (isError) return <Card title="Automation">
    <p role="alert">Couldn’t load settings. <button className="text-accent" onClick={() => void refetch()}>Try again</button></p>
  </Card>;
  if (!data) return <p role="status">Loading settings…</p>;
  return <>
    <Editor {...data} />
    <Card title="Recent deliveries">
      {data.deliveries.length === 0 ? <p>No delivery attempts yet.</p> :
        <ul className="divide-y divide-hairline">
          {data.deliveries.map(row => <li key={`${row.channel}-${row.kind}-${row.period}`} className="flex flex-wrap gap-3 py-2">
            <span className="font-medium capitalize text-primary">{row.kind} · {channels[row.channel]}</span>
            <span>{row.period}</span>
            <span className="ml-auto">{fmtRelative(row.created_at)}</span>
            <span className={row.status === "failed" ? "text-danger" : row.status === "sent" ? "text-success" : ""}>{row.status}</span>
          </li>)}
        </ul>}
    </Card>
  </>;
}
