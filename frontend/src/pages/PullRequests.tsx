import { useEffect, useState } from "react";
import { PR_PAGE_SIZE, usePullRequests, usePullRequestSearch } from "../api/hooks";
import type { PullRequestsResponse } from "../api/types";
import { ClaudePrsCard } from "../components/ClaudePrsCard";
import { ClaudePrsImpactCard } from "../components/ClaudePrsImpactCard";
import { ClaudePrsQuery } from "../components/ClaudePrsQuery";
import { EmptyState } from "../components/ui/EmptyState";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

function filterRows(rows: PullRequestsResponse["pull_requests"], term: string) {
  return term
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
}

function SearchableList({ data, range }: {
  data: PullRequestsResponse;
  range: ReturnType<typeof useDateRange>;
}) {
  const [search, setSearch] = useState("");
  const term = search.trim().toLowerCase();
  const rows = data.pull_requests;
  const remote = import.meta.env.MODE !== "tour" && data.summary.prs > rows.length;
  const [offset, setOffset] = useState(0);
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    if (!remote) return;
    const timer = window.setTimeout(() => setDebounced(term), 250);
    return () => window.clearTimeout(timer);
  }, [remote, term]);

  function updateSearch(value: string) {
    setSearch(value);
    setOffset(0);
  }

  const ready = !term || term === debounced;
  const query = usePullRequestSearch(range, term, offset, remote && ready);
  const result = ready ? query.data : undefined;
  const matches = remote
    ? (result?.pull_requests ?? [])
    : filterRows(rows, term);
  const count = remote ? result?.total : matches.length;
  const failed = remote && ready && query.isError;
  return (
    <>
      <div className="flex flex-wrap items-center gap-3 text-[12.5px] text-muted">
        <input
          type="search"
          aria-label="Search pull requests"
          placeholder="Search pull requests"
          maxLength={300}
          value={search}
          onChange={(event) => updateSearch(event.target.value)}
          className="w-full rounded-lg border border-hairline bg-card px-3 py-2 text-primary placeholder:text-faint sm:w-72"
        />
        <button
          type="button"
          disabled={!search}
          onClick={() => updateSearch("")}
          className="text-accent disabled:text-faint"
        >
          Clear search
        </button>
        <span role="status" className="tabular-nums">
          {failed
            ? "Couldn’t load pull requests."
            : count === undefined
              ? "Searching…"
              : `${count} of ${remote ? data.summary.prs : rows.length} pull requests`}
        </span>
        {failed && (
          <button type="button" className="text-accent" onClick={() => query.refetch()}>
            Retry
          </button>
        )}
        {remote && (offset > 0 || (count !== undefined && count > PR_PAGE_SIZE)) && (
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset(offset - PR_PAGE_SIZE)}
              className="text-accent disabled:text-faint"
            >
              Previous results
            </button>
            {!failed && count !== undefined && (
              <>
                {offset + 1}–{offset + matches.length} of {count}
                <button
                  type="button"
                  disabled={offset + PR_PAGE_SIZE >= count}
                  onClick={() => setOffset(offset + PR_PAGE_SIZE)}
                  className="text-accent disabled:text-faint"
                >
                  Next results
                </button>
                <span>Column sorting applies to this page.</span>
              </>
            )}
          </div>
        )}
      </div>
      {failed || count === undefined ? null : matches.length ? (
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
  const range = useDateRange();
  const prs = usePullRequests(range);
  return (
    <ClaudePrsQuery query={prs}>
      {(data) => (
        <div className="grid min-w-0 grid-cols-1 gap-5">
          <ClaudePrsImpactCard data={data} />
          {data.tracking_since !== null && data.pull_requests.length > 0 && (
            <SearchableList key={`${range.from}/${range.to}`} data={data} range={range} />
          )}
        </div>
      )}
    </ClaudePrsQuery>
  );
}
