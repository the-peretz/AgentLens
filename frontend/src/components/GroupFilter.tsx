import { useGroups } from "../api/hooks";
import { useGroupFilter } from "../lib/useGroupFilter";

export interface MatchedCount {
  /** SCIM group's active member count (`/api/groups`' `member_count`) — the "18". */
  members: number;
  /** Distinct users actually present in the group-filtered response — the "14". */
  withTelemetry: number;
  /**
   * True when `withTelemetry` was computed from a response capped below the
   * true total (e.g. Sessions' History tab hits `?limit=1000`, so a range
   * with more than 1000 sessions could hold distinct users beyond the ones
   * counted). When true, renders `withTelemetry` as a FLOOR ("14+"), never
   * as if it were the complete count -- an uncaptioned undercount here is
   * exactly the confidently-wrong number this label exists to prevent.
   */
  truncated?: boolean;
}

export interface GroupFilterProps {
  /**
   * Pass `null` while no group is selected, or the page's own data hasn't
   * resolved a matched count yet. When non-null, renders the honesty label
   * `{members} members · {withTelemetry} with telemetry` adjacent to the
   * control -- never as a tooltip, and never presenting `withTelemetry`
   * alone as if it were `members`.
   */
  matchedCount: MatchedCount | null;
}

/**
 * Group filter dropdown, mirroring `DateRangePicker`'s role as a
 * URL-search-param-backed control. Uses `useGroups()` (React Query) rather
 * than a raw fetch -- every hook in `hooks.ts` shares one cache entry for
 * `/api/groups` this way instead of one request per page that mounts this
 * component. "All groups" (`value=""`) REMOVES the `group` param rather
 * than setting it empty, matching the backend's `emails is None` vs
 * `emails == set()` distinction (deps.py `group_emails`).
 */
export function GroupFilter({ matchedCount }: GroupFilterProps) {
  const { group, setGroup } = useGroupFilter();
  const groups = useGroups();

  return (
    <div className="flex items-center gap-2">
      <select
        aria-label="Group filter"
        value={group ?? ""}
        onChange={(e) => setGroup(e.target.value || null)}
        className="rounded border border-hairline bg-card px-2 py-1.5 text-[12.5px] text-primary"
      >
        <option value="">All groups</option>
        {(groups.data?.groups ?? []).map((g) => (
          <option key={g.name} value={g.name}>
            {g.name} ({g.member_count})
          </option>
        ))}
      </select>
      {matchedCount && (
        <span className="text-[11.5px] text-muted">
          {matchedCount.members} members ·{" "}
          {matchedCount.truncated
            ? `${matchedCount.withTelemetry}+ with telemetry (showing first 1000 sessions)`
            : `${matchedCount.withTelemetry} with telemetry`}
        </span>
      )}
    </div>
  );
}
