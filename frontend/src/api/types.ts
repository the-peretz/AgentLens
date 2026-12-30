/**
 * Response types for every `/api/*` endpoint. The authoritative contract is
 * the backend implementation itself (`backend/app/api/*.py`), NOT the
 * quick-reference in `docs/design/frontend-design-prompt.md` — that doc is a
 * design-time sketch and has been found to diverge from what the backend
 * actually returns (rate scale, skill sources shape, a couple of missing
 * fields). Every type below was checked against the FastAPI route that
 * produces it; see the per-field comments for the exact backend line/rule
 * that justifies a divergence from the design doc.
 *
 * Dates are ISO strings; timestamps are naive UTC (no trailing "Z" from the
 * API) — parse with `parseUtc` from `src/lib/format.ts` before rendering.
 */


export interface OverviewKpis {
  active_users_7d: number;
  active_users_30d: number;
  cost_mtd: number;
  /**
   * The month `cost_mtd` covers, as that month's 1st (`YYYY-MM-DD`), so the
   * tile can name it. `null` when the viewed range ends BEFORE the current
   * month -- `cost_mtd` is then a correct-but-misleading 0.0, and the tile
   * shows "not in range" rather than a dollar figure.
   *
   * Redacted to `null` for non-admins like every other cost key, which is
   * harmless: the Cost MTD tile is admin-only, so a non-admin never reads
   * this field.
   */
  cost_mtd_month: string | null;
  cost_prev_month: number;
  total_sessions: number;
  /** CLI subagent launches over the range, group-scoped; Desktop/Cowork not counted. */
  total_subagents: number;

  total_requests?: number;
  api_errors?: number;
  /**
   * `backend/app/services/overview.py` `overview_stats`: input tokens summed
   * across CLI (`DailyUserStats`) + Desktop/Cowork (`DailyCoworkUserStats`),
   * both of which carry `user_email`. Unlike `total_requests` above, this KPI
   * (and every other token key below) IS group-scopable and is NEVER omitted
   * — always present, including under a `?group=` filter and for an empty
   * group (0, not absent). Do not treat these as optional / `?? 0`-able.
   */
  input_tokens: number;
  /** Combined CLI + Desktop, same rules as `input_tokens`. */
  output_tokens: number;
  /** CLI-only half of `input_tokens` (`DailyUserStats.input_tokens`). */
  cli_input_tokens: number;
  /** CLI-only half of `output_tokens` (`DailyUserStats.output_tokens`). */
  cli_output_tokens: number;
  /** Desktop/Cowork-only half of `input_tokens` (`DailyCoworkUserStats.input_tokens`). */
  desktop_input_tokens: number;
  /** Desktop/Cowork-only half of `output_tokens` (`DailyCoworkUserStats.output_tokens`). */
  desktop_output_tokens: number;
  /**
   * Combined CLI + Desktop cache-read tokens. Kept separate from
   * `input_tokens` rather than folded in: cache tokens routinely dwarf real
   * input tokens by 10-50x, so summing them together would make
   * `input_tokens` a mostly-cache number that misrepresents "new" input.
   */
  cache_read_tokens: number;
  /** Combined CLI + Desktop cache-creation tokens. See `cache_read_tokens`. */
  cache_creation_tokens: number;
}

export interface CostTrendPoint {
  date: string;
  cost_usd: number;
}

export interface ErrorTrendPoint {
  date: string;
  api_errors: number;
}

export interface TopModel {
  model: string;
  cost_usd: number;
  requests: number;
}

export interface TopSkill {
  skill_name: string;
  invocations: number;
}

export interface OverviewResponse {
  kpis: OverviewKpis;
  cost_trend: CostTrendPoint[];
  error_trend: ErrorTrendPoint[];
  /** Omitted under `?group=` for the same reason as `kpis.total_requests` — see its comment. */
  top_models?: TopModel[];
  top_skills: TopSkill[];
}


export interface OperationsResponse {
  as_of: string;
  last_rollup: string | null;
  completed_days: number;
  expected_days: number;
  failed_days: number;
  collectors: { recent: number; stale: number; waiting: number };
  budget: {
    spent_usd: number;
    limit_usd: number;
    warning_percent?: number;
    measured?: boolean;
    state: "off" | "normal" | "warning" | "reached";
  };
}

export interface OverviewTodayResponse {
  active_users: number | null;
  sessions: number | null;
  cost_usd: number | null;
  as_of: string;
  live_unavailable: boolean;
}


export type UsageGroupBy = "model" | "user";

export interface UsageSeriesPoint {
  date: string;
  key: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
}

export interface UsageResponse {
  series: UsageSeriesPoint[];
}


export type UsersSort = "cost_usd" | "sessions" | "prompts" | "subagents";

export interface UserSummary {
  user_email: string;
  /** `backend/app/api/users.py` `_latest_names`/`list_users`: defaults to `""` when no session row has a name, never null. */
  user_name: string;
  last_seen: string | null;
  sessions: number;
  prompts: number;
  /** CLI subagent launches (`subagent.start`) summed over the range; Desktop/Cowork not counted. */
  subagents: number;
  cost_usd: number;
  tool_calls: number;
  api_errors: number;
  /** `input_tokens + output_tokens` (cache tokens excluded), summed over the range. */
  tokens: number;
}

export interface UsersResponse {
  users: UserSummary[];
  /** `backend/app/services/users.py` `list_users`: range-wide sums, independent of `limit`. */
  totals: {
    cost_usd: number;
    tokens: number;
  };
}


export interface UserDailyPoint {
  date: string;
  sessions: number;
  prompts: number;
  subagents: number;
  cost_usd: number;
  tool_calls: number;
  api_errors: number;
}

export interface UserRepoRow {
  repo: string;
  sessions: number;
  edits: number;

  prs_created: number | null;
  loc_added: number | null;
  loc_removed: number | null;
  commits: number | null;
}

export interface UserSkillRow {
  skill_name: string;
  invocations: number;
}

