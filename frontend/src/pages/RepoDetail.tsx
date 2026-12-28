import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation, useParams } from "react-router";
import { usePullRequests, useRepoDetail } from "../api/hooks";
import type { RepoContributor, RepoDetailResponse } from "../api/types";
import { ClaudePrsCard } from "../components/ClaudePrsCard";
import { ClaudePrsQuery } from "../components/ClaudePrsQuery";
import { Avatar } from "../components/ui/Avatar";
import { Bars } from "../components/charts/Bars";
import { Card } from "../components/ui/Card";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { ChartSkeleton } from "../components/ui/Skeletons";
import { StatTile } from "../components/ui/StatTile";
import { fmtRelative, fmtUsd, parseUtc } from "../lib/format";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

function displayEmailLocalPart(email: string): string {
  return email.split("@")[0] || email;
}

function numberCell(value: number) {
  return <span className="tabular-nums">{value.toLocaleString()}</span>;
}

function contributorColumns(): Column<RepoContributor>[] {
  return [
    {
      key: "user_email",
      header: "Member",
      width: "minmax(200px, 1.4fr)",
      exportValue: (c) => c.user_email,
      render: (c) => (
        <span className="flex min-w-0 items-center gap-2.5">
          <Avatar
            email={c.user_email}
            name={displayEmailLocalPart(c.user_email)}
          />
          <span className="flex min-w-0 flex-col">
            <span className="truncate font-medium text-primary">
              {displayEmailLocalPart(c.user_email)}
            </span>
            <span className="truncate font-mono text-[11px] text-faint">
              {c.user_email}
            </span>
          </span>
        </span>
      ),
    },
    {
      key: "commits",
      header: "Commits",
      width: "90px",
      align: "right",
      sortValue: (c) => c.commits,
      exportValue: (c) => c.commits,
      render: (c) => numberCell(c.commits),
    },
    {
      key: "prs_created",
      header: "PRs created",
      width: "100px",
      align: "right",
      sortValue: (c) => c.prs_created,
      exportValue: (c) => c.prs_created,
      render: (c) => numberCell(c.prs_created),
    },
    {
      key: "loc_added",
      header: "Lines added",
      width: "100px",
      align: "right",
      sortValue: (c) => c.loc_added,
      exportValue: (c) => c.loc_added,
      render: (c) => (
        <span className="tabular-nums text-success">
          +{c.loc_added.toLocaleString()}
        </span>
      ),
    },
    {
      key: "loc_removed",
      header: "Lines removed",
      width: "110px",
      align: "right",
      sortValue: (c) => c.loc_removed,
      exportValue: (c) => c.loc_removed,
      render: (c) => (
        <span className="tabular-nums text-danger">
          −{c.loc_removed.toLocaleString()}
        </span>
      ),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (c) => c.sessions,
      exportValue: (c) => c.sessions,
      render: (c) => numberCell(c.sessions),
    },
    {
      key: "edits",
      header: "Edits",
      width: "80px",
      align: "right",
      sortValue: (c) => c.edits,
      exportValue: (c) => c.edits,
      render: (c) => numberCell(c.edits),
    },
    {
      key: "reads",
      header: "Reads",
      width: "80px",
      align: "right",
      sortValue: (c) => c.reads,
      exportValue: (c) => c.reads,
      render: (c) => numberCell(c.reads),
    },
    {
      key: "cost_usd",
      header: "Cost",
      width: "90px",
      align: "right",
      sortValue: (c) => c.cost_usd,
      exportValue: (c) => c.cost_usd,
      render: (c) => (
        <span className="tabular-nums text-muted">{fmtUsd(c.cost_usd)}</span>
      ),
    },
    {
      key: "last_active",
      header: "Last active",
      width: "110px",
      align: "right",
      sortValue: (c) =>
        c.last_active ? parseUtc(c.last_active).getTime() : null,
      exportValue: (c) => c.last_active ?? "",
      render: (c) =>
        c.last_active ? (
          <span className="text-muted">{fmtRelative(c.last_active)}</span>
        ) : (
          <span className="text-faint">—</span>
        ),
    },
  ];
}

function DailyCommits({ data }: { data: RepoDetailResponse["daily"] }) {
  return (
    <figure
      aria-label="Daily commits chart"
      aria-describedby="daily-commits-description"
    >
      <p id="daily-commits-description" className="sr-only">
        Daily commits via Claude Code shown as bars.
      </p>
      <Bars
        data={data as unknown as Array<Record<string, unknown>>}
        dataKey="commits"
        fillOpacity={0.7}
        formatValue={(value) => value.toLocaleString()}
      />
      <ul className="sr-only" aria-label="Daily commit data">
        {data.map((point) => (
          <li key={point.date}>
            {point.date}: {point.commits.toLocaleString()} commits, +
            {point.loc_added.toLocaleString()}/−
            {point.loc_removed.toLocaleString()} lines
          </li>
        ))}
      </ul>
    </figure>
  );
}

