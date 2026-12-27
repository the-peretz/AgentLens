import { Link, useLocation } from "react-router";
import { ApiError } from "../../api/client";
import { useSubagentUser } from "../../api/hooks";
import { useDateRange } from "../../lib/useDateRange";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { ChartSkeleton } from "../ui/Skeletons";
import { userHref } from "./cells";
import { ModelRowsTable } from "./ModelRowsTable";
import { UserTypesTable } from "./TypesTable";

/**
 * Subagent summary for the user detail page. Reuses the per-user subagent
 * endpoint; a failed or 404 request degrades to this card's own state and
 * never touches the rest of the page. A 404 means "no subagent rows in range"
 * (same reading as the full per-user view), so it shows the empty state.
 */
export function UserSubagentsSection({ email }: { email: string }) {
  const { search } = useLocation();
  const range = useDateRange();
  const query = useSubagentUser(email, range);
  const data = query.data;

  let body;
  if (query.isLoading && !data) {
    body = <ChartSkeleton height={120} />;
  } else if (!data) {
    body =
      query.error instanceof ApiError && query.error.status === 404 ? (
        <EmptyState label="No subagent activity in this range" />
      ) : (
        <ErrorState label="Couldn't load subagent activity" />
      );
  } else if (data.kpis.launches === 0) {
    body = <EmptyState label="No subagent activity in this range" />;
  } else {
    body = (
      <UserTypesTable
        types={data.types}
        search={search}
        exportName={`user-subagent-types-${email}`}
        compact
      />
    );
  }

  return (
    <>
      <Card
        title="Subagents"
        actions={
          <Link
            to={{ pathname: userHref(email), search }}
            className="text-[11.5px] text-faint hover:text-accent"
          >
            View all subagent activity →
          </Link>
        }
      >
        {body}
      </Card>
      {data && data.kpis.launches > 0 && (
        <ModelRowsTable
          label="Subagent models"
          rows={data.models}
          exportName={`user-subagent-models-${email}`}
        />
      )}
    </>
  );
}