export interface UserImpact {
  loc_added: number;
  loc_removed: number;
  commits: number;
  prs: number;
  active_user_seconds: number;
  edit_accepts: number;
  edit_rejects: number;
}

export interface UserDetailResponse {
  /**
   * `backend/app/api/users.py` `user_detail`: the `totals` dict literally built there has
   * ONLY these six keys — no `user_name`/`last_seen` (unlike the `/api/users` list row).
   * Not one of the coordinator's 7 flagged items, but caught while re-verifying this file
   * against the backend source directly; pages needing a display name/last-seen for a user
   * detail header must get them from the `/api/users` list response instead.
   */
  totals: {
    user_email: string;
    sessions: number;
    prompts: number;
    subagents: number;
    cost_usd: number;
    tool_calls: number;
    api_errors: number;
  };
  daily: UserDailyPoint[];
  repos: UserRepoRow[];
  skills: UserSkillRow[];
  impact: UserImpact;
}


export interface SessionSummary {
  session_id: string;
  user_email: string;
  /**
   * `backend/app/api/sessions.py` `_to_json`/`_row_to_json`: both paths coerce
   * this to `""` when absent (`_row_to_json` via `row.get(...) or ""`;
   * `_to_json` reads the non-nullable `SessionSummary.user_name` column, which
   * defaults to `""`). Typed as plain `string`: an empty string means "absent"
   * — callers should treat `""` the same as they would a null (e.g. render a
   * placeholder), not render a literal blank.
   */
  user_name: string;
  repo: string;
  branch: string;
  model: string;
  terminal_type: string;
  /**
   * Both `_to_json` (real DB column, nullable) and `_row_to_json` (live
   * aggregation, may not have observed a session.start event yet) emit a real
   * `null` here — never coerced to `""` like the other string fields above.
   */
  started_at: string | null;
  /** Null exactly when the session hasn't ended yet (backend emits real `null`, never coerced). */
  ended_at: string | null;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  prompts: number;
  tool_calls: number;
  api_errors: number;
}

export interface SessionsResponse {
  sessions: SessionSummary[];
  /**
   * `backend/app/services/sessions.py` `list_sessions`: server-side
   * `SUM(input_tokens + output_tokens)` over the full filtered range (same
   * WHERE as `sessions`, not capped by `limit`) — never derive this from
   * `sessions` client-side, since that only reflects the returned page.
   */
  total_tokens: number;
  /**
   * `backend/app/services/sessions.py` `list_sessions`: server-side `COUNT`
   * over the SAME filtered range and WHERE as `total_tokens`, computed in
   * the same query — never derive this from `sessions.length`, which is
   * capped by `limit`.
   */
  total_sessions: number;
}


export interface SessionsRecentResponse {
  sessions: SessionSummary[];
  /** `backend/app/api/sessions.py` `recent_sessions`/`fetch`: cache timestamp, always present. */
  as_of: string;
  live_unavailable: boolean;
}


export interface SessionSpan {
  op: string;
  /**
   * Naive-UTC ISO string, or null when the backend could not parse the
   * underlying Coralogix span timestamp (`services/sessions.py`'s
   * `_iso_from_span_ts` normalizes Coralogix's raw epoch-nanosecond
   * `$m.timestamp` value to this shape before it ever reaches the API).
   */
  ts: string | null;
  tool_name: string | null;
  model: string | null;
  cost_usd: number | null;
  skill_name: string | null;
  subagent_type: string | null;
  command_family: string | null;
}

/** The detail summary only: upper-case, sorted Jira keys from the branch and the session's PRs. */
export type SessionDetailSummary = SessionSummary & { ticket_keys: string[] };

export interface SessionDetailResponse {
  summary: SessionDetailSummary | null;
  spans: SessionSpan[];
  /**
   * `backend/app/api/sessions.py` `session_detail`: true when the Coralogix
   * span fetch failed (spans degrade to `[]` but the summary, if any, still
   * comes from Postgres and stays populated).
   */
  live_unavailable: boolean;
}


/** Per-source invocation/success counts. `backend/app/api/skills_agg.py` `skill_rows`: `sources` is a
 * dict keyed by the raw `source` column value (known keys: "slash_command", "tool_invocation"),
 * each value `{invocations, successes}` — NOT a fixed pair of bare numbers. */
export type SkillSources = Record<
  string,
  { invocations: number; successes: number }
>;

export interface SkillSummary {
  skill_name: string;
  /** `backend/app/api/skills_agg.py` `_resolve_plugin`/`skill_rows`: resolved display value,
   * defaults to `""` when no source carried a plugin name — never null. */
  plugin: string;
  invocations: number;
  successes: number;
  /** 0–1 fraction (`round(successes/invocations, 4)` in `skill_rows`), NOT a 0–100 percent — format with `fmtPct`. */
  success_rate: number;
  users: number;
  avg_duration_ms: number;
  sources: SkillSources;
  /** Turn-attributed (approx): total tokens of prompt-turns the skill ran in. */
  tokens: number;
  /** Turn-attributed (approx) cost; a turn running several skills credits each. */
  cost_usd: number;
}

export interface SkillsResponse {
  skills: SkillSummary[];
}


export interface SkillDailyPoint {
  date: string;
  invocations: number;
  /** Turn-attributed (approx): total tokens of prompt-turns the skill ran in. */
  tokens: number;
  /** Turn-attributed (approx) cost; a turn running several skills credits each. */
  cost_usd: number;
}

export interface SkillUserRow {
  user_email: string;
  invocations: number;
  /** Turn-attributed (approx): total tokens of prompt-turns the skill ran in. */
  tokens: number;
  /** Turn-attributed (approx) cost; a turn running several skills credits each. */
  cost_usd: number;
}

export interface SkillDetailResponse {
  daily: SkillDailyPoint[];
  users: SkillUserRow[];
}


export type FlowLayer = "skill" | "model" | "tool" | "mcp" | "repo";

export interface FlowNode {
  id: string;
  layer: FlowLayer;
  label: string;
  value: number;
}