export function RepoDetail() {
  const { repo = "" } = useParams();
  const location = useLocation();
  const range = useDateRange();
  const detail = useRepoDetail(repo, range);
  const pullRequests = usePullRequests(range, { repo });
  const { isAdmin } = useViewer();
  const { has } = useTelemetry();
  const showCost = isAdmin && has("session-billing");
  usePageTitle(repo || "Repo detail");

  if (detail.isLoading && !detail.data) return <ChartSkeleton height={320} />;
  if (!detail.data) return <ErrorState label="Couldn't load repo activity" />;
  const { summary, contributors, daily, recent_sessions } = detail.data;
  const empty =
    contributors.length === 0 &&
    daily.length === 0 &&
    recent_sessions.length === 0;

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-3.5">
      <Link
        to={{ pathname: "/repos", search: location.search }}
        className="inline-flex w-fit items-center gap-1 text-[12px] text-faint hover:text-accent"
      >
        ← Repos & Context
      </Link>

      {empty ? (
        <EmptyState label="No AI activity recorded for this repo in range" />
      ) : (
        <>
          <div
            className={[
              "grid grid-cols-2 gap-3 sm:grid-cols-3",
              showCost ? "xl:grid-cols-6" : "xl:grid-cols-5",
            ].join(" ")}
          >
            <StatTile
              label="Commits"
              value={summary.commits.toLocaleString()}
            />
            <StatTile
              label="PRs created"
              value={summary.prs_created.toLocaleString()}
              sub="via Claude Code"
            />
            <StatTile
              label="Lines added"
              value={`+${summary.loc_added.toLocaleString()}`}
            />
            <StatTile
              label="Lines removed"
              value={`−${summary.loc_removed.toLocaleString()}`}
            />
            <StatTile
              label="Contributors"
              value={summary.contributors.toLocaleString()}
              sub={`${summary.sessions.toLocaleString()} sessions`}
            />
            {showCost && (
              <StatTile label="Cost" value={fmtUsd(summary.cost_usd)} />
            )}
          </div>

          <Card
            title="Daily commits"
            actions={<span className="text-[11.5px] text-faint">in range</span>}
          >
            {daily.length === 0 ? (
              <EmptyState label="No daily activity in range" />
            ) : (
              <DailyCommits data={daily} />
            )}
          </Card>

          <section
            aria-label="Contributors"
            className="overflow-hidden rounded-card border border-hairline bg-card"
          >
            <div className="border-b border-hairline px-4 py-3">
              <h2 className="text-[13px] font-semibold text-primary">
                Contributors
              </h2>
              <p className="mt-1 text-[11.5px] text-faint">
                Claude Code–assisted activity only. "PRs created" counts PR
                creations via Claude Code, not open-PR status.
              </p>
            </div>
            <DataTable
              ariaLabel="Repo contributors"
              className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-2.5 [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
              columns={contributorColumns().filter(
                (c) => showCost || c.key !== "cost_usd",
              )}
              rows={contributors}
              defaultSort={{ key: "commits", direction: "desc" }}
              searchKeys={["user_email"]}
              searchLabel="Search contributors"
              exportName={`repo-contributors-${repo.replace(/\//g, "-")}`}
              pageSize={25}
              rowKey={(c) => c.user_email}
              emptyLabel="No contributors in range"
            />
          </section>

          {has("pull-requests") && <section
            aria-label="PRs Claude opened"
            className="overflow-hidden rounded-card border border-hairline bg-card"
          >
            <div className="border-b border-hairline px-4 py-3">
              <h2 className="text-[13px] font-semibold text-primary">
                PRs Claude opened
              </h2>
              <p className="mt-1 text-[11.5px] text-faint">
                PRs created through Claude Code in range. Each links to the
                sessions behind it.
              </p>
            </div>
            <ClaudePrsQuery query={pullRequests}>
              {(data) => (
                <ClaudePrsCard
                  rows={data.pull_requests}
                  trackingSince={data.tracking_since}
                  showAuthor
                  flush
                />
              )}
            </ClaudePrsQuery>
          </section>}

          {has("sessions") && <section
            aria-label="Recent sessions"
            className="overflow-hidden rounded-card border border-hairline bg-card"
          >
            <div className="border-b border-hairline px-4 py-3">
              <h2 className="text-[13px] font-semibold text-primary">
                Recent sessions
              </h2>
            </div>
            <div className="flex flex-col">
              {recent_sessions.map((s) => (
                <Link
                  key={s.session_id}
                  to={{
                    pathname: `/sessions/${encodeURIComponent(s.session_id)}`,
                    search: location.search,
                  }}
                  className="flex items-center gap-2.5 border-b border-hairline px-4 py-2 text-[12.5px] last:border-0 hover:bg-card-alt"
                >
                  <Avatar
                    email={s.user_email}
                    name={displayEmailLocalPart(s.user_email)}
                    size={22}
                  />
                  <span className="min-w-0 flex-1 truncate font-medium text-primary">
                    {displayEmailLocalPart(s.user_email)}
                  </span>
                  <span className="text-faint">
                    {s.started_at ? fmtRelative(s.started_at) : "—"}
                  </span>
                  {showCost && (
                    <span className="w-16 text-right tabular-nums text-muted">
                      {fmtUsd(s.cost_usd)}
                    </span>
                  )}
                </Link>
              ))}
              {recent_sessions.length === 0 && (
                <EmptyState label="No sessions in range" />
              )}
            </div>
          </section>}
        </>
      )}
    </div>
  );
}
