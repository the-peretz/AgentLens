import type { CSSProperties } from "react";

/**
 * Loading placeholders shown while a query's `isLoading` is true. Flat
 * shimmer-free blocks (the mockups' `sc-placeholder`/`sc-shine` shimmer is a
 * design-tool-only affordance per DESIGN-NOTES §2, not something to port) —
 * a plain pulsing opacity via Tailwind's `animate-pulse` reads as "loading"
 * without inventing new tokens.
 */

function Block({
  className,
  style,
}: {
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <div
      className={["animate-pulse rounded-md bg-card-alt", className ?? ""].join(
        " ",
      )}
      style={style}
    />
  );
}

/** Skeleton for a single StatTile. */
export function StatTileSkeleton() {
  return (
    <div className="flex flex-col gap-2 rounded-card border border-hairline bg-card p-3.5">
      <Block className="h-3 w-24" />
      <Block className="h-6 w-16" />
      <Block className="h-2.5 w-20" />
    </div>
  );
}

/**
 * Announces the loading state to assistive tech.
 *
 * Without this the skeletons are bare `animate-pulse` divs with no accessible
 * text at all, so a screen-reader user hears NOTHING for the 7-12s a slow or
 * failing backend takes to resolve (React Query burns its default retries with
 * backoff first). Only the container-level skeletons carry it — StatTileSkeleton
 * is a child of the row, and labelling it too would announce N times.
 */
function LoadingLabel() {
  return <span className="sr-only">Loading…</span>;
}

/** A row of `count` StatTileSkeletons, matching the KPI-tile grids' gap. */
export function StatTileRowSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      className="grid gap-3"
      style={{ gridTemplateColumns: `repeat(${count}, 1fr)` }}
    >
      <LoadingLabel />
      {Array.from({ length: count }, (_, i) => (
        <StatTileSkeleton key={i} />
      ))}
    </div>
  );
}

/** Skeleton for a chart/card body — a flat block at the given height. */
export function ChartSkeleton({ height = 200 }: { height?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      className="rounded-card border border-hairline bg-card p-4"
    >
      <LoadingLabel />
      <Block className="mb-3 h-4 w-32" />
      <Block style={{ height }} className="w-full" />
    </div>
  );
}

/** Skeleton for a DataTable — a header bar + `rows` shimmer rows. */
export function TableSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      className="overflow-hidden rounded-card border border-hairline bg-card"
    >
      <LoadingLabel />
      <Block className="h-9 w-full rounded-none" />
      <div className="flex flex-col gap-0">
        {Array.from({ length: rows }, (_, i) => (
          <div
            key={i}
            className="border-b border-hairline px-4 py-2.5 last:border-b-0"
          >
            <Block className="h-4 w-full" />
          </div>
        ))}
      </div>
    </div>
  );
}
