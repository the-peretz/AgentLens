import { useState } from "react";
import { Link } from "react-router";
import type { FlowLayer, FlowNode, SkillFlowResponse } from "../../api/types";
import { useChartTheme } from "./chartTheme";

/**
 * The "How this skill operates" star graph.
 *
 * Topology is a STAR: every edge runs from the skill node to one other node.
 * The columns group node types visually and are NOT sequential hops — a
 * model->tool edge would be within-turn co-occurrence asserting an ordering the
 * telemetry never records.
 *
 * Color: layer hues are `--c1,--c3,--c2,--c4` in that order, which the dataviz
 * validator passes in both themes. The naive `--c1..--c4` order FAILS
 * colorblind separation (light: normal-vision dE 13.7; dark: protan dE 5.6), so
 * do not "simplify" this to chartColor(index). Layer identity is ALSO carried by
 * a text label, because worst-case tritan separation sits in the dE 6-8 floor
 * band where color alone is not sufficient.
 */

const COLUMNS: ReadonlyArray<{ layer: FlowLayer; heading: string }> = [
  { layer: "model", heading: "Models" },
  { layer: "tool", heading: "Tools" },
  { layer: "mcp", heading: "MCP servers" },
  { layer: "repo", heading: "Repos" },
];

/** Indices into useChartTheme().palette — c1, c3, c2, c4. Order is validated; see above. */
const LAYER_PALETTE_INDEX: Record<FlowLayer, number> = {
  skill: 0,
  model: 2,
  tool: 1,
  mcp: 3,
  repo: 4,
};

const ROW_HEIGHT = 30;
const COLUMN_WIDTH = 168;
const SKILL_WIDTH = 150;
const NODE_RADIUS = 5;

function nodeHref(node: FlowNode, search: string): string | null {
  if (node.id.endsWith(":+more")) return null;
  if (node.layer === "repo" && node.label !== "unknown") {
    return `/repos/${encodeURIComponent(node.label)}${search}`;
  }
  if (node.layer === "mcp") {
    return `/mcp-health/${encodeURIComponent(node.label)}${search}`;
  }
  return null;
}

export interface SkillFlowProps {
  data: SkillFlowResponse;
  /** Current querystring, so links keep the active date range. */
  search: string;
}

