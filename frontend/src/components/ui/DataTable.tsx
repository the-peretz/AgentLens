import {
  useEffect,
  useMemo,
  useState,
  Fragment,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Download,
  Search,
} from "lucide-react";
import { EmptyState } from "./EmptyState";
import { ApiError } from "../../api/client";

export interface Column<T> {
  key: string;
  header: ReactNode;
  /** Custom cell renderer; falls back to `String(row[key])` when omitted. */
  render?: (row: T) => ReactNode;
  /** Enables sorting on this column and supplies the value to compare (numbers sort numerically); `null`/`undefined` always sort last regardless of direction. */
  sortValue?: (row: T) => string | number | null | undefined;
  /**
   * Value emitted for this column in the CSV export and matched against by
   * the search box, for columns whose displayed cell (`render`) isn't a
   * plain scalar of `row[key]` (e.g. a computed/formatted or JSX cell).
   * Falls back to `row[key]` when omitted — deliberately does NOT fall back
   * to `sortValue`: search/export must reflect what the user sees, and
   * `sortValue` may return a comparison-only value with no textual
   * resemblance to the displayed cell (e.g. `Date.parse` for a date column).
   */
  exportValue?: (row: T) => string | number | null | undefined;
  align?: "left" | "right" | "center";
  /** CSS width (e.g. "120px" or "1fr") contributed to the grid-template-columns track for this column. */
  width?: string;
}

export interface SortState {
  key: string;
  direction: "asc" | "desc";
}

export interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[];
  /** Accessible name for the table when its visible section label is outside the table grid. */
  ariaLabel?: string;
  /** Accessible name for the optional free-text search box. */
  searchLabel?: string;
  defaultSort?: SortState;
  /** Row keys (by column `key`) searched against the free-text search input; omit to hide the search box. Matches each column's `exportValue` (when present) OR raw `row[key]` — never `sortValue`, so a render-only computed column stays searchable by its displayed text, not by whatever normalized value it sorts on. */
  searchKeys?: string[];
  /** Base filename (without .csv) for the client-side CSV export button; omit to hide the button. */
  exportName?: string;
  /**
   * Overrides the Export button's action: when supplied, the button calls
   * this INSTEAD of building the client-side CSV (`downloadCsv`); when
   * absent, the client-side path is byte-identical to today. This split
   * exists because three views (Users, Sessions, Usage) fetch `limit=1000`
   * — the API maximum — with no `total` in the response, so a client-side
   * CSV of the loaded page can silently be a truncated answer presented as
   * complete; those three pass `onExport` to hit the server-side
   * `/api/export/*` endpoint instead, which streams the full result set.
   * The other five tables (Skills, Repos & Context, Impact, MCP Health,
   * Seat Adoption) are unpaginated — the table already holds every row — so
   * they omit `onExport` and keep the existing client-side CSV unchanged.
   * A rejected promise is caught here and surfaced as an inline alert (same
   * convention as `UploadModal`'s upload error) rather than left silent;
   * the button is re-enabled afterward either way so a failure never wedges
   * it into a permanently disabled state.
   */
  onExport?: () => void | Promise<void>;
  pageSize?: number;
  onRowClick?: (row: T) => void;
  renderAfterRow?: (row: T) => ReactNode;
  /** Keeps mouse row clicks while leaving keyboard activation to interactive cells such as Links. */
  rowKeyboardNavigation?: boolean;
  emptyLabel?: ReactNode;
  /** Optional sub-caption under the search/export row, e.g. "Sorted by cost · desc". */
  caption?: ReactNode;
  /**
   * Rendered at the START of the toolbar row, before the search box —
   * for tables whose mockup puts a section title in the SAME row as the
   * search/export controls (e.g. Repos.dc.html:47-55, Impact.dc.html:88-97:
   * "title + flex:1 spacer + Export" on one row), rather than a separate
   * title row above a floating toolbar. Purely additive: omitted by the
   * other call sites, so their toolbar is unaffected.
   */
  toolbarLeading?: ReactNode;
  /** Stable per-row key, e.g. `(r) => r.id`. Falls back to the row's index within the current page when omitted — prefer supplying this for any data that can reorder/filter/paginate (i.e. always), to avoid React reusing DOM nodes across unrelated rows. */
  rowKey?: (row: T) => string;
  className?: string;
}

