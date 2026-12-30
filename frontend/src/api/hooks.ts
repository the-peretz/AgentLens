import { useViewer } from "../lib/viewer";
import { useTelemetry } from "../lib/telemetry";
import { useCallback } from "react";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ApiError, apiGet } from "./client";
import type { DateRange } from "../lib/useDateRange";
import type {
  AutomationPreferences,
  AutomationPreview,
  AutomationSummary,
  WorkspaceDiagnostics,
  ContextResponse,
  CoworkHookRow,
  CoworkMcpResponse,
  CoworkModelRow,
  CoworkOverviewResponse,
  CoworkPluginRow,
  CoworkToolRow,
  CoworkUserRow,
  ExtraUsageMonthResponse,
  ExtraUsageMonthsResponse,
  ExtraUsagePeriod,
  ExtraUsageResponse,
  FindingsResponse,
  GroupsResponse,
  ImpactResponse,
  McpDetailResponse,
  McpResponse,
  MultiSeatResponse,
  MultiSeatTimeline,
  MeResponse,
  ModelMixResponse,
  OperationsResponse,
  OverviewResponse,
  OverviewTodayResponse,
  PullRequestDetailResponse,
  PullRequestsResponse,
  SecurityBoardResponse,
  SecurityIdentityResponse,
  SecurityInventoryResponse,
  SecurityUserDetail,
  RepoDetailResponse,
  ReposResponse,
  SeatAdoptionResponse,
  SessionDetailResponse,
  SessionsRecentResponse,
  SessionsResponse,
  SkillDetailResponse,
  SkillFlowResponse,
  SkillsResponse,
  SubagentsResponse,
  SubagentTypeDetailResponse,
  SubagentUserDetailResponse,
  TelemetryCoverageResponse,
  TicketDetailResponse,
  TicketsResponse,
  UsageGroupBy,
  UsageResponse,
  UserDetailResponse,
  UserModelsResponse,
  UsersResponse,
  UsersSort,
} from "./types";

/** Live endpoints are cached server-side ~5 minutes; poll on the same cadence. */
const LIVE_REFETCH_INTERVAL_MS = 5 * 60_000;

/** Params shared by every list endpoint scoped to a date range. */
type Range = Pick<DateRange, "from" | "to">;

export interface SessionsFilters {
  user?: string;
  repo?: string;
  limit?: number;
  /** Lets the list page avoid requesting historical data until its History tab is selected. */
  enabled?: boolean;
  /** identity provider group name (`?group=`). `undefined`/absent means "no filter" -- see GroupFilter. */
  group?: string;
}

/**
 * Builds a `retry` function that fails fast on a 4xx (an unknown group is a
 * 404 -- deps.py `group_emails` -- and must not spend 3 retries with
 * backoff before surfacing) while otherwise DEFERRING to the QueryClient's
 * own default retry behavior, rather than hardcoding `failureCount < 3`.
 *
 * A per-query `retry` option REPLACES `defaultOptions.queries.retry`
 * entirely -- it does not layer on top of it. Hardcoding a retry count here
 * would silently break every test that relies on the test harness's
 * `retry: false` to fail a stubbed 500 immediately
 * (`createTestQueryClient` in src/test/utils.tsx), forcing them to wait out
 * real exponential backoff instead.
 */
function useNoRetryOn4xx() {
  const queryClient = useQueryClient();
  return useCallback(
    (failureCount: number, error: unknown) => {
      if (
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500
      ) {
        return false;
      }
      const fallback = queryClient.getDefaultOptions().queries?.retry;
      if (typeof fallback === "function") {
        return fallback(failureCount, error as Error);
      }
      if (typeof fallback === "number") return failureCount < fallback;
      if (fallback === false) return false;
      return failureCount < 3; // React Query's own built-in default.
    },
    [queryClient],
  );
}