export function SkillFlow({ data, search }: SkillFlowProps) {
  const [active, setActive] = useState<string | null>(null);
  const [showTable, setShowTable] = useState(false);
  const { palette } = useChartTheme();

  const columns = COLUMNS.map((column) => ({
    ...column,
    nodes: data.nodes.filter((node) => node.layer === column.layer),
  })).filter((column) => column.nodes.length > 0);

  const byId = new Map(data.nodes.map((node) => [node.id, node]));
  const headingByLayer = new Map(
    COLUMNS.map((column) => [column.layer, column.heading]),
  );

  const rows = Math.max(...columns.map((c) => c.nodes.length), 1);
  const height = rows * ROW_HEIGHT + 34;
  const width = SKILL_WIDTH + columns.length * COLUMN_WIDTH;

  const layerOf = new Map(data.nodes.map((node) => [node.id, node.layer]));
  const maxByLayer = new Map<FlowLayer, number>();
  for (const edge of data.edges) {
    if (edge.target.endsWith(":+more")) continue;
    const layer = layerOf.get(edge.target);
    if (!layer) continue;
    maxByLayer.set(layer, Math.max(maxByLayer.get(layer) ?? 1, edge.value));
  }

  const position = new Map<string, { x: number; y: number }>();
  columns.forEach((column, columnIndex) => {
    column.nodes.forEach((node, rowIndex) => {
      position.set(node.id, {
        x: SKILL_WIDTH + columnIndex * COLUMN_WIDTH + 8,
        y: 34 + rowIndex * ROW_HEIGHT + ROW_HEIGHT / 2,
      });
    });
  });
  const skillNode = data.nodes.find((node) => node.layer === "skill");
  const origin = { x: 12, y: height / 2 };

  const titleId = "skill-flow-title";

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-2">
        <span id={titleId} className="text-[11.5px] text-faint">
          {data.turns.toLocaleString()} turns (result spans) · approx.
          turn-attributed
        </span>
        <button
          type="button"
          onClick={() => setShowTable((shown) => !shown)}
          className="rounded border border-hairline px-2 py-1 text-[11.5px] text-muted hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
        >
          {showTable ? "Graph view" : "Table view"}
        </button>
      </div>

      {data.truncated && (
        <p className="text-[11.5px] text-warning">
          Showing partial data — counts cover only some of this skill&rsquo;s turns.
        </p>
      )}

      {/* Always present, not only in table mode: the textual equivalent. */}
      <ul className="sr-only" aria-label="Skill flow connections">
        {data.edges.map((edge) => {
          const target = byId.get(edge.target);
          const label = target?.label ?? edge.target;
          const heading = target && headingByLayer.get(target.layer);
          return (
            <li key={edge.target}>
              {data.skill_name} → {label}
              {heading ? ` (${heading})` : ""}: {edge.value.toLocaleString()}
            </li>
          );
        })}
      </ul>

      {showTable ? (
        <table
          aria-label="Skill flow connections table"
          className="w-full text-left text-[12.5px]"
        >
          <thead>
            <tr className="border-b border-hairline text-[10.5px] uppercase text-faint">
              <th scope="col" className="py-1.5">
                From
              </th>
              <th scope="col" className="py-1.5">
                To
              </th>
              <th scope="col" className="py-1.5">
                Layer
              </th>
              <th scope="col" className="py-1.5 text-right">
                Count
              </th>
            </tr>
          </thead>
          <tbody>
            {data.edges.map((edge) => {
              const target = byId.get(edge.target);
              const label = target?.label ?? edge.target;
              const heading =
                (target && headingByLayer.get(target.layer)) ?? "";
              return (
                <tr key={edge.target} className="border-b border-hairline">
                  <td className="py-1.5 text-muted">{data.skill_name}</td>
                  <td className="py-1.5 text-primary">{label}</td>
                  <td className="py-1.5 text-muted">{heading}</td>
                  <td className="py-1.5 text-right tabular-nums text-muted">
                    {edge.value.toLocaleString()}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <div className="overflow-x-auto">
          <svg
            role="group"
            aria-labelledby={titleId}
            viewBox={`0 0 ${width} ${height}`}
            width={width}
            height={height}
            className="max-w-full"
          >
            {/* Edges first so nodes paint over crossings. */}
            <g>
              {data.edges.map((edge) => {
                const target = position.get(edge.target);
                if (!target) return null;
                const state =
                  active === null
                    ? "idle"
                    : active === edge.target
                      ? "active"
                      : "dimmed";
                const midX = (origin.x + target.x) / 2;
                return (
                  <path
                    key={edge.target}
                    data-edge-target={edge.target}
                    data-state={state}
                    d={`M ${origin.x} ${origin.y} C ${midX} ${origin.y}, ${midX} ${target.y}, ${target.x} ${target.y}`}
                    fill="none"
                    stroke="var(--hair2)"
                    strokeWidth={Math.max(
                      1.5,
                      Math.min(
                        1,
                        edge.value /
                          (maxByLayer.get(layerOf.get(edge.target)!) ?? 1),
                      ) * 4,
                    )}
                    strokeLinecap="round"
                    opacity={
                      state === "dimmed" ? 0.18 : state === "active" ? 1 : 0.55
                    }
                    className="motion-safe:transition-opacity"
                  />
                );
              })}
            </g>

            {skillNode && (
              <g>
                <circle
                  cx={origin.x}
                  cy={origin.y}
                  r={NODE_RADIUS + 1}
                  fill={palette[LAYER_PALETTE_INDEX.skill]}
                  stroke="var(--panel)"
                  strokeWidth={2}
                />
                <text
                  x={origin.x + 10}
                  y={origin.y + 4}
                  className="fill-[var(--text)] text-[12px] font-medium"
                >
                  {skillNode.label}
                </text>
              </g>
            )}

            {columns.map((column, columnIndex) => (
              <g key={column.layer}>
                <text
                  x={SKILL_WIDTH + columnIndex * COLUMN_WIDTH + 8}
                  y={16}
                  className="fill-[var(--faint)] text-[10.5px] uppercase"
                >
                  {column.heading}
                </text>
                {column.nodes.map((node) => {
                  const point = position.get(node.id)!;
                  const href = nodeHref(node, search);
                  const label = (
                    <>
                      <circle
                        cx={point.x}
                        cy={point.y}
                        r={NODE_RADIUS}
                        fill={palette[LAYER_PALETTE_INDEX[node.layer]]}
                        stroke="var(--panel)"
                        strokeWidth={2}
                      />
                      <text
                        x={point.x + 10}
                        y={point.y + 4}
                        className="fill-[var(--text)] text-[11.5px]"
                      >
                        {node.label}
                      </text>
                      <title>
                        {node.label}: {node.value.toLocaleString()}
                      </title>
                    </>
                  );
                  const handlers = {
                    onMouseEnter: () => setActive(node.id),
                    onMouseLeave: () => setActive(null),
                    onFocus: () => setActive(node.id),
                    onBlur: () => setActive(null),
                  };
                  return href ? (
                    <Link key={node.id} to={href} {...handlers}>
                      {label}
                    </Link>
                  ) : (
                    <g key={node.id} tabIndex={0} {...handlers}>
                      {label}
                    </g>
                  );
                })}
              </g>
            ))}
          </svg>
        </div>
      )}
    </div>
  );
}
