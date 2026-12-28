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

export function AuditLog() {
  const audit = useSecurityAudit();
  return (
    <Card title="Recent security events">
      <p className="text-[12px] text-faint">
        Organization-wide · Latest 100 events across all groups and dates.
        Date and group filters do not apply.
      </p>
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
    </Card>
  );
}