export function useTelemetryCoverage({ from, to }: Range) {
  const { email, isAdmin, isSecurity, isLoading } = useViewer();
  return useQuery({
    enabled: import.meta.env.MODE !== "tour" && !isLoading && !!email,
    refetchInterval: 300_000,
    queryKey: ["telemetry-coverage", email, isAdmin, isSecurity, from, to],
    queryFn: () => apiGet<TelemetryCoverageResponse>("/api/telemetry/coverage", { from, to }),
    retry: useNoRetryOn4xx(),
  });
}

export function useOverview(range: Range, group?: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["overview", range.from, range.to, group],
    queryFn: () =>
      apiGet<OverviewResponse>("/api/overview", {
        from: range.from,
        to: range.to,
        group,
      }),
    retry,
  });
}

export function useOperations() {
  return useQuery({
    queryKey: ["operations"],
    queryFn: () => apiGet<OperationsResponse>("/api/overview/operations"),
    refetchInterval: LIVE_REFETCH_INTERVAL_MS,
  });
}

export function useOverviewToday() {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("session-counts"),
    queryKey: ["overview-today"],
    queryFn: () => apiGet<OverviewTodayResponse>("/api/overview/today"),
    refetchInterval: LIVE_REFETCH_INTERVAL_MS,
  });
}


export function useUsage(range: Range, groupBy: UsageGroupBy) {
  return useQuery({
    queryKey: ["usage", range.from, range.to, groupBy],
    queryFn: () =>
      apiGet<UsageResponse>("/api/usage", {
        from: range.from,
        to: range.to,
        group_by: groupBy,
      }),
  });
}


export function useUsers(
  range: Range,
  sort: UsersSort,
  limit = 1000,
  group?: string,
) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["users", range.from, range.to, sort, limit, group],
    queryFn: () =>
      apiGet<UsersResponse>("/api/users", {
        from: range.from,
        to: range.to,
        sort,
        limit,
        group,
      }),
    retry,
  });
}

export function useUserDetail(email: string, range: Range) {
  return useQuery({
    queryKey: ["user-detail", email, range.from, range.to],
    queryFn: () =>
      apiGet<UserDetailResponse>(`/api/users/${encodeURIComponent(email)}`, {
        from: range.from,
        to: range.to,
      }),
    retry: (failureCount, error) =>
      !(
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500
      ) && failureCount < 3,
  });
}


export function useModelMix(range: Range) {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("user-models"),
    queryKey: ["model-mix", range.from, range.to],
    queryFn: () =>
      apiGet<ModelMixResponse>("/api/model-usage/mix", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useUserModels(email: string, range: Range) {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("user-models"),
    queryKey: ["user-models", email, range.from, range.to],
    queryFn: () =>
      apiGet<UserModelsResponse>(
        `/api/model-usage/user/${encodeURIComponent(email)}`,
        {
          from: range.from,
          to: range.to,
        },
      ),
  });
}


export function useSessions(range: Range, filters: SessionsFilters = {}) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: [
      "sessions",
      range.from,
      range.to,
      filters.user,
      filters.repo,
      filters.limit,
      filters.group,
    ],
    queryFn: () =>
      apiGet<SessionsResponse>("/api/sessions", {
        from: range.from,
        to: range.to,
        user: filters.user,
        repo: filters.repo,
        limit: filters.limit,
        group: filters.group,
      }),
    enabled: filters.enabled,
    retry,
  });
}

export function useRecentSessions() {
  return useQuery({
    queryKey: ["sessions-recent"],
    queryFn: () => apiGet<SessionsRecentResponse>("/api/sessions/recent"),
    refetchInterval: LIVE_REFETCH_INTERVAL_MS,
  });
}

export function useSessionDetail(id: string) {
  return useQuery({
    queryKey: ["session-detail", id],
    queryFn: () =>
      apiGet<SessionDetailResponse>(`/api/sessions/${encodeURIComponent(id)}`),
    retry: (failureCount, error) =>
      !(
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500
      ) && failureCount < 3,
  });
}


export function useSkills(range: Range) {
  return useQuery({
    queryKey: ["skills", range.from, range.to],
    queryFn: () =>
      apiGet<SkillsResponse>("/api/skills", { from: range.from, to: range.to }),
  });
}