const ALIGN_CLASS: Record<NonNullable<Column<unknown>["align"]>, string> = {
  left: "text-left justify-start",
  right: "text-right justify-end",
  center: "text-center justify-center",
};

/** Raw row[key] lookup — the plain-cell display value for a column with no custom `render`. */
function cellDisplayValue<T>(
  row: T,
  col: Column<T>,
): string | number | null | undefined {
  return (row as Record<string, unknown>)[col.key] as
    string | number | null | undefined;
}

/**
 * Resolves a column's value for CSV export via the exportValue → row[key]
 * fallback chain. Deliberately skips `sortValue`: it exists purely to
 * normalize a value for *comparison* (e.g. `Date.parse` for a date column),
 * which is not necessarily what the CSV/search text should look like — a
 * column with only `sortValue` (no `exportValue`) falls straight through to
 * the raw `row[key]`, same as the on-screen cell.
 */
function resolveExportValue<T>(
  row: T,
  col: Column<T>,
): string | number | null | undefined {
  if (col.exportValue) return col.exportValue(row);
  return cellDisplayValue(row, col);
}

/**
 * Resolves a column's value for the free-text search box. Search must match
 * what the user SEES, so this checks `exportValue` (an explicit "here's the
 * text form" override) and the raw `row[key]` (what's actually rendered when
 * there's no custom `render`) — but never `sortValue`, which can return a
 * value with no textual resemblance to the displayed cell (e.g. a Date
 * parsed to an epoch number for numeric sorting). Matches if EITHER
 * candidate contains the search needle.
 */
function matchesSearch<T>(row: T, col: Column<T>, needle: string): boolean {
  const exportText = col.exportValue ? valueToText(col.exportValue(row)) : null;
  if (exportText !== null && exportText.toLowerCase().includes(needle))
    return true;
  const rawText = valueToText(cellDisplayValue(row, col));
  return rawText.toLowerCase().includes(needle);
}

/** Renders a resolved value as display/search/CSV text: nullish/objects → "", never "[object Object]". */
function valueToText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number" || typeof value === "string")
    return String(value);
  if (typeof value === "boolean") return String(value);
  return "";
}