export interface FlowEdge {
  /** Always the skill node — the graph is a star, not a chain. */
  source: string;
  target: string;
  value: number;
}

export interface SkillFlowResponse {
  skill_name: string;
  nodes: FlowNode[];
  edges: FlowEdge[];
  /** Distinct result-span turns. Reads LOWER than the Invocations stat tile,
   *  which uses max-across-sources; see the backend service docstring. */
  turns: number;
  approximate: boolean;
  /** True when the upstream query hit its row limit — the graph is partial. */
  truncated: boolean;
}


export interface RepoSummary {
  repo: string;
  sessions: number;
  users: number;
  reads: number;
  edits: number;
}

export interface ReposResponse {
  repos: RepoSummary[];
}


export interface RepoDetailSummary {
  commits: number;
  prs_created: number;
  loc_added: number;
  loc_removed: number;
  sessions: number;
  contributors: number;
  cost_usd: number;
}

export interface RepoContributor {
  user_email: string;
  commits: number;
  prs_created: number;
  loc_added: number;
  loc_removed: number;
  sessions: number;
  reads: number;
  edits: number;
  cost_usd: number;
  /** ISO date of the latest rollup row for this contributor, or null. */
  last_active: string | null;
}

export interface RepoDailyPoint {
  date: string;
  commits: number;
  loc_added: number;
  loc_removed: number;
}

export interface RepoRecentSession {
  session_id: string;
  user_email: string;
  /** Naive-UTC ISO timestamp or null. */
  started_at: string | null;
  cost_usd: number;
  prompts: number;
}

export interface RepoDetailResponse {
  summary: RepoDetailSummary;
  /** Sorted commits desc, email asc by the backend. */
  contributors: RepoContributor[];
  daily: RepoDailyPoint[];
  /** Newest first, max 20. */
  recent_sessions: RepoRecentSession[];
}


export interface ContextFileRow {
  file_path: string;
  /**
   * `backend/app/models.py` `DailyContextStats.memory_type`: free-form
   * `String(40)` column, defaults to `""` — not a fixed enum. The mockups show
   * "User"/"Project"/"Managed" values but the backend does not constrain to
   * that set; treat `""` as "unknown" and render whatever value is present.
   */
  memory_type: string;
  sessions_loaded: number;
}

export interface ContextResponse {
  files: ContextFileRow[];
  /** All files in range; `files` holds only the most loaded ones. */
  total: number;
}


export interface ImpactTotals {
  loc_added: number;
  loc_removed: number;
  commits: number;
  prs: number;
}

export interface ImpactDailyPoint {
  date: string;
  loc_added: number;
  loc_removed: number;
  commits: number;
  prs: number;
}

export interface ImpactUserRow {
  user_email: string;
  loc_added: number;
  commits: number;
  prs: number;
  active_user_seconds: number;
  /** 0–1 fraction (`round(accepts/(accepts+rejects), 4)` in `backend/app/api/analytics.py` `impact`), NOT 0–100 — format with `fmtPct`. */
  accept_rate: number;
}

export interface ImpactResponse {
  totals: ImpactTotals;
  daily: ImpactDailyPoint[];
  users: ImpactUserRow[];
}


export interface McpServerRow {
  server_name: string;
  /** `backend/app/api/analytics.py` `mcp`: raw pass-through of the most-used non-empty
   * `transport` value across the server's days, or `""` if none had one — not a fixed enum. */
  transport: string;
  connections: number;
  failures: number;
  disconnects: number;
  /** 0–1 fraction (`round(failures/total, 4)` in `backend/app/api/analytics.py` `mcp`), NOT 0–100 — format with `fmtPct`. */
  failure_rate: number;
  avg_connect_ms: number;
}

export interface McpResponse {
  servers: McpServerRow[];
}


export interface McpDetailSummary {
  connections: number;
  failures: number;
  users: number;
}

export interface McpServerUserRow {
  user_email: string;
  connections: number;
  failures: number;
  /** 0-1 fraction (round(failures/total, 4) on the backend), NOT 0-100 — format with `fmtPct`. */
  failure_rate: number;
  /** ISO date (not a timestamp) — the max rollup `date` for this user/server in range. */
  last_active: string | null;
}

export interface McpDetailResponse {
  server_name: string;
  summary: McpDetailSummary;
  /** Sorted by connections + failures desc by the backend. */
  users: McpServerUserRow[];
}


export interface SeatAdoptionSummary {
  total_seats: number;
  active_seats: number;
  inactive_seats: number;
  /** 0–1 fraction (`round(active_seats/total, 4)` in `backend/app/api/seats.py` `adoption`), NOT 0–100 — format with `fmtPct`. */
  adoption_rate: number;
  /** Active seats using ONLY the Claude Code CLI. */
  active_cli_only: number;

  active_desktop_only: number;
  /** Active seats using both clients. */
  active_both: number;
  /** Never redacted — a headcount, not money. Active-status seats priced at the "premium" tier. */
  premium_seats: number;
  /** Never redacted. Active-status seats priced at the "standard" tier. */
  standard_seats: number;
  /**
   * Never redacted. Active-status seats whose `seat_tier` didn't match a
   * known price bucket (unrecognized/blank CSV cell) — priced at $0 but kept
   * visible here rather than silently vanishing from every tier bucket.
   */
  unassigned_seats: number;
  /**
   * `backend/app/services/seats.py` `seat_adoption`: monthly list price ×
   * seat count (`SEAT_PRICE_USD` per tier), summed over active-status seats —
   * NOT spend over the selected date range. Nulled for non-admin viewers by
   * `CostRedactionMiddleware` (matches `SeatMember.cost_usd`/`TopModel.cost_usd`'s
   * convention: typed `number`, never `number | null`, because the middleware
   * substitutes `null` for the whole key at the HTTP layer before this type's
   * consumers ever see it — non-admin code paths must not read this field).
   */
  seat_cost_usd: number;
  /** Same redaction/typing convention as `seat_cost_usd`. Premium seats' contribution alone. */
  premium_cost_usd: number;
  /** Same redaction/typing convention as `seat_cost_usd`. Standard seats' contribution alone. */
  standard_cost_usd: number;
  /**
   * Same redaction/typing convention as `seat_cost_usd`. Monthly list price
   * of active-status seats with `source === "none"` (used neither client in
   * range) — wasted spend, not a rate.
   */
  idle_seat_cost_usd: number;
  /**
   * Same redaction/typing convention as `seat_cost_usd`. The INVOICE figure:
   * priced per (person, team) seat at each team's own tier, so someone
   * Premium on two plans counts twice. `seat_cost_usd` bills each person
   * once at their highest tier because it must match the person-level
   * population `total_seats` counts; this one does not, and is the number to
   * reconcile against the vendor bill.
   */
  billed_cost_usd: number;
  /**
   * Same redaction/typing convention as `seat_cost_usd`.
   * `billed_cost_usd - seat_cost_usd`: what multi-team seat overlap adds.
   * $0 when nobody is on more than one plan.
   */
  multi_team_cost_usd: number;
}

