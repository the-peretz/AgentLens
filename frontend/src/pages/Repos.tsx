import { useMemo } from "react";
import { useTelemetry } from "../lib/telemetry";
import { Link, useLocation } from "react-router";
import { useContextFiles, useRepos } from "../api/hooks";
import type { ContextFileRow, RepoSummary } from "../api/types";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { BarInCell } from "../components/ui/BarInCell";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { TableSkeleton } from "../components/ui/Skeletons";
import { useDateRange } from "../lib/useDateRange";
import { usePageTitle } from "../lib/usePageHeader";

function formatNumber(value: number): string {
  return value.toLocaleString();
}

const MAX_PATH_DISPLAY_LENGTH = 48;

function middleClip(value: string, maxLength: number): string {
  if (value.length <= maxLength) return value;
  const headLength = Math.ceil((maxLength - 1) / 2);
  const tailLength = Math.floor((maxLength - 1) / 2);
  return `${value.slice(0, headLength)}…${value.slice(-tailLength)}`;
}

function pathSeparator(filePath: string): "/" | "\\" {
  const lastSlash = filePath.lastIndexOf("/");
  const lastBackslash = filePath.lastIndexOf("\\");
  return lastBackslash > lastSlash ? "\\" : "/";
}

/** Keeps a recognizable directory prefix and the filename instead of hiding the useful suffix. */
function middleTruncatePath(filePath: string): string {
  if (filePath.length <= MAX_PATH_DISPLAY_LENGTH) return filePath;

  const separator = pathSeparator(filePath);
  const segments = filePath.split(/[\\/]+/).filter(Boolean);
  if (segments.length < 2) return middleClip(filePath, MAX_PATH_DISPLAY_LENGTH);

  const prefixLength = segments.length >= 4 ? 2 : 1;
  const root = filePath.startsWith(separator) ? separator : "";
  const prefix = `${root}${segments.slice(0, prefixLength).join(separator)}`;
  const filename = segments.at(-1)!;
  const candidate = `${prefix}${separator}…${separator}${filename}`;
  if (
    candidate.length <= MAX_PATH_DISPLAY_LENGTH &&
    candidate.length < filePath.length
  )
    return candidate;

  const suffix = `${separator}${filename}`;
  const availablePrefixLength = MAX_PATH_DISPLAY_LENGTH - suffix.length - 1;
  if (availablePrefixLength > 0) {
    const firstDirectory =
      /^[A-Za-z]:$/.test(segments[0]!) && segments.length > 2
        ? segments.slice(0, 2).join(separator)
        : segments[0]!;
    const shortenedPrefix = `${root}${firstDirectory}`.slice(
      0,
      availablePrefixLength,
    );
    const shortenedCandidate = `${shortenedPrefix}…${suffix}`;
    if (shortenedCandidate.length < filePath.length) return shortenedCandidate;
  }

  return middleClip(
    filePath,
    Math.min(MAX_PATH_DISPLAY_LENGTH, filePath.length),
  );
}

function memoryTypeTone(memoryType: string): BadgeTone {
  switch (memoryType.toLowerCase()) {
    case "project":
      return "accent";
    case "user":
      return "success";
    case "managed":
      return "warning";
    default:
      return "neutral";
  }
}

function repoColumns(
  maxSessions: number,
  search: string,
): Column<RepoSummary>[] {
  return [
    {
      key: "repo",
      header: "Repository",
      width: "minmax(220px, 1.3fr)",
      render: (repo) => (
        <Link
          to={{
            pathname: `/repos/${encodeURIComponent(repo.repo)}`,
            search,
          }}
          className="truncate font-mono text-[11.5px] text-primary hover:text-accent"
          title={repo.repo}
        >
          {repo.repo}
        </Link>
      ),
    },
    {
      key: "sessions",
      header: "Sessions",
      width: "minmax(180px, 1fr)",
      sortValue: (repo) => repo.sessions,
      exportValue: (repo) => repo.sessions,
      render: (repo) => (
        <BarInCell
          fraction={maxSessions === 0 ? 0 : repo.sessions / maxSessions}
          label={formatNumber(repo.sessions)}
        />
      ),
    },
    {
      key: "users",
      header: "Users",
      width: "80px",
      align: "right",
      sortValue: (repo) => repo.users,
      exportValue: (repo) => repo.users,
      render: (repo) => (
        <span className="tabular-nums text-muted">
          {formatNumber(repo.users)}
        </span>
      ),
    },
    {
      key: "reads",
      header: "Reads",
      width: "90px",
      align: "right",
      sortValue: (repo) => repo.reads,
      exportValue: (repo) => repo.reads,
      render: (repo) => (
        <span className="tabular-nums text-muted">
          {formatNumber(repo.reads)}
        </span>
      ),
    },
    {
      key: "edits",
      header: "Edits",
      width: "90px",
      align: "right",
      sortValue: (repo) => repo.edits,
      exportValue: (repo) => repo.edits,
      render: (repo) => (
        <span className="tabular-nums text-muted">
          {formatNumber(repo.edits)}
        </span>
      ),
    },
  ];
}

const contextColumns: Column<ContextFileRow>[] = [
  {
    key: "file_path",
    header: "File path",
    width: "minmax(320px, 1.6fr)",
    exportValue: (file) => file.file_path,
    render: (file) => (
      <span
        aria-label={file.file_path}
        className="truncate font-mono text-[11.5px] text-muted"
        title={file.file_path}
      >
        {middleTruncatePath(file.file_path)}
      </span>
    ),
  },
  {
    key: "memory_type",
    header: "Memory type",
    width: "130px",
    exportValue: (file) => file.memory_type || "Unknown",
    render: (file) => (
      <Badge tone={memoryTypeTone(file.memory_type)}>
        {file.memory_type || "Unknown"}
      </Badge>
    ),
  },
  {
    key: "sessions_loaded",
    header: "Sessions loaded",
    width: "130px",
    align: "right",
    sortValue: (file) => file.sessions_loaded,
    exportValue: (file) => file.sessions_loaded,
    render: (file) => (
      <span className="tabular-nums font-medium text-primary">
        {formatNumber(file.sessions_loaded)}
      </span>
    ),
  },
];