export function useSkillDetail(name: string, range: Range) {
  return useQuery({
    queryKey: ["skill-detail", name, range.from, range.to],
    queryFn: () =>
      apiGet<SkillDetailResponse>(`/api/skills/${encodeURIComponent(name)}`, {
        from: range.from,
        to: range.to,
      }),
    retry: (failureCount, error) =>
      !(
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500
      ) && failureCount < 3,
  });
}

export function useSkillFlow(
  name: string,
  range: Range,
  options: { enabled?: boolean } = {},
) {
  return useQuery({
    queryKey: ["skill-flow", name, range.from, range.to],
    queryFn: () =>
      apiGet<SkillFlowResponse>(
        `/api/skills/${encodeURIComponent(name)}/flow`,
        { from: range.from, to: range.to },
      ),
    retry: (failureCount, error) =>
      !(
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500
      ) && failureCount < 3,
    enabled: options.enabled ?? true,
  });
}


export function useRepos(range: Range) {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("repos"),
    queryKey: ["repos", range.from, range.to],
    queryFn: () =>
      apiGet<ReposResponse>("/api/repos", { from: range.from, to: range.to }),
  });
}

export function useRepoDetail(repo: string, range: Range) {
  return useQuery({
    queryKey: ["repo-detail", repo, range.from, range.to],
    queryFn: () =>
      apiGet<RepoDetailResponse>(`/api/repos/${encodeURIComponent(repo)}`, {
        from: range.from,
        to: range.to,
      }),
  });
}

export interface PullRequestsFilters {
  user?: string;
  repo?: string;
}

export function usePullRequests(
  range: Range,
  filters: PullRequestsFilters = {},
) {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("pull-requests"),
    queryKey: [
      "pull-requests",
      range.from,
      range.to,
      filters.user,
      filters.repo,
    ],
    queryFn: () =>
      apiGet<PullRequestsResponse>("/api/pull-requests", {
        from: range.from,
        to: range.to,
        user: filters.user,
        repo: filters.repo,
      }),
  });
}

export const PR_PAGE_SIZE = 25;

export function usePullRequestSearch(range: Range, q: string, offset: number, enabled: boolean) {
  return useQuery({
    retry: false,
    queryKey: ["pull-requests-search", range.from, range.to, q, offset],
    queryFn: () =>
      apiGet<Pick<PullRequestsResponse, "pull_requests"> & { total: number }>(
        "/api/pull-requests/search",
        { from: range.from, to: range.to, q, offset, limit: PR_PAGE_SIZE },
      ),
    enabled,
  });
}

/** `prUrl` is the PR's GitHub URL; the backend canonicalizes owner/repo casing. */
export function usePullRequestDetail(prUrl: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["pull-request-detail", prUrl],
    queryFn: () =>
      apiGet<PullRequestDetailResponse>("/api/pull-requests/detail", {
        url: prUrl,
      }),
    retry,
    enabled: prUrl !== "",
  });
}

/**
 * `group` MUST be in the queryKey (see the comment above `useOverview`).
 * `sort` is "cost_usd" | "last_activity_at"; the server forces non-admins to
 * the latter.
 */
export function useTickets(
  range: Range,
  filters: { user?: string; repo?: string; sort?: string },
  group?: string,
) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: [
      "tickets",
      range.from,
      range.to,
      filters.user,
      filters.repo,
      filters.sort,
      group,
    ],
    queryFn: () =>
      apiGet<TicketsResponse>("/api/tickets", {
        from: range.from,
        to: range.to,
        user: filters.user,
        repo: filters.repo,
        sort: filters.sort,
        group,
      }),
    retry,
  });
}

/** `key` is case-insensitive server-side; malformed 422s and unknown 404s. */
export function useTicketDetail(key: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["ticket-detail", key],
    queryFn: () =>
      apiGet<TicketDetailResponse>(`/api/tickets/${encodeURIComponent(key)}`),
    retry,
    enabled: key !== "",
  });
}

export function useContextFiles(range: Range) {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("context"),
    queryKey: ["context", range.from, range.to],
    queryFn: () =>
      apiGet<ContextResponse>("/api/context", {
        from: range.from,
        to: range.to,
      }),
  });
}