export interface SeatMember {
  email: string;
  /** `OrgMember.name` (`backend/app/models.py`) defaults to `""`, never null. */
  name: string;
  /**
   * `backend/app/seats/parser.py` `canonical()`: raw lowercased CSV value,
   * e.g. "premium"/"standard" — free-form, not a fixed enum. For a member on
   * multiple team plans (see `teams` below), this is the HIGHEST tier across
   * all their teams (`backend/app/seats/teams.py` `highest_tier`:
   * premium > standard > unassigned), not just their most-recently-uploaded
   * team's tier.
   */
  seat_tier: string;
  /** Same as `seat_tier`: raw lowercased CSV value (e.g. "active"/"inactive") — free-form, not a fixed enum. */
  status: string;
  /**
   * A single representative org name, kept for backward compatibility (this
   * field predates multi-team support). For a member on multiple teams this
   * is only ONE of their `teams` (their highest-tier team) — use `teams` for
   * the complete list.
   */
  org_name: string;
  /** CLI-only session count. NOT blended with Desktop — Cowork has no
   *  comparable session figure (see `desktop_requests` below). */
  sessions: number;

  cost_usd: number;
  last_active: string | null;
  /** CLI spend alone. `cost_usd` is the SUM of this and `desktop_cost_usd`. */
  cli_cost_usd: number;
  /** Claude Desktop (Cowork) spend alone. */
  desktop_cost_usd: number;
  /**
   * Desktop API requests in range. This — not any session figure — is the
   * Desktop activity signal: `daily_cowork_user_stats` has no `sessions`
   * column, only `session_ids_seen`, which double-counts a session spanning
   * midnight and is not comparable to `sessions` above.
   */
  desktop_requests: number;
  /** Which client(s) this member used in range. */
  source: "cli" | "desktop" | "both" | "none";
  /**
   * `backend/app/services/seats.py` `seat_adoption`, derived at read time
   * from `MemberSnapshot` (`backend/app/seats/teams.py` `all_current_teams`):
   * every org_name this member currently belongs to (latest upload per org),
   * sorted. Length 1 for the common single-team case; can be empty (`[]`)
   * for an `OrgMember` row with no backing snapshot at all, or one that was
   * removed from every team it used to be on.
   */
  teams: string[];
  /** `teams.length` — provided directly so callers don't need to recompute it. */
  team_count: number;
}

/** One team's contribution to a past-month roster (`roster_sources`). */
export interface SeatRosterSource {
  org_name: string;
  /** Naive-UTC ISO timestamp of the upload this team's roster came from. */
  uploaded_at: string;
}

export interface SeatAdoptionResponse {
  summary: SeatAdoptionSummary;
  members: SeatMember[];
  /**
   * `backend/app/api/seats.py` `adoption`: naive-UTC ISO datetime of the
   * cutoff (1st of the following month, 00:00) used to compute a PAST
   * `?month=` view's roster and activity. `null` for the live roster (no
   * `month` param, or the current month) — there is no fixed cutoff there.
   */
  roster_as_of: string | null;
  /**
   * For a past `?month=`, which upload each team's roster came from — one
   * entry per team, naive-UTC ISO `uploaded_at`. An empty array means no
   * team had been uploaded yet as of that month (a genuinely empty roster,
   * not "not computed"). `null` for the live roster (no `month`, or the
   * current month).
   */
  roster_sources: SeatRosterSource[] | null;
}

export interface MultiSeatSeat {
  org_id: string;
  team_name: string | null;
  role: "main" | "second";
  seat_tier: string | null;
  cost_30d: number;
  tokens_30d: number;
  share_pct: number | null;
  last_used: string | null;
  limit_hits_30d: number;
  switches_in_30d: number;
  limit_switches_in_30d: number;
  desktop_only: boolean;
  verdict:
    "remove_never_used" | "remove_idle" | "remove_low_use" | "keep" | null;
  reason: string;
  is_new: boolean;
}

export interface MultiSeatPerson {
  email: string;
  status: "inactive_all_seats" | "multi_seat" | "mapping_pending";
  seats: MultiSeatSeat[];
}

export interface MultiSeatResponse {
  as_of: string;
  data_through: string | null;
  history_days: number;
  idle_days: number;
  low_share_pct: number;
  summary: { people: number; removable: number; recoverable_usd_month: number };
  mapping_pending: boolean;
  unmapped_teams: string[];
  people: MultiSeatPerson[];
}

export interface MultiSeatTimeline {
  email: string;
  as_of: string;
  orgs: {
    org_id: string;
    team_name: string | null;
    daily: { date: string; cost_usd: number }[];
  }[];
  switches: {
    ts: string;
    from_org: string;
    to_org: string;
    limit_driven: boolean;
    limit_kind: string | null;
  }[];
}


/** Org names already uploaded, offered by the upload dialog's picker. */
export interface SeatsOrgsResponse {
  orgs: string[];
}

