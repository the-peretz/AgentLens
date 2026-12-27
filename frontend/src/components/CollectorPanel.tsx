import { useEffect, useState } from "react";
import { useViewer } from "../lib/viewer";
import { Card } from "./ui/Card";

type Device = { paired: boolean; updated_at?: string; expires_at?: string; report?: unknown; token?: string };
const endpoint = "/api/collector";

export function CollectorPanel({ show }: { show: (report?: unknown) => void }) {
  const { demo, email } = useViewer();
  const team = !demo && !!email;
  const [device, setDevice] = useState<Device>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!team) return;
    const controller = new AbortController();
    fetch(endpoint, { signal: controller.signal, redirect: "error" })
      .then(response => {
        if (!response.ok) throw new Error();
        return response.json();
      })
      .then(data => { if (!controller.signal.aborted) setDevice(data); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [team, email]);

  async function manage(method: "POST" | "GET" | "DELETE") {
    if (method === "DELETE" && !confirm("Revoke this device and delete the synced report?")) return;
    setBusy(true);
    setError(false);
    try {
      const response = await fetch(endpoint + (method === "POST" ? "/pair" : ""), {
        method, redirect: "error", signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (method === "DELETE" || data.report) show(data.report);
      setDevice(method === "POST" ? { ...data, paired: true } : data);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <Card title="Background collection" actions={team && <button className="text-accent" disabled={busy || (!device && !error)}
    onClick={() => manage(device?.paired || !device ? "GET" : "POST")}>
    {device?.paired ? "Load latest report" : !device ? (error ? "Retry" : "Checking…") : "Pair device"}
  </button>}>
    <p className="text-sm text-muted">Schedule personal reports on macOS or Linux. By default, files stay on your device.
      {team && " Pair one device to upload daily counts by provider. Pairing lasts 90 days."}</p>
    <details open={!!device?.token} className="text-sm">
      <summary className="cursor-pointer text-accent">Collector setup</summary>
      <p className="my-2">From your AgentLens checkout, keep only the sources you use. Add --cursor with a CSV path for Cursor.</p>
      <pre className="overflow-auto rounded-md bg-card-alt p-3">python3 collector/background.py configure --claude ~/.claude/projects --codex ~/.codex/sessions{device?.paired && " --team " + window.location.origin}</pre>
      {device?.token && <label className="my-2 block">Paste this private token at the terminal prompt. It appears only once.
        <input readOnly className="block w-full rounded-md bg-card-alt p-2 font-mono" value={device.token} onFocus={e => e.target.select()} />
      </label>}
      <p className="mt-2">Schedule <code>python3 collector/background.py run</code> hourly with cron using absolute paths. See collector/README.md.</p>
    </details>
    {device?.paired && <div className="flex flex-wrap justify-between gap-3 text-sm text-muted">
      <span>{device.updated_at ? "Last sync " + new Date(device.updated_at).toLocaleString() : "Waiting for first upload"}
        {device.expires_at && " · Expires " + new Date(device.expires_at).toLocaleDateString()}</span>
      <button className="text-accent" disabled={busy} onClick={() => manage("DELETE")}>Revoke and delete</button>
    </div>}
    {error && <p role="alert">Couldn’t reach the collector. Check your team session and try again.</p>}
  </Card>;
}