export function useImpact(range: Range) {
  const { has } = useTelemetry();
  return useQuery({
    enabled: has("impact"),
    queryKey: ["impact", range.from, range.to],
    queryFn: () =>
      apiGet<ImpactResponse>("/api/impact", { from: range.from, to: range.to }),
  });
}


export function useMcp(range: Range) {
  return useQuery({
    queryKey: ["mcp", range.from, range.to],
    queryFn: () =>
      apiGet<McpResponse>("/api/mcp", { from: range.from, to: range.to }),
  });
}

export function useMcpDetail(server: string, range: Range) {
  return useQuery({
    queryKey: ["mcp-detail", server, range.from, range.to],
    queryFn: () =>
      apiGet<McpDetailResponse>(`/api/mcp/${encodeURIComponent(server)}`, {
        from: range.from,
        to: range.to,
      }),
  });
}


export function useSeatAdoption(days: number, group?: string, month?: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["seat-adoption", days, group, month],
    queryFn: () =>
      apiGet<SeatAdoptionResponse>(
        "/api/seats/adoption",
        month ? { month, group } : { days, group },
      ),
    retry,
  });
}

export function useMultiSeat(enabled = true) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["multi-seat"],
    queryFn: () => apiGet<MultiSeatResponse>("/api/seats/multi-seat"),
    enabled,
    retry,
  });
}

export function useMultiSeatTimeline(email: string | null) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["multi-seat-timeline", email],
    queryFn: () =>
      apiGet<MultiSeatTimeline>(
        `/api/seats/multi-seat/${encodeURIComponent(email!)}/timeline`,
      ),
    enabled: !!email,
    retry,
  });
}


export function useExtraUsage(period: ExtraUsagePeriod) {
  return useQuery({
    queryKey: ["extra-usage", period],
    queryFn: () =>
      typeof period === "number"
        ? apiGet<ExtraUsageResponse>("/api/extra-usage", { days: period })
        : apiGet<ExtraUsageMonthResponse>("/api/extra-usage", {
            month: period,
          }),
  });
}

export function useExtraUsageMonths() {
  return useQuery({
    queryKey: ["extra-usage", "months"],
    queryFn: () => apiGet<ExtraUsageMonthsResponse>("/api/extra-usage/months"),
  });
}