function Section({
  label,
  sub,
  children,
  hideHeader,
}: {
  label: string;
  sub?: string;
  children: React.ReactNode;
  /** Suppresses this component's own header row — used when the populated
   * (success) DataTable renders the title itself via `toolbarLeading`, so
   * the title+sub only appears once (joined into the toolbar row), per
   * Repos.dc.html:47-55. Loading/error/empty branches still need the header
   * here, since they render no DataTable/toolbar to carry it. */
  hideHeader?: boolean;
}) {
  return (
    <section
      aria-label={label}
      className="overflow-hidden rounded-card border border-hairline bg-card"
    >
      {!hideHeader && (
        <div className="flex flex-col gap-0.5 border-b border-hairline px-4 py-3">
          <span className="text-[13px] font-semibold text-primary">
            {label}
          </span>
          {sub && <span className="text-[11.5px] text-faint">{sub}</span>}
        </div>
      )}
      {children}
    </section>
  );
}

/** Title node for the joined toolbar row (Repos.dc.html:47-55: title + flex:1 spacer + Export on ONE row) — matches the heading DataTable's toolbar would otherwise lack. */
function ToolbarTitle({ label }: { label: string }) {
  return (
    <span className="whitespace-nowrap text-[13px] font-semibold text-primary">
      {label}
    </span>
  );
}

function RefreshErrorNotice({ sectionLabel }: { sectionLabel: string }) {
  return (
    <div
      role="status"
      aria-label={`${sectionLabel} refresh status`}
      className="border-b border-warning-bg bg-warning-bg px-4 py-2 text-[12px] text-warning"
    >
      Couldn't refresh {sectionLabel.toLowerCase()}. Showing last loaded data.
    </div>
  );
}

export function Repos() {
  const location = useLocation();
  const range = useDateRange();
  const { has } = useTelemetry();
  const repos = useRepos(range);
  const context = useContextFiles(range);
  usePageTitle("Repos & Context");

  const maxSessions = useMemo(
    () =>
      Math.max(0, ...(repos.data?.repos.map((repo) => repo.sessions) ?? [])),
    [repos.data],
  );

  return (
    <div className="flex w-full max-w-[1300px] flex-col gap-4">
      {has("repos") && <Section
        label="Repositories"
        hideHeader={Boolean(repos.data) && repos.data!.repos.length > 0}
      >
        {repos.isError && repos.data && (
          <RefreshErrorNotice sectionLabel="Repositories" />
        )}
        {repos.isLoading && !repos.data ? (
          <div className="[&>div]:rounded-none [&>div]:border-0">
            <TableSkeleton rows={8} />
          </div>
        ) : repos.isError && !repos.data ? (
          <ErrorState label="Couldn't load repositories" />
        ) : !repos.data ? (
          <ErrorState label="Couldn't load repositories" />
        ) : repos.data.repos.length === 0 ? (
          <EmptyState label="No repositories in range" />
        ) : (
          <DataTable
            ariaLabel="Repositories"
            toolbarLeading={<ToolbarTitle label="Repositories" />}
            searchLabel="Search repositories"
            className="!gap-0 [&>div:first-child]:border-b [&>div:first-child]:border-hairline [&>div:first-child]:px-4 [&>div:first-child]:py-[13px] [&>div:last-child]:rounded-none [&>div:last-child]:border-0"
            columns={repoColumns(maxSessions, location.search)}
            rows={repos.data.repos}
            defaultSort={{ key: "sessions", direction: "desc" }}
            searchKeys={["repo"]}
            exportName="repositories"
            pageSize={25}
            rowKey={(repo) => repo.repo}
            emptyLabel="No repositories match your search"
          />
        )}
      </Section>}

      {has("context") && <Section
        label="Context files loaded fleet-wide"
        sub="which CLAUDE.md and rule files actually load into sessions"
      >
        {context.isError && context.data && (
          <RefreshErrorNotice sectionLabel="Context files loaded fleet-wide" />
        )}
        {context.isLoading && !context.data ? (
          <div className="[&>div]:rounded-none [&>div]:border-0">
            <TableSkeleton rows={7} />
          </div>
        ) : context.isError && !context.data ? (
          <ErrorState label="Couldn't load context files" />
        ) : !context.data ? (
          <ErrorState label="Couldn't load context files" />
        ) : context.data.files.length === 0 ? (
          <EmptyState label="No context files loaded in range" />
        ) : (
          <>
          {context.data.total > context.data.files.length && (
            <p className="px-3.5 py-2 text-[11.5px] text-faint">
              Showing the {context.data.files.length} most loaded of{" "}
              {context.data.total.toLocaleString("en-US")} files
            </p>
          )}
          <DataTable
            ariaLabel="Context files loaded fleet-wide"
            className="[&>div]:rounded-none [&>div]:border-0"
            columns={contextColumns}
            rows={context.data.files}
            defaultSort={{ key: "sessions_loaded", direction: "desc" }}
            pageSize={25}
            rowKey={(file) => `${file.file_path}:${file.memory_type}`}
          />
          </>
        )}
      </Section>}
    </div>
  );
}