export interface SeatsUploadPreviewResponse {
  preview: true;
  rows: number;
  /** Raw, canonicalized CSV parser output from `parse_members_csv`, not adoption rows. */
  sample: SeatsUploadPreviewRow[];
}

/** `backend/app/seats/parser.py` emits these five fields while previewing a CSV. */
export interface SeatsUploadPreviewRow {
  name: string;
  email: string;
  role: string;
  status: string;
  seat_tier: string;
}

export interface SeatsUploadResultResponse {
  upload_id: string;
  members: number;
  new: number;
  updated: number;
}

export type SeatsUploadResponse =
  SeatsUploadPreviewResponse | SeatsUploadResultResponse;


/** The only windows the console exports exist for — the API 422s anything else. */
export type ExtraUsageWindow = 30 | 60 | 90;

export interface ExtraUsageMember {
  email: string;
  name: string;
  /** Canonical lowercase from the parser (e.g. "user") — free-form, not an enum. */
  role: string;
  /** Canonical lowercase, e.g. "premium"/"standard" — free-form, not an enum. */
  seat_tier: string;
  /** The team plan whose shared budget this row's spend drew from. A person
   *  on multiple team plans appears once PER TEAM (unlike SeatMember). */
  org_name: string;
  /** ISO date or null (member never active in the window). */
  last_active: string | null;
  days_active: number;
  chats: number;
  messages: number;
  projects_created: number;
  projects_used: number;
  pull_requests: number;
  code_sessions: number;
  file_edits: number;
  cowork_sessions: number;
  cowork_messages: number;
  artifacts_created: number;
  /** "Estimated Spend (USD)" from the export — the extra-usage overage. */
  spend_usd: number;
  /** Rollup (DailyUserStats) cost over the SAME dates the CSV covers —
   *  `uploaded_at − window_days → uploaded_at`, not a trailing window from
   *  today. `null` means the user has no telemetry in that range at all,
   *  which is NOT the same as having spent $0 — render it as an em dash.
   *  A person on several team plans carries their full cost on every one of
   *  their rows (cost is keyed by email, not team), so these values must
   *  never be summed into a fleet-wide total. */
  api_cost_usd: number | null;
  /** `spend_usd + (api_cost_usd ?? 0)`. Per-row only — see api_cost_usd. */
  total_cost_usd: number;
}

export interface ExtraUsageTeam {
  org_name: string;
  /** Naive-UTC ISO timestamp of the latest committed upload for this team+window. */
  uploaded_at: string;
  row_count: number;
  /** The date range `api_cost_usd` was summed over for this team's rows,
   *  derived from its own `uploaded_at`. Surfaced so the UI can state the
   *  real dates rather than implying the window is "the last 30 days". */
  cost_window: { since: string; until: string };
  /** The team's whole extra spend, independent of the org filter. Summing
   *  these is safe: spend is per team plan (unlike api_cost_usd). */
  spend_usd: number;
  spenders: number;
}

/** A team in a calendar-month report. */
export interface ExtraUsageMonthTeam extends ExtraUsageTeam {
  /** ISO date: the last day the month's export reaches. */
  data_until: string;
  /** Fetched after the month ended. An export taken ON the last day misses
   *  the rest of that day, so the month is not final yet. */
  complete: boolean;
  /** claude.ai's own month-to-date budget total for the team, from the last
   *  budget snapshot in the month — the cross-check for `spend_usd`. */
  budget_used_usd: number | null;
  budget_as_of: string | null;
}

export interface ExtraUsageSummary {
  total_spend_usd: number;
  /** Members with spend_usd > 0. */
  spenders: number;
  members: number;
  premium_spend_usd: number;
  standard_spend_usd: number;
  top_spender: { email: string; name: string; spend_usd: number } | null;
}

export interface ExtraUsageResponse {
  summary: ExtraUsageSummary;
  /** ALL teams with data for this window — not narrowed by the org filter. */
  teams: ExtraUsageTeam[];
  members: ExtraUsageMember[];
}

/** `YYYY-MM`. */
export type ExtraUsageMonth = string;

/** Either a 30/60/90-day window or one calendar month. */
export type ExtraUsagePeriod = ExtraUsageWindow | ExtraUsageMonth;

export interface ExtraUsageMonthResponse extends ExtraUsageResponse {
  month: ExtraUsageMonth;
  /** The month is still running. */
  is_partial: boolean;
  teams: ExtraUsageMonthTeam[];
}

export interface ExtraUsageMonthsResponse {
  months: {
    month: ExtraUsageMonth;
    is_partial: boolean;
    total_spend_usd: number;
    teams: Pick<
      ExtraUsageMonthTeam,
      | "org_name"
      | "spend_usd"
      | "spenders"
      | "data_until"
      | "complete"
      | "budget_used_usd"
      | "budget_as_of"
    >[];
  }[];
}


/** Team names already uploaded, offered by the Extra Usage upload picker. */
export interface ExtraUsageOrgsResponse {
  orgs: string[];
}

export interface ExtraUsageUploadPreviewResponse {
  preview: true;
  rows: number;
  total_spend_usd: number;
  /** Parser output (backend row dicts), capped at 5. */
  sample: Pick<
    ExtraUsageMember,
    "email" | "name" | "seat_tier" | "last_active" | "spend_usd"
  >[];
}

export interface ExtraUsageUploadResultResponse {
  upload_id: number;
  rows: number;
  org_name: string;
  window_days: number;
}

export type ExtraUsageUploadResponse =
  ExtraUsageUploadPreviewResponse | ExtraUsageUploadResultResponse;


export interface CoworkOverviewTotals {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  requests: number;
  users: number;
}

export interface CoworkOverviewDailyPoint {
  cost_usd: number;
  date: string;
  requests: number;
}

export interface CoworkOverviewResponse {
  totals: CoworkOverviewTotals;
  daily: CoworkOverviewDailyPoint[];
}