export function useCoworkOverview(range: Range) {
  return useQuery({
    queryKey: ["cowork-overview", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkOverviewResponse>("/api/cowork/overview", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useCoworkUsers(range: Range) {
  return useQuery({
    queryKey: ["cowork-users", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkUserRow[]>("/api/cowork/users", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useCoworkModels(range: Range) {
  return useQuery({
    queryKey: ["cowork-models", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkModelRow[]>("/api/cowork/models", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useCoworkTools(range: Range) {
  return useQuery({
    queryKey: ["cowork-tools", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkToolRow[]>("/api/cowork/tools", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useCoworkHooks(range: Range) {
  return useQuery({
    queryKey: ["cowork-hooks", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkHookRow[]>("/api/cowork/hooks", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useCoworkPlugins(range: Range) {
  return useQuery({
    queryKey: ["cowork-plugins", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkPluginRow[]>("/api/cowork/plugins", {
        from: range.from,
        to: range.to,
      }),
  });
}

export function useCoworkMcp(range: Range) {
  return useQuery({
    queryKey: ["cowork-mcp", range.from, range.to],
    queryFn: () =>
      apiGet<CoworkMcpResponse>("/api/cowork/mcp", {
        from: range.from,
        to: range.to,
      }),
  });
}


export function useFindings(range: Range) {
  return useQuery({
    queryKey: ["findings", range.from, range.to],
    queryFn: () =>
      apiGet<FindingsResponse>("/api/findings", {
        from: range.from,
        to: range.to,
      }),
  });
}


/** Open to every viewer (see backend/app/api/groups.py); no admin gate. */
export function useGroups() {
  return useQuery({
    queryKey: ["groups"],
    queryFn: () => apiGet<GroupsResponse>("/api/groups"),
    staleTime: 5 * 60_000,
  });
}


export function useSignals(enabled: boolean) {
  return useQuery({
    queryKey: ["telemetry"],
    queryFn: () => apiGet<string[]>("/api/telemetry"),
    enabled,
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
}

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => apiGet<MeResponse>("/api/me"),
    staleTime: Infinity,
  });
}


export function useSecurityInventory(range: Range, group?: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["security-inventory", range.from, range.to, group],
    queryFn: () =>
      apiGet<SecurityInventoryResponse>("/api/security/inventory", {
        from: range.from,
        to: range.to,
        group,
      }),
    retry,
  });
}

export function useSecurityUser(email: string, range: Range, enabled: boolean) {
  return useQuery({
    queryKey: ["security-user", email, range.from, range.to],
    queryFn: () =>
      apiGet<SecurityUserDetail>(
        `/api/security/users/${encodeURIComponent(email)}`,
        { from: range.from, to: range.to },
      ),
    enabled,
  });
}

export function useSecurityIdentity() {
  return useQuery({
    queryKey: ["security-identity"],
    queryFn: () => apiGet<SecurityIdentityResponse>("/api/security/identity"),
  });
}

export function useSecurityBoard(range: Range) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["security-board", range.to],
    queryFn: () =>
      apiGet<SecurityBoardResponse>("/api/security/board", {
        from: range.from,
        to: range.to,
      }),
    retry,
  });
}


export function useSubagents(range: Range, group?: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["subagents", range.from, range.to, group],
    queryFn: () =>
      apiGet<SubagentsResponse>("/api/subagents", {
        from: range.from,
        to: range.to,
        group,
      }),
    retry,
  });
}

export function useSubagentType(type: string, range: Range, group?: string) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["subagent-type", type, range.from, range.to, group],
    queryFn: () =>
      apiGet<SubagentTypeDetailResponse>(
        `/api/subagents/types/${encodeURIComponent(type)}`,
        { from: range.from, to: range.to, group },
      ),
    retry,
  });
}

export function useSubagentUser(email: string, range: Range) {
  const retry = useNoRetryOn4xx();
  return useQuery({
    queryKey: ["subagent-user", email, range.from, range.to],
    queryFn: () =>
      apiGet<SubagentUserDetailResponse>(
        `/api/subagents/users/${encodeURIComponent(email)}`,
        { from: range.from, to: range.to },
      ),
    retry,
  });
}

export interface AuditEvent {
  occurred_at: string;
  actor: string;
  action: string;
  status: number;
}

export function useSecurityAudit(action: string, offset: number) {
  return useQuery({
    queryKey: ["security-audit", action, offset],
    queryFn: () =>
      apiGet<{ events: AuditEvent[]; has_more?: boolean; actions?: string[] }>(
        "/api/security/audit",
        { action: action || undefined, offset },
      ),
    placeholderData: keepPreviousData,
  });
}

export function useWorkspaceDiagnostics() {
  return useQuery({
    queryKey: ["workspace-diagnostics"],
    queryFn: () => apiGet<WorkspaceDiagnostics>("/api/admin/diagnostics"),
    retry: false,
  });
}

const automationPath = "/api/admin/automation";

export function useAutomation() {
  return useQuery({
    queryKey: ["automation"],
    queryFn: () => apiGet<AutomationSummary>(automationPath),
    retry: false,
  });
}

export function useAutomationPreview(
  params: Pick<AutomationPreferences, "source" | "frequency" | "monthly_budget_usd" | "warning_percent">,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["automation-preview", params],
    queryFn: () => apiGet<AutomationPreview>(automationPath + "/preview", params),
    enabled,
    retry: false,
  });
}

export function useSaveAutomation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (preferences: AutomationPreferences) => {
      const response = await fetch(automationPath, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(preferences),
      });
      if (!response.ok) throw new ApiError(response.status, "Couldn’t save automation");
      return (await response.json()) as AutomationSummary;
    },
    onSuccess: (result) => {
      client.setQueryData(["automation"], result);
      void client.invalidateQueries({ queryKey: ["operations"] });
    },
  });
}
