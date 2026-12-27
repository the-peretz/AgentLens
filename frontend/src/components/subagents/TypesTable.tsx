import type { SubagentUserDetailResponse } from "../../api/types";
import { DataTable, type Column } from "../ui/DataTable";
import { dur, num } from "./cells";
import { EMBEDDED_TABLE, KindBadge, TypeLink } from "./parts";

export type UserTypeRow = SubagentUserDetailResponse["types"][number];

/**
 * One subagent user's types, shared by the per-user subagent view and the
 * user detail page's summary. `compact` drops the Sessions column and the
 * pagination/search chrome the summary has no room for.
 */
export function UserTypesTable({
  types,
  search,
  exportName,
  compact = false,
}: {
  types: UserTypeRow[];
  search: string;
  exportName: string;
  compact?: boolean;
}) {
  const columns: Column<UserTypeRow>[] = [
    {
      key: "type",
      header: "Subagent type",
      width: "minmax(220px, 1.6fr)",
      exportValue: (t) => t.type,
      render: (t) => (
        <span className="flex min-w-0 items-center gap-2">
          <TypeLink type={t.type} search={search} />
          <KindBadge kind={t.kind} />
        </span>
      ),
    },
    {
      key: "launches",
      header: "Launches",
      width: "90px",
      align: "right",
      sortValue: (t) => t.launches,
      render: (t) => num(t.launches),
    },
  ];
  if (!compact) {
    columns.push({
      key: "sessions",
      header: "Sessions",
      width: "90px",
      align: "right",
      sortValue: (t) => t.sessions,
      render: (t) => num(t.sessions),
    });
  }
  columns.push({
    key: "avg_duration_s",
    header: "Avg duration",
    width: "110px",
    align: "right",
    sortValue: (t) => t.avg_duration_s,
    exportValue: (t) => t.avg_duration_s,
    render: (t) => dur(t.avg_duration_s),
  });

  return (
    <DataTable
      ariaLabel="Types used"
      className={compact ? undefined : EMBEDDED_TABLE}
      columns={columns}
      rows={
        compact
          ? [...types].sort((a, b) => b.launches - a.launches).slice(0, 5)
          : types
      }
      defaultSort={{ key: "launches", direction: "desc" }}
      exportName={compact ? undefined : exportName}
      pageSize={25}
      rowKey={(t) => t.type}
    />
  );
}
