import { useTelemetry } from "../../lib/telemetry";
import { useViewer } from "../../lib/viewer";
import { useLocation } from "react-router";
import type { SubagentAttribution } from "../../api/types";
import { fmtPct, fmtUsd } from "../../lib/format";
import { num } from "./cells";
import { DataTable, type Column } from "../ui/DataTable";
import {
  AttributionBadge,
  EMBEDDED_TABLE,
  EstimatedExplainer,
  Section,
  TypeLink,
} from "./parts";

export interface ModelRow {
  subagent_type?: string;
  model: string;
  requests: number;
  cost_usd?: number | null;
  /** 0-1 share of requests; omitted on pages whose rows are not a closed set. */
  share?: number;
  attribution: SubagentAttribution;
}

/**
 * Which model each subagent type ran on. Cost is rendered only when the
 * backend sent it (non-admins never get `cost_usd`), never as $0.
 */
export function ModelRowsTable({
  label,
  rows,
  exportName,
  onExport,
}: {
  label: string;
  rows: ModelRow[];
  exportName: string;
  onExport?: () => void | Promise<void>;
}) {
  const { search } = useLocation();
  const showType = rows.some((r) => r.subagent_type !== undefined);
  const showShare = rows.some((r) => r.share !== undefined);
  const { isAdmin } = useViewer();
  const { has } = useTelemetry();
  const showCost = isAdmin && has("subagent-billing") && rows.some((r) => r.cost_usd != null);

  const columns: Column<ModelRow>[] = [];
  if (showType) {
    columns.push({
      key: "subagent_type",
      header: "Subagent type",
      width: "minmax(180px, 1.4fr)",
      exportValue: (r) => r.subagent_type,
      render: (r) => <TypeLink type={r.subagent_type ?? ""} search={search} />,
    });
  }
  columns.push(
    {
      key: "model",
      header: "Model",
      width: "minmax(160px, 1.2fr)",
      exportValue: (r) => r.model,
      render: (r) => (
        <span className="truncate font-mono text-[12px]">{r.model}</span>
      ),
    },
    {
      key: "requests",
      header: "Requests",
      width: "100px",
      align: "right",
      sortValue: (r) => r.requests,
      exportValue: (r) => r.requests,
      render: (r) => num(r.requests),
    },
  );
  if (showShare) {
    columns.push({
      key: "share",
      header: "Share",
      width: "80px",
      align: "right",
      sortValue: (r) => r.share,
      exportValue: (r) => r.share,
      render: (r) => (
        <span className="tabular-nums text-muted">{fmtPct(r.share)}</span>
      ),
    });
  }
  if (showCost) {
    columns.push({
      key: "cost_usd",
      header: "Cost",
      width: "100px",
      align: "right",
      sortValue: (r) => r.cost_usd,
      exportValue: (r) => r.cost_usd,
      render: (r) =>
        r.cost_usd == null ? null : (
          <span className="tabular-nums text-muted">{fmtUsd(r.cost_usd)}</span>
        ),
    });
  }
  columns.push({
    key: "attribution",
    header: "Attribution",
    width: "110px",
    exportValue: (r) => r.attribution,
    render: (r) => <AttributionBadge attribution={r.attribution} />,
  });

  return (
    <Section label={label} hint={<EstimatedExplainer />}>
      <DataTable
        ariaLabel={label}
        className={EMBEDDED_TABLE}
        columns={columns}
        rows={rows}
        defaultSort={{ key: "requests", direction: "desc" }}
        searchKeys={["subagent_type", "model"]}
        searchLabel={`Search ${label.toLowerCase()}`}
        exportName={exportName}
        onExport={onExport}
        pageSize={25}
        rowKey={(r) => `${r.subagent_type ?? ""}|${r.model}|${r.attribution}`}
        emptyLabel="No model data in range"
      />
    </Section>
  );
}
