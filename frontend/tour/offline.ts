import { ApiError } from "../src/api/client";
import type { SessionsResponse, TicketsResponse } from "../src/api/types";
import raw from "./sample.json?raw";

export { ApiError };
export const windows = ["7", "14", "30"] as const;
export function period(from?: string, to?: string) {
  const n = (Date.parse(to || "") - Date.parse(from || "")) / 86400000;
  return windows.find(day => Number(day) === n) ?? "30";
}

type Records = Record<string, unknown>;
const sample: Records = JSON.parse(raw);
type Filters = {
  from?: string; to?: string; days?: number; group?: string;
  user?: string; repo?: string; group_by?: string; url?: string;
};

function filteredSessions(source: SessionsResponse, filters: Filters): SessionsResponse {
  const sessions = source.sessions.filter(row =>
    (!filters.user || row.user_email === filters.user.toLowerCase()) &&
    (!filters.repo || row.repo === filters.repo));
  return {sessions, total_sessions: sessions.length,
    total_tokens: sessions.reduce((sum,s) => sum + s.input_tokens + s.output_tokens, 0)};
}

// The fictional seed assigns each session exactly one ticket, user and repository.
function filteredTickets(source: TicketsResponse, filters: Filters): TicketsResponse {
  const tickets = source.tickets.filter(row =>
    (!filters.user || row.people.includes(filters.user.toLowerCase())) &&
    (!filters.repo || row.repos.includes(filters.repo)));
  const costs = tickets.map(t => t.cost_usd ?? 0).sort((a,b) => a-b);
  const n = costs.length;
  const sessions = tickets.reduce((sum,t) => sum + t.session_count, 0);
  return {tickets,summary:{
    tickets:n, sessions, sessions_in_range:sessions, sessions_without_ticket:0,
    pr_count:tickets.reduce((sum,t) => sum + t.pr_count, 0),
    cost_usd:costs.reduce((sum,c) => sum+c,0),
    median_cost_usd:n ? (costs[Math.floor((n-1)/2)] + costs[Math.floor(n/2)]) / 2 : null,
  }};
}

export async function apiGet(path: string, params: Filters = {}) {
  const route = decodeURIComponent(path.slice(5));
  const window = sample[params.days ?? period(params.from,params.to)] as Records;
  let key = route;
  if (route === "extra-usage") key += "/" + params.days;
  else if (route === "pull-requests/detail") key += "/" + params.url;
  else {
    const suffix = route === "pull-requests" ? params.user || params.repo : params.group || params.group_by;
    if (suffix) key += "/" + suffix;
  }
  for (const dataset of [window, sample.details as Records, sample]) {
    if (!dataset || !Object.hasOwn(dataset,key) || dataset[key] == null) continue;
    const data = dataset[key];
    if (params.user || params.repo) {
      if (route === "sessions") return filteredSessions(data as SessionsResponse, params);
      if (route === "tickets") return filteredTickets(data as TicketsResponse, params);
    }
    return data;
  }
  throw new ApiError(404,"No activity in this sample");
}
