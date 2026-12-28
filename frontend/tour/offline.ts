/// <reference path="./sample.d.ts" />
import { ApiError } from "../src/api/client";
import type { OperationsResponse, OverviewResponse, SessionsResponse, TicketsResponse } from "../src/api/types";
import sample from "virtual:tour/sample-overview";

export { ApiError };
export const windows = ["7", "14", "30"] as const;
export function period(from?: string, to?: string) {
  const n = (Date.parse(to || "") - Date.parse(from || "")) / 86400000;
  return windows.find(day => Number(day) === n) ?? "30";
}

type Records = Record<string, unknown>;
const periods = {
  "7": () => import("virtual:tour/sample-7"),
  "14": () => import("virtual:tour/sample-14"),
  "30": () => import("virtual:tour/sample-30"),
};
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

function sampleOperations(): OperationsResponse {
  const today = String(sample.date);
  const overview = (sample["30"] as Records).overview as OverviewResponse;
  const history = overview.cost_trend.filter(point => point.date < today);
  const month = history.filter(point => point.date.startsWith(today.slice(0, 7)));
  const spent = Number(month.reduce((sum, point) => sum + point.cost_usd, 0).toFixed(2));
  const limit = 800;
  return {
    as_of: today + "T12:00:00Z",
    last_rollup: history.at(-1)?.date ?? null,
    completed_days: month.length,
    expected_days: Number(today.slice(8)) - 1,
    failed_days: 0,
    collectors: { recent: 9, stale: 2, waiting: 1 },
    budget: {
      spent_usd: spent, limit_usd: limit,
      state: spent >= limit ? "reached" : spent >= limit * 0.8 ? "warning" : "normal",
    },
  };
}

export async function apiGet(path: string, params: Filters = {}) {
  const route = decodeURIComponent(path.slice(5));
  if (route === "overview/operations") return sampleOperations();
  if (route === "security/audit") {
    return { events: [
      { occurred_at: sample.date + "T11:45:00Z", actor: "alex@example.org", action: "collector.pair", status: 200 },
      { occurred_at: sample.date + "T10:30:00Z", actor: "ingest", action: "ingest.budget", status: 401 },
      { occurred_at: sample.date + "T09:00:00Z", actor: "sam@example.org", action: "export.users", status: 200 },
    ] };
  }
  const days = params.days == null
    ? period(params.from, params.to)
    : windows.find(day => Number(day) === params.days);
  let key = route;
  if (route === "extra-usage") key += "/" + params.days;
  else if (route === "pull-requests/detail") key += "/" + params.url;
  else {
    const suffix = route === "pull-requests" ? params.user || params.repo : params.group || params.group_by;
    if (suffix) key += "/" + suffix;
  }
  let dataset: Records;
  if (route === "groups" || route === "overview/today") dataset = sample;
  else if (route === "overview" && days) dataset = sample[days] as Records;
  else if (route === "pull-requests/detail" || route.startsWith("tickets/") ||
           (route.startsWith("sessions/") && route !== "sessions/recent")) {
    dataset = (await import("virtual:tour/sample-details")).default;
  } else if (route === "sessions/recent" || route === "security/identity" ||
             route.startsWith("seats/multi-seat") || route.startsWith("extra-usage")) {
    dataset = (await import("virtual:tour/sample-common")).default;
  } else {
    if (!days) throw new ApiError(404,"No activity in this sample");
    dataset = (await periods[days]()).default;
  }
  if (!Object.hasOwn(dataset, key) || dataset[key] == null)
    throw new ApiError(404,"No activity in this sample");
  const data = dataset[key];
  if (params.user || params.repo) {
    if (route === "sessions") return filteredSessions(data as SessionsResponse, params);
    if (route === "tickets") return filteredTickets(data as TicketsResponse, params);
  }
  return data;
}