export interface CoworkUserRow {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  prompts: number;
  requests: number;
  /**
   * Distinct session ids seen for this user in the range. Cowork emits no
   * session.start/session.stop events, so this is a per-day distinct count
   * derived at query time — a single session spanning midnight is counted
   * once per day it touches, i.e. double-counted. NOT comparable to the
   * CLI's `sessions` figure; do not label this plain "Sessions" in the UI.
   */
  session_ids_seen: number;
  tool_calls: number;
  user_email: string;
}

export interface CoworkModelRow {
  cost_usd: number;
  model: string;
  requests: number;
}

export interface CoworkToolRow {
  accept_rate: number;
  accepted: number;
  decisions: number;
  failures: number;
  rejected: number;
  results: number;
  success_rate: number;
  successes: number;
  tool_name: string;
}

export interface CoworkHookRow {
  avg_duration_ms: number;
  blocking_errors: number;
  cancelled: number;
  executions: number;
  failure_rate: number;
  hook_event: string;
  hook_name: string;
  /** True when the hook came from the org's managed config. */
  managed_only: boolean;
  non_blocking_errors: number;
  successes: number;
}

export interface CoworkPluginRow {
  enabled_via: string;
  has_hooks: boolean;
  has_mcp: boolean;
  loads: number;
  plugin_name: string;
  plugin_scope: string;
  /**
   * Peak daily distinct users for this plugin over the range: the backend
   * takes max() of each day's per-plugin distinct-user count, not a sum or a
   * distinct count across the whole range. A user active every day counts
   * the same as one active on only the busiest day. NOT a distinct-users-
   * in-range total; do not label this plain "Users" in the UI.
   */
  users: number;
}

export interface CoworkMcpServerRow {
  avg_ms: number;
  connections: number;
  /** Distinct disconnect events observed for this server — a third status
   *  value alongside `connections`/`failures` (added after live Coralogix
   *  data showed it). */
  disconnects: number;
  failure_rate: number;
  failures: number;
  server_name: string;
}

export interface CoworkMcpToolRow {
  calls: number;
  cost_usd: number;
  server_name: string;
  tool_name: string;
}

export interface CoworkMcpResponse {
  servers: CoworkMcpServerRow[];
  tools: CoworkMcpToolRow[];
}


export interface ModelMixRow {
  user_email: string;
  primary_family: string;
  /** 0.0-1.0 fraction of this user's requests on `primary_family` -- format with `Math.round(x * 100)`, not `fmtPct`'s 0-1 assumption mismatch. */
  primary_share: number;
  requests: number;
  families: Record<string, number>;
  versions: Record<string, number>;
  stale_requests: number;
  /**
   * `backend/app/api/model_usage.py` `model_mix`: `null`, not `0.0`, when this
   * user has no `daily_user_model_consistency` rows yet -- that table is
   * populated only by the nightly rollup CronJob or an explicit backfill, so
   * "no rows" means "not measured yet", never "0% consistent". Render `null`
   * distinctly (e.g. omit the line) rather than as a zero percentage.
   */
  consistency: {
    sessions: number;
    single_model_sessions: number;
    consistency: number;
    dominant_family: string;
  } | null;
}

export interface ModelMixResponse {
  users: ModelMixRow[];
}


export interface UserModelDailyPoint {
  date: string;
  families: Record<string, number>;
  total: number;
}

export interface UserModelsResponse {
  daily: UserModelDailyPoint[];
  sessions: {
    families: Record<string, number>;
    sessions: number;
    unknown_sessions: number;
  };
}


export type FindingSeverity = "high" | "medium" | "low";
export type FindingCategory = "skills" | "mcp" | "cost" | "adoption";

export interface FindingEntity {
  type: "skill" | "user" | "seat" | "mcp_server" | "session" | "hook" | "fleet";
  /** Empty string for fleet-level findings. */
  key: string;
}

export interface Finding {
  /** Stable slug: `<rule>` or `<rule>:<entity key>`. */
  id: string;
  rule: string;
  category: FindingCategory;
  severity: FindingSeverity;
  title: string;
  detail: string;
  /** Rule-specific numbers (counts, rates, dollar amounts). */
  evidence: Record<string, unknown>;
  entity: FindingEntity;
}

export interface FindingsSummary {
  high: number;
  medium: number;
  low: number;
}

export interface FindingsResponse {
  /** Ranked high → medium → low (backend sorts; do not re-sort). */
  findings: Finding[];
  summary: FindingsSummary;
}

export interface MeResponse {
  email: string | null;
  is_admin: boolean;
  is_security: boolean;
  demo: boolean;
}


export interface Group {
  name: string;
  /** Active SCIM member count — the "18" half of the matched-count honesty
   * label; deliberately NOT the seat-holder/telemetry intersection. */
  member_count: number;
}

export interface GroupsResponse {
  groups: Group[];
}


export interface PullRequestModel {
  model: string;
  requests: number;
  /** Null for non-admin viewers (server-side redaction). */
  cost_usd: number | null;
}

export interface PullRequestRow {
  pr_url: string;
  /** `owner/name`, in the spelling the PR's sessions use when one matches (repo pages key on it). */
  repo: string;
  number: number;
  /** Empty when `gh` failed on the laptop — render `prLabel(row)`. */
  title: string;
  head_branch: string;
  base_branch: string;
  /** Naive-UTC ISO string. */
  created_at: string;
  user_email: string;
  github_login: string;
  /** Count of sessions behind the PR (the detail endpoint returns a list). */
  sessions: number;
  /** Null for non-admin viewers (server-side redaction). */
  cost_usd: number | null;
  input_tokens: number;
  output_tokens: number;
  prompts: number;
  tool_calls: number;
  active_user_seconds: number;
  active_cli_seconds: number;
  /** Earliest `started_at` of the sessions behind the PR; naive-UTC ISO, null when none. */
  first_session_at: string | null;
  /** Latest `started_at` of the sessions behind the PR; naive-UTC ISO, null when none. */
  last_session_at: string | null;
  /** Ordered by requests desc — never by cost, so non-admins can't infer it. */
  models: PullRequestModel[];
  /** Upper-case Jira keys found in the title and head branch; empty when none. */
  ticket_keys: string[];
}

