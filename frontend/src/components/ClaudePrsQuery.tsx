import { useTelemetry } from "../lib/telemetry";
import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import type { PullRequestsResponse } from "../api/types";
import { ErrorState } from "./ui/ErrorState";
import { TableSkeleton } from "./ui/Skeletons";

/**
 * Loading / error / ready switch for a `usePullRequests` query. Without it a
 * list rendered mid-fetch shows the "tracking hasn't started" copy, which is a
 * claim about the data rather than about the request.
 */
export function ClaudePrsQuery({
  query,
  children,
}: {
  query: UseQueryResult<PullRequestsResponse>;
  children: (data: PullRequestsResponse) => ReactNode;
}) {
  if (!useTelemetry().has("pull-requests")) return null;
  if (query.data) return <>{children(query.data)}</>;
  if (query.isError) {
    return <ErrorState label="Couldn't load PRs" className="py-6" />;
  }
  return <TableSkeleton rows={3} />;
}
