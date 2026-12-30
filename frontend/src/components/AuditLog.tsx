import { useState } from "react";
import { useSecurityAudit, type AuditEvent } from "../api/hooks";
import { Card } from "./ui/Card";
import { DataTable, type Column } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { TableSkeleton } from "./ui/Skeletons";

const columns: Column<AuditEvent>[] = [
  {
    key: "occurred_at",
    header: "Time (UTC)",
    width: "170px",
    render: (event) => new Date(event.occurred_at).toISOString().slice(0, 19).replace("T", " "),
  },
  { key: "actor", header: "Actor", width: "minmax(210px, 1.5fr)" },
  { key: "action", header: "Action", width: "minmax(170px, 1fr)" },
  { key: "status", header: "HTTP status", align: "right", width: "100px" },
];

const PAGE = 100;

const PAGE_BUTTON = "rounded-md border border-hairline px-2.5 py-1 text-muted disabled:opacity-40";

export function AuditLog() {
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const audit = useSecurityAudit(action, offset);
  return (
    <Card title="Recent security events">
      <p className="text-[12px] text-faint">
        Organization-wide · Newest first, 100 events per page, across all groups and dates.
        Date and group filters do not apply.
      </p>
      {audit.data?.actions && (
        <label className="flex items-center gap-2 text-[12px] text-muted">
          Action
          <select
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-hairline bg-card px-2.5 py-1.5 text-primary"
          >
            <option value="">All actions</option>
            {audit.data.actions.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
      )}
      {audit.isError ? (
        <ErrorState label="Couldn't load security events" />
      ) : !audit.data ? (
        <TableSkeleton rows={3} />
      ) : audit.data.events.length === 0 ? (
        <EmptyState label="No security events yet." />
      ) : (
        <DataTable
          columns={columns}
          rows={audit.data.events}
          ariaLabel="Recent security events"
          pageSize={10}
          searchKeys={["actor", "action", "status"]}
          searchLabel="Search security events"
          emptyLabel="No matching security events."
        />
      )}
      {(offset > 0 || audit.data?.has_more) && (
        <div className="flex justify-end gap-2.5 text-[11.5px]">
          <button
            type="button"
            className={PAGE_BUTTON}
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE))}
          >
            Newer events
          </button>
          <button
            type="button"
            className={PAGE_BUTTON}
            disabled={!audit.data?.has_more}
            onClick={() => setOffset(offset + PAGE)}
          >
            Older events
          </button>
        </div>
      )}
    </Card>
  );
}
