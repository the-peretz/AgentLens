import type { SecurityExternalCode } from "../../api/types";
import { DataTable, type Column } from "../ui/DataTable";

type Owner = SecurityExternalCode["owners"][number];

const COLUMNS: Column<Owner>[] = [
  { key: "owner", header: "Owner", sortValue: (r) => r.owner },
  { key: "repos", header: "Repos", align: "right", sortValue: (r) => r.repos },
  { key: "prs", header: "PRs", align: "right", sortValue: (r) => r.prs },
  {
    key: "people",
    header: "People",
    align: "right",
    sortValue: (r) => r.people,
  },
];

export function ExternalCodeTable({ data }: { data: SecurityExternalCode }) {
  const n = data.unknown_owner_repos;
  return (
    <div className="flex flex-col gap-2">
      <DataTable
        ariaLabel="Repos and PRs outside the org"
        columns={COLUMNS}
        rows={data.owners}
        rowKey={(r) => r.owner}
        defaultSort={{ key: "prs", direction: "desc" }}
        emptyLabel="No repos or PRs outside the org."
      />
      {n > 0 && (
        <p className="text-[11.5px] text-faint">
          {n === 1
            ? "1 repo with no owner is not counted."
            : `${n} repos with no owner are not counted.`}
        </p>
      )}
    </div>
  );
}