export interface PullRequestsSummary {
  prs: number;
  sessions: number;
  /** Cost of the DISTINCT sessions behind the PRs (not the sum of PR costs). */
  cost_usd: number | null;
  median_cost_usd: number | null;
}

export interface PullRequestsResponse {
  pull_requests: PullRequestRow[];
  summary: PullRequestsSummary;
  /** Absent for non-admins (the key is removed server-side). */
  top_by_cost?: PullRequestRow[];
  /** Earliest `pr.created` span seen; null when tracking hasn't started. */
  tracking_since: string | null;
}

export interface PullRequestSession {
  session_id: string;
  started_at: string | null;
  ended_at: string | null;
  model: string | null;
  /** Null for non-admin viewers (server-side redaction). */
  cost_usd: number | null;
  prompts: number;
  tool_calls: number;
  api_errors: number;
  active_user_seconds: number;
  active_cli_seconds: number;
  /** How many OTHER PRs this session also backs. */
  shared_with: number;
}

export type PullRequestDetailResponse = Omit<PullRequestRow, "sessions"> & {
  sessions: PullRequestSession[];
};


export interface TicketRow {
  key: string;
  title: string;
  pr_count: number;
  session_count: number;
  people: string[];
  repos: string[];
  cost_usd: number | null;
  input_tokens: number;
  output_tokens: number;
  prompts: number;
  active_user_seconds: number;
  active_cli_seconds: number;
  /** Naive-UTC ISO string; null when unknown. */
  last_activity_at: string | null;
}

export interface TicketsSummary {
  tickets: number;
  sessions: number;
  pr_count: number;
  cost_usd: number | null;
  median_cost_usd: number | null;
  sessions_in_range: number;
  sessions_without_ticket: number;
}

export interface TicketsResponse {
  tickets: TicketRow[];
  summary: TicketsSummary;
}

export interface TicketModel {
  model: string;
  requests: number;
  cost_usd: number | null;
}

export interface TicketPullRequest {
  pr_url: string;
  repo: string;
  number: number;
  title: string;
  head_branch: string;
  created_at: string;
  user_email: string;
  session_count: number;
  cost_usd: number | null;
}

export interface TicketSession {
  session_id: string;
  user_email: string;
  repo: string;
  branch: string;
  started_at: string | null;
  ended_at: string | null;
  model: string | null;
  cost_usd: number | null;
  prompts: number;
  tool_calls: number;
  api_errors: number;
  active_user_seconds: number;
  active_cli_seconds: number;
  /** URLs of the ticket's PRs this session backs. */
  pr_urls: string[];
}

export interface TicketDetailResponse {
  key: string;
  title: string;
  /** Null when the server has no Jira base URL configured. */
  jira_url: string | null;
  repos: string[];
  people: string[];
  first_session_at: string | null;
  last_activity_at: string | null;
  pr_count: number;
  /** Distinct sessions behind the ticket, each counted once. */
  session_count: number;
  /** Sessions in total; `sessions` below is capped at 500. */
  sessions_total: number;
  cost_usd: number | null;
  input_tokens: number;
  output_tokens: number;
  prompts: number;
  tool_calls: number;
  api_errors: number;
  active_user_seconds: number;
  active_cli_seconds: number;
  /** Sum of the PR pages' costs; exceeds `cost_usd` when sessions are shared. */
  pr_page_cost_sum_usd: number | null;
  /** Sessions behind more than one of the ticket's PRs. */
  shared_session_count: number;
  models: TicketModel[];
  pull_requests: TicketPullRequest[];
  sessions: TicketSession[];
}


export interface SecurityInventoryRow {
  email: string;
  mcp_servers: number;
  tools: number;
  families: Record<string, number>;
  watchlist_calls: number;
  other_calls: number;
  prod_hint_calls: number;
  rejects: number;
  hook_blocks: number;
}

export interface SecurityInventoryResponse {
  families: string[];
  users: SecurityInventoryRow[];
}

export interface SecurityUserDetail {
  email: string;
  mcp_servers: {
    server_name: string;
    client: string;
    connections: number;
    failures: number;
  }[];
  tools: {
    tool_name: string;
    mcp_server_name: string;
    client: string;
    calls: number;
    failures: number;
    accepts: number;
    rejects: number;
  }[];
  families: {
    family: string;
    calls: number;
    prod_hint_calls: number;
    sessions: number;
  }[];
  hooks: {
    hook_name: string;
    managed_only: boolean;
    executions: number;
    blocking_errors: number;
  }[];
  rejects: number;
  hook_blocks: number;
}

export interface SecurityIdentityResponse {
  holds_seat: {
    email: string;
    deactivated_at: string | null;
    teams: string[];
  }[];
  still_active: {
    email: string;
    deactivated_at: string;
    first_after: string;
    last_after: string;
  }[];
  untracked: { email: string; last_activity: string }[];
  stale_rosters: { org_name: string; uploaded_at: string }[];
}

export type SecuritySeverity = "high" | "medium" | "low";
export type SecurityAreaKey =
  "identity" | "commands" | "mcp" | "external_code" | "coverage";

export interface SecurityFinding {
  id: string;
  rule: string;
  area: "identity" | "commands" | "mcp";
  severity: SecuritySeverity;
  title: string;
  detail: string;
  evidence: Record<string, unknown>;
  entity_type: string;
  entity_key: string;
}

export interface SecurityArea {
  key: SecurityAreaKey;
  count: number;
  severity: SecuritySeverity | null;
  stats: Record<string, number>;
}

export interface SecurityHeatmapCell {
  family: string;
  calls: number;
  users: number;
  outlier: boolean;
}

export interface SecurityHeatmapRow {
  team: string | null;
  members: number;
  cells: SecurityHeatmapCell[];
}

export interface SecurityHeatmap {
  families: string[];
  rows: SecurityHeatmapRow[];
}

