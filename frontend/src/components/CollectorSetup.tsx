import { useState } from "react";

const sources = [
  { name: "Claude Code", flag: '--claude "$HOME/.claude/projects"' },
  { name: "Codex", flag: '--codex "$HOME/.codex/sessions"' },
  { name: "Cursor", flag: '--cursor "$HOME/Downloads/cursor-usage.csv"' },
];

function CommandRow({ action, command }: { action: string; command: string }) {
  const [status, setStatus] = useState("");

  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setStatus("Copied");
    } catch {
      setStatus("Select the command and copy manually.");
    }
  }

  return <div className="flex flex-wrap items-center gap-2 rounded-md bg-card-alt p-3">
    <code className="min-w-0 flex-1 select-all break-words">{command}</code>
    <button type="button" className="text-accent" aria-label={`Copy ${action} command`} onClick={copy}>Copy</button>
    <span role="status" className="text-muted empty:hidden">{status}</span>
  </div>;
}

export function CollectorSetup({ blocked, paired }: { blocked?: string; paired: boolean }) {
  const [selected, setSelected] = useState<string[]>([]);
  const flags = sources.filter(source => selected.includes(source.name)).map(source => source.flag);
  const configure = ["agentlens-background configure", ...flags];
  if (paired && !blocked) {
    const origin = window.location.origin.replaceAll("'", "'\\''");
    configure.push(`--team '${origin}'`);
  }
  const command = configure.join(" ");

  return <div className="mt-3 flex flex-col gap-3">
    <p>Install the collector in an active Python 3.11+ virtual environment.</p>
    <CommandRow action="install" command="python -m pip install agentlens-collector" />
    <fieldset>
      <legend className="mb-2 font-medium">Choose at least one source</legend>
      <div className="flex flex-wrap gap-4">
        {sources.map(({ name }) => <label key={name} className="flex cursor-pointer items-center gap-2">
          <input type="checkbox" checked={selected.includes(name)} onChange={event =>
            setSelected(event.target.checked ? [...selected, name] : selected.filter(item => item !== name))
          } />
          {name}
        </label>)}
      </div>
    </fieldset>
    {selected.includes("Cursor") && <p>Replace the example Cursor path with your personal CSV export. Refresh the export manually.</p>}
    {blocked && <p role="status">{blocked}</p>}
    {!blocked && flags.length > 0 && <>
      <p>Running configure replaces all previous settings. Include every source you want to keep.</p>
      <CommandRow key={command} action="configure" command={command} />
      <CommandRow action="run" command="agentlens-background run" />
      <p className="text-muted">Open <code>~/.config/agentlens/report.json</code> below after a successful run.
        To schedule hourly runs with cron, use the absolute path from <code>command -v agentlens-background</code> followed by <code>run</code>.</p>
    </>}
  </div>;
}
