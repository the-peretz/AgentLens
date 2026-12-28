import { useEffect, useRef, useState } from "react";
import { useMe } from "../api/hooks";
import { CollectorSetup } from "./CollectorSetup";
import { Card } from "./ui/Card";

type Device = { paired: boolean; updated_at?: string; expires_at?: string; token?: string };
const endpoint = "/api/collector";

function nonBlank(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function deviceStatus(data: Partial<Device> | null): Device {
  if (typeof data?.paired !== "boolean") throw new Error("Invalid device status");
  return { paired: data.paired, updated_at: data.updated_at, expires_at: data.expires_at };
}

type PanelProps = { show: (report?: unknown) => void };

export function CollectorPanel({ show }: PanelProps) {
  const { data, isPending, isError } = useMe();
  const validViewer = !isError && typeof data?.demo === "boolean"
    && (data.email === null || nonBlank(data.email));
  const email = validViewer && !data.demo ? data.email : null;
  const accountIssue = isPending ? "Checking your account…"
    : !validViewer ? "Couldn’t verify your account. Reload to try again."
    : undefined;

  // A device and its one-time token belong to a single team account.
  return <DevicePanel key={email || ""} team={!!email} accountIssue={accountIssue} show={show} />;
}

function DevicePanel({ show, team, accountIssue }: PanelProps & { team: boolean; accountIssue?: string }) {
  const [slot, setSlot] = useState(1);
  const query = slot === 1 ? "" : `?slot=${slot}`;
  const active = useRef<AbortController | null>(null);
  const [device, setDevice] = useState<Device>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!team) return;
    const controller = new AbortController();
    active.current = controller;
    fetch(endpoint + query, { signal: controller.signal, redirect: "error" })
      .then(response => {
        if (!response.ok) throw new Error();
        return response.json();
      })
      .then(data => { if (!controller.signal.aborted) setDevice(deviceStatus(data)); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [team, query]);

  async function manage(method: "POST" | "GET" | "DELETE") {
    if (method === "DELETE" && !confirm("Revoke this device and delete the synced report?")) return;
    const controller = active.current;
    if (!controller || controller.signal.aborted) return;
    setBusy(true);
    setError(false);
    try {
      const response = await fetch(endpoint + (method === "POST" ? "/pair" : "") + query, {
        method, redirect: "error", signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
      });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (controller.signal.aborted) return;
      if (method === "POST") {
        if (!nonBlank(data?.token)) throw new Error("Missing device token");
        show();
        setDevice({ paired: true, token: data.token, expires_at: data.expires_at });
      } else {
        const status = deviceStatus(data);
        show(method === "GET" && status.paired ? data.report : undefined);
        setDevice(status);
      }
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  const deviceIssue = busy ? "Wait for the device update to finish."
    : team && error ? "Check your device status before configuring the collector."
    : team && !device ? "Checking device status…"
    : device?.paired && window.location.protocol !== "https:" ? "Open this dashboard over HTTPS to configure team sync."
    : undefined;

  return <Card title="Background collection" actions={team && <button className="text-accent" disabled={busy || (!device && !error)}
    onClick={() => manage(device?.paired || !device ? "GET" : "POST")}>
    {device?.paired ? "Load latest report" : !device ? (error ? "Retry" : "Checking…") : "Pair device"}
  </button>}>
    <p className="text-sm text-muted">Schedule personal reports on macOS or Linux. By default, files stay on your device.
      {team && " Pair up to five devices to upload daily counts by provider. Each pairing lasts 90 days."}</p>
    {team && <select aria-label="Device" className="rounded-md bg-card-alt p-2 text-sm"
      disabled={busy} value={slot} onChange={event => {
        if (Number(event.target.value) === slot) return;
        active.current?.abort();
        setDevice(undefined);
        setError(false);
        show();
        setSlot(Number(event.target.value));
      }}>
      {[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>Device {n}</option>)}
    </select>}
    <details key={slot} open={!!device?.token} className="text-sm">
      <summary className="cursor-pointer text-accent">Collector setup</summary>
      <CollectorSetup blocked={accountIssue ?? deviceIssue} paired={!!device?.paired} />
      {device?.token && <label className="my-2 block">Paste this private token at the terminal prompt. It appears only once.
        <input readOnly className="block w-full rounded-md bg-card-alt p-2 font-mono" value={device.token} onFocus={e => e.target.select()} />
      </label>}
    </details>
    {device?.paired && <div className="flex flex-wrap justify-between gap-3 text-sm text-muted">
      <span>{device.updated_at ? "Last sync " + new Date(device.updated_at).toLocaleString() : "Waiting for first upload"}
        {device.expires_at && " · Expires " + new Date(device.expires_at).toLocaleDateString()}</span>
      <button className="text-accent" disabled={busy} onClick={() => manage("DELETE")}>Revoke and delete</button>
    </div>}
    {error && <p role="alert">Couldn’t reach the collector. Check your team session and try again.</p>}
  </Card>;
}
