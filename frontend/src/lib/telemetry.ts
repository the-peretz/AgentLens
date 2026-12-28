import { useViewer } from "./viewer";

// Setup, personal reports, audit history and imports work without SIEM data.
const requirements: Record<string, string[]> = {
  users: ["users"],
  sessions: ["sessions"],
  usage: ["models", "input", "output", "billing"],
  skills: ["skills"],
  subagents: ["subagents"],
  repos: ["repos", "context"],
  "pull-requests": ["pull-requests"],
  tickets: ["tickets"],
  "mcp-health": ["mcp-health"],
  impact: ["impact", "pull-requests"],
  cowork: ["cowork"],
  findings: ["tools", "users", "sessions", "impact", "cowork"],
};

export function useTelemetry() {
  const { demo, signals, signalsFailed } = useViewer();
  const has = (signal: string) => demo || signals?.includes(signal) === true;
  function supports(path: string) {
    const section = path.split("/")[1];
    if (section === "repos" && path.split("/")[2]) return has("repos");
    const needed = requirements[section];
    return !needed || needed.some(has);
  }
  return { has, supports, pending: !demo && !signals && !signalsFailed, signalsFailed };
}
