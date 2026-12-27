import { useState } from "react";
import { usePullRequests } from "../api/hooks";
import type { PullRequestsResponse } from "../api/types";
import { ClaudePrsCard } from "../components/ClaudePrsCard";
import { ClaudePrsImpactCard } from "../components/ClaudePrsImpactCard";
import { ClaudePrsQuery } from "../components/ClaudePrsQuery";
import { EmptyState } from "../components/ui/EmptyState";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

function SearchableList({ data }: { data: PullRequestsResponse }) {
  const [search, setSearch] = useState("");
  const term = search.trim().toLowerCase();
  const rows = data.pull_requests;
  const matches = term
    ? rows.filter((row) =>
        [
          row.title,
          `#${row.number}`,
          row.repo,
          row.user_email,
          row.github_login,
          ...row.ticket_keys,
        ].some((field) => field.toLowerCase().includes(term)),
      )
    : rows;

  return (
    <>
      <div className="flex flex-wrap items-center gap-3 text-[12.5px] text-muted">
        <input
          type="search"
          aria-label="Search pull requests"
          placeholder="Search pull requests"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="w-full rounded-lg border border-hairline bg-card px-3 py-2 text-primary placeholder:text-faint sm:w-72"
        />
        <button
          type="button"
          disabled={!search}
          onClick={() => setSearch("")}
          className="text-accent disabled:text-faint"
        >
          Clear search
        </button>
        <span role="status" className="tabular-nums">
          {matches.length} of {rows.length} pull requests
        </span>
        {rows.length < data.summary.prs && (
          <p className="w-full">
            Search covers the latest {rows.length} of {data.summary.prs} pull requests.
            Narrow the date range to see older results.
          </p>
        )}
      </div>
      {matches.length ? (
        <ClaudePrsCard
          key={term}
          rows={matches}
          trackingSince={data.tracking_since}
          showAuthor
          showRepo
        />
      ) : (
        <EmptyState label="No matching pull requests." />
      )}
    </>
  );
}

export function PullRequests() {
  usePageTitle("Pull Requests");
  const prs = usePullRequests(useDateRange());
  return (
    <ClaudePrsQuery query={prs}>
      {(data) => (
        <div className="grid min-w-0 grid-cols-1 gap-5">
          <ClaudePrsImpactCard data={data} />
          {data.tracking_since !== null && data.pull_requests.length > 0 && (
            <SearchableList data={data} />
          )}
        </div>
      )}
    </ClaudePrsQuery>
  );
}