/** Escapes one CSV field per RFC 4180: quote+double any field containing a comma, quote, CR, or LF. */
function csvEscape(value: string): string {
  if (/[",\n\r]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

/**
 * CSV cell text for a column: numbers are emitted raw (no locale/thousands formatting), everything else via valueToText.
 * Spreadsheets may evaluate text as a formula when its first non-whitespace character is = + - @ (or a full-width form),
 * or when it starts with a tab, CR or LF, so such text gets a leading apostrophe. Same rule as backend/app/exporting.py.
 */
function csvCellText<T>(row: T, col: Column<T>): string {
  const value = resolveExportValue(row, col);
  if (typeof value === "number") return String(value);
  const text = valueToText(value);
  // The last four are the full-width forms of = + - @.
  return /^(?:[\t\r\n]|\s*[=+\-@\uff1d\uff0b\uff0d\uff20])/.test(text)
    ? `'${text}`
    : text;
}

/** CSV header text for a column: the header string when it's a plain string, else the column key (never blank). */
function csvHeaderText<T>(col: Column<T>): string {
  return typeof col.header === "string" ? col.header : col.key;
}

function downloadCsv<T>(
  rows: T[],
  columns: Column<T>[],
  filename: string,
): void {
  const headerRow = columns.map((c) => csvEscape(csvHeaderText(c))).join(",");
  const bodyRows = rows.map((row) =>
    columns.map((col) => csvEscape(csvCellText(row, col))).join(","),
  );
  const csv = [headerRow, ...bodyRows].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${filename}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/**
 * Numeric-aware, null-last comparator: `null`/`undefined` values always sort
 * to the end of the list regardless of `direction` (never treated as the
 * strings "null"/"undefined", which would otherwise interleave them
 * lexicographically with real values). Numbers compare numerically; every
 * other pair falls back to `localeCompare` on their string form.
 */
function compareValues(
  av: string | number | null | undefined,
  bv: string | number | null | undefined,
  direction: "asc" | "desc",
): number {
  const aMissing = av === null || av === undefined;
  const bMissing = bv === null || bv === undefined;
  if (aMissing && bMissing) return 0;
  if (aMissing) return 1; // a sorts after b, regardless of direction
  if (bMissing) return -1; // b sorts after a, regardless of direction

  let cmp: number;
  if (typeof av === "number" && typeof bv === "number") {
    cmp = av - bv;
  } else {
    cmp = String(av).localeCompare(String(bv));
  }
  return direction === "asc" ? cmp : -cmp;
}

/**
 * Generic sortable/searchable/paginated table with client-side CSV export —
 * the shared workhorse behind every list page (Users, Sessions, Skills,
 * Repos, Impact, MCP Health, Seat Adoption members). Sorting is numeric-aware
 * (compares numbers as numbers, not their string rendering) via
 * `Column.sortValue`, with `null`/`undefined` always sorting last regardless
 * of direction; columns without `sortValue` are not sortable. Sticky header
 * matches DESIGN-NOTES §4 (`position:sticky;top:56px` under the topbar) via
 * `sticky top-0` scoped to the table's own scroll container.
 */
export function DataTable<T>({
  columns,
  rows,
  ariaLabel,
  searchLabel = "Search table",
  defaultSort,
  searchKeys,
  exportName,
  onExport,
  pageSize = 50,
  onRowClick,
  renderAfterRow,
  rowKeyboardNavigation = true,
  emptyLabel = "No data",
  caption,
  toolbarLeading,
  rowKey,
  className,
}: DataTableProps<T>) {
  const [sort, setSort] = useState<SortState | undefined>(defaultSort);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const columnsByKey = useMemo(
    () => new Map(columns.map((c) => [c.key, c])),
    [columns],
  );

  const filtered = useMemo(() => {
    if (!searchKeys || searchKeys.length === 0 || !query.trim()) return rows;
    const needle = query.trim().toLowerCase();
    return rows.filter((row) =>
      searchKeys.some((key) => {
        const col = columnsByKey.get(key);
        if (col) return matchesSearch(row, col, needle);
        const value = (row as Record<string, unknown>)[key] as
          string | number | null | undefined;
        return valueToText(value).toLowerCase().includes(needle);
      }),
    );
  }, [rows, searchKeys, query, columnsByKey]);

  const sorted = useMemo(() => {
    if (!sort) return filtered;
    const col = columnsByKey.get(sort.key);
    if (!col?.sortValue) return filtered;
    const sortValue = col.sortValue;
    const copy = [...filtered];
    copy.sort((a, b) =>
      compareValues(sortValue(a), sortValue(b), sort.direction),
    );
    return copy;
  }, [filtered, sort, columnsByKey]);

  const pageCount = Math.max(1, Math.ceil(sorted.length / pageSize));

  useEffect(() => {
    setPage(0);
  }, [query, sort]);

  useEffect(() => {
    setPage((p) => (p > pageCount - 1 ? Math.max(0, pageCount - 1) : p));
  }, [pageCount]);

  const clampedPage = Math.min(page, pageCount - 1);
  const pageRows = sorted.slice(
    clampedPage * pageSize,
    clampedPage * pageSize + pageSize,
  );

  function toggleSort(col: Column<T>) {
    if (!col.sortValue) return;
    setSort((prev) => {
      if (prev?.key !== col.key) return { key: col.key, direction: "asc" };
      return {
        key: col.key,
        direction: prev.direction === "asc" ? "desc" : "asc",
      };
    });
  }

  function handleHeaderKeyDown(
    e: KeyboardEvent<HTMLButtonElement>,
    col: Column<T>,
  ) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      toggleSort(col);
    }
  }

  /**
   * Runs the server-side `onExport` override, surfacing a rejection as an
   * inline alert (matching UploadModal's ApiError -> detail convention,
   * with a generic fallback for a non-ApiError rejection) and always
   * clearing `exporting` in `finally` so a failure never leaves the button
   * stuck disabled.
   */
  async function handleServerExport(exportFn: () => void | Promise<void>) {
    setExporting(true);
    setExportError(null);
    try {
      await exportFn();
    } catch (err) {
      setExportError(err instanceof ApiError ? err.detail : "Couldn't export");
    } finally {
      setExporting(false);
    }
  }

  function handleRowKeyDown(e: KeyboardEvent<HTMLDivElement>, row: T) {
    if (!onRowClick) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onRowClick(row);
    }
  }

  const gridTemplateColumns = columns.map((c) => c.width ?? "1fr").join(" ");

  return (
    <div className={["flex flex-col gap-3.5", className ?? ""].join(" ")}>
      {(searchKeys || exportName || caption || toolbarLeading) && (
        <div className="flex items-center gap-2.5">
          {toolbarLeading}
          {searchKeys && (
            <div className="flex w-[280px] items-center gap-2 rounded-lg border border-hairline bg-card px-2.5 py-1.5 text-faint">
              <Search size={13} strokeWidth={1.6} />
              <input
                role="searchbox"
                aria-label={searchLabel}
                type="text"
                placeholder="Search…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="w-full bg-transparent text-[12.5px] text-primary outline-none placeholder:text-faint"
              />
            </div>
          )}
          <div className="flex-1" />
          {caption && (
            <span className="text-[11.5px] text-faint">{caption}</span>
          )}
          {exportName && (
            <button
              type="button"
              disabled={exporting}
              onClick={
                onExport && import.meta.env.MODE !== "tour"
                  ? () => void handleServerExport(onExport)
                  : () => downloadCsv(sorted, columns, exportName)
              }
              className="flex items-center gap-1.5 rounded-lg border border-hairline bg-card px-2.5 py-1.5 text-[12px] font-medium text-muted hover:text-primary disabled:opacity-60"
            >
              <Download size={13} strokeWidth={1.6} />
              Export CSV
            </button>
          )}
        </div>
      )}

      {exportError && (
        <p
          role="alert"
          className="rounded border border-danger/30 bg-danger-bg px-3 py-2 text-[12px] text-danger"
        >
          {exportError}
        </p>
      )}

      <div className="overflow-hidden rounded-card border border-hairline bg-card">
        {sorted.length === 0 ? (
          <EmptyState label={emptyLabel} />
        ) : (
          <div role="table" aria-label={ariaLabel} className="overflow-x-auto">
            {/* min-w-max on this ONE wrapper, not on the individual rows: the
                rows are block-level children of the overflow-x-auto container,
                so without it they size to the CONTAINER while fixed-px grid
                tracks overflow past it -- the last column bleeds off the
                visible edge and row borders stop short of it. Putting it on
                each row instead would let a row with unusually wide content
                (a long email in a minmax(..,1.5fr) track) resolve a WIDER
                grid than its neighbours and visibly misalign the columns.
                One shared wrapper gives every row the same resolved width. */}
            <div className="min-w-max">
              <div
                role="row"
                className="sticky top-0 z-[1] grid gap-3 border-b border-hairline bg-card-alt px-4 py-2.5"
                style={{ gridTemplateColumns }}
              >
                {columns.map((col) => {
                  const active = sort?.key === col.key;
                  const sortable = Boolean(col.sortValue);
                  const Icon = active
                    ? sort!.direction === "asc"
                      ? ArrowUp
                      : ArrowDown
                    : ArrowUpDown;
                  const ariaSort = active
                    ? sort!.direction === "asc"
                      ? "ascending"
                      : "descending"
                    : sortable
                      ? "none"
                      : undefined;
                  return (
                    <span
                      key={col.key}
                      role="columnheader"
                      aria-sort={ariaSort}
                      className={[
                        "text-[10.5px] font-semibold uppercase tracking-wider text-faint",
                        ALIGN_CLASS[col.align ?? "left"],
                      ].join(" ")}
                    >
                      {sortable ? (
                        <button
                          type="button"
                          onClick={() => toggleSort(col)}
                          onKeyDown={(e) => handleHeaderKeyDown(e, col)}
                          className={[
                            "flex items-center gap-1 bg-transparent font-semibold uppercase tracking-wider hover:text-muted",
                            active
                              ? "text-accent hover:text-accent"
                              : "text-faint",
                            col.align === "right"
                              ? "justify-end"
                              : col.align === "center"
                                ? "justify-center"
                                : "justify-start",
                          ].join(" ")}
                          style={{ width: "100%" }}
                        >
                          {col.header}
                          <Icon size={9} strokeWidth={2} />
                        </button>
                      ) : (
                        col.header
                      )}
                    </span>
                  );
                })}
              </div>

              {pageRows.map((row, i) => {
                const key = rowKey
                  ? rowKey(row)
                  : String(clampedPage * pageSize + i);
                return (
                  <Fragment key={key}>
                    <div
                      role="row"
                      tabIndex={
                        onRowClick && rowKeyboardNavigation ? 0 : undefined
                      }
                      className={[
                        "grid gap-3 border-b border-hairline px-4 py-2.5 text-[12.5px] last:border-b-0",
                        onRowClick
                          ? "cursor-pointer hover:bg-card-alt focus-visible:bg-card-alt focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
                          : "",
                      ].join(" ")}
                      style={{ gridTemplateColumns }}
                      onClick={onRowClick ? () => onRowClick(row) : undefined}
                      onKeyDown={
                        onRowClick && rowKeyboardNavigation
                          ? (e) => handleRowKeyDown(e, row)
                          : undefined
                      }
                    >
                      {columns.map((col) => (
                        <span
                          key={col.key}
                          role="cell"
                          className={[
                            "flex min-w-0 items-center",
                            ALIGN_CLASS[col.align ?? "left"],
                          ].join(" ")}
                        >
                          {col.render
                            ? col.render(row)
                            : valueToText(cellDisplayValue(row, col))}
                        </span>
                      ))}
                    </div>
                    {renderAfterRow?.(row)}
                  </Fragment>
                );
              })}
            </div>
          </div>
        )}

        {sorted.length > 0 && pageCount > 1 && (
          <div className="flex items-center gap-2.5 px-4 py-2.5 text-[11.5px] text-faint">
            <span>
              Showing {clampedPage * pageSize + 1}–
              {Math.min(
                sorted.length,
                clampedPage * pageSize + pageRows.length,
              )}{" "}
              of {sorted.length}
            </span>
            <div className="flex-1" />
            <button
              type="button"
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={clampedPage === 0}
              className="rounded-md border border-hairline px-2.5 py-1 text-faint disabled:opacity-40"
            >
              ← Prev
            </button>
            <button
              type="button"
              onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
              disabled={clampedPage >= pageCount - 1}
              className="rounded-md border border-hairline px-2.5 py-1 text-muted disabled:opacity-40"
            >
              Next →
            </button>
          </div>
        )}
        {sorted.length > 0 && pageCount <= 1 && (
          <div className="px-4 py-2.5 text-[11.5px] text-faint">
            Showing {sorted.length} of {sorted.length}
          </div>
        )}
      </div>
    </div>
  );
}