export interface SecurityExternalCode {
  repos: number;
  prs: number;
  owners: {
    owner: string;
    repos: number;
    prs: number;
    people: number;
  }[];
  unknown_owner_repos: number;
}

export interface SecurityBoardResponse {
  window: {
    week_start: string;
    week_end: string;
    baseline_start: string;
    baseline_end: string;
    lookback_start: string;
    baseline_ok: boolean;
  } | null;
  areas: SecurityArea[];
  findings: SecurityFinding[];
  heatmap: SecurityHeatmap;
  external_code: SecurityExternalCode;
  notes: {
    org_list_updated_at: string | null;
    unknown_org_check: boolean;
    mcp_history_ok: boolean;
    baseline_ok: boolean;
    /** Week the command checks and heatmap cover; null when there is no command data. */
    command_window?: { week_start: string; week_end: string } | null;
  };
}


export type SubagentKind = "builtin" | "custom" | "plugin" | "unknown";
/** "exact": request carried claude.subagent.id. "estimated": time-window attribution. "mixed": both, within one aggregate. */
export type SubagentAttribution = "exact" | "estimated" | "mixed";

export interface SubagentTopModel {
  model: string;
  requests: number;
  cost_usd?: number | null;
  attribution: SubagentAttribution;
}

export interface SubagentKpis {
  launches: number;
  completed: number;
  active_users: number;
  /** 0-100 (NOT a 0-1 fraction), 1dp. */
  pct_of_active_users: number | null;
  sessions_with_subagents: number;
  avg_duration_s: number | null;
  /** 0-1 fraction. */
  estimated_share_of_requests: number | null;
  /** 0-1 fraction. */
  subagent_share_of_requests: number | null;
  model_mix_scope: "all_requests" | "sessions_with_subagents";
}

export interface SubagentTrendPoint {
  date: string;
  launches: number;
  completed?: number;
}

export interface SubagentTypeRow {
  type: string;
  kind: SubagentKind;
  launches: number;
  users: number;
  sessions: number;
  avg_duration_s: number | null;
  total_duration_s: number;
  top_models: SubagentTopModel[];
}

export interface SubagentUserRow {
  user_email: string;
  user_name: string;
  launches: number;
  distinct_types: number;
  top_type: string;
  sessions: number;
}

export interface SubagentRepoRow {
  /** "" = unknown repo. */
  repo: string;
  launches: number;
  users: number;
  sessions: number;
  top_type: string;
}

export interface SubagentModelMixRow {
  subagent_type: string;
  model: string;
  requests: number;
  cost_usd?: number | null;
  /** 0-1 share of requests over the rows. */
  share: number;
  attribution: "exact" | "estimated";
}

export interface SubagentsResponse {
  kpis: SubagentKpis;
  trend: SubagentTrendPoint[];
  by_type: SubagentTypeRow[];
  by_user: SubagentUserRow[];
  by_repo: SubagentRepoRow[];
  model_mix: SubagentModelMixRow[];
}

export interface SubagentTypeDetailResponse {
  type: string;
  kind: SubagentKind;
  kpis: {
    launches: number;
    completed: number;
    users: number;
    sessions: number;
    avg_duration_s: number | null;
    total_duration_s: number;
  };
  trend: Array<{ date: string; launches: number }>;
  users: Array<{
    user_email: string;
    user_name: string;
    launches: number;
    sessions: number;
    avg_duration_s: number | null;
  }>;
  repos: Array<{ repo: string; launches: number }>;
  models: SubagentTopModel[];
}

export interface SubagentUserDetailResponse {
  user_email: string;
  user_name: string;
  kpis: {
    launches: number;
    completed: number;
    sessions: number;
    distinct_types: number;
    avg_duration_s: number | null;
  };
  trend: Array<{ date: string; launches: number }>;
  types: Array<{
    type: string;
    kind: SubagentKind;
    launches: number;
    sessions: number;
    avg_duration_s: number | null;
  }>;
  repos: Array<{ repo: string; launches: number }>;
  models: Array<{
    subagent_type: string;
    model: string;
    requests: number;
    cost_usd?: number | null;
    attribution: SubagentAttribution;
  }>;
}

export interface NativeSignal {
  count: number;
  latest_at: string | null;
  measures: Record<string, number>;
}

export interface TelemetryCoverageResponse {
  receiver_enabled: boolean;
  custom_signals: string[];
  native: Record<"logs" | "metrics" | "traces", NativeSignal>;
}

export interface WorkspaceDiagnostics {
  workspace: { org: string; team: string };
  configured: { otlp: boolean; ingest: boolean; coralogix: boolean; retention_days: number };
  window_start: string;
  steps: { title: string; complete: boolean; action: string }[];
  operations: Omit<OperationsResponse, "budget">;
  signals: {
    signal: "logs" | "metrics" | "traces";
    status: "fresh" | "stale" | "missing";
    exports: number;
    accepted: number;
    rejected: number;
    malformed: number;
    unsupported: number;
    too_large: number;
    last_received_at: string | null;
    last_accepted_at: string | null;
    missing_fields: string[];
    issues: string[];
  }[];
}

export interface AutomationPreferences {
  source: "cli" | "logs" | "metrics";
  monthly_budget_usd: number;
  warning_percent: number;
  frequency: "daily" | "weekly";
  weekday_utc: number;
  hour_utc: number;
  alert_email: boolean;
  alert_slack: boolean;
  report_email: boolean;
  report_slack: boolean;
}

export interface AutomationSummary {
  preferences: AutomationPreferences;
  configured: { email: boolean; slack: boolean };
  deliveries: {
    kind: "warning" | "reached" | "daily" | "weekly";
    period: string;
    channel: "email" | "slack";
    status: "pending" | "sent" | "failed";
    created_at: string;
  }[];
}

export interface AutomationPreview {
  body: string;
  budget: {
    state: "off" | "unknown" | "normal" | "warning" | "reached";
    spent_usd: number | null;
    covered_days: number;
    expected_days: number;
    partial: boolean;
  };
}
