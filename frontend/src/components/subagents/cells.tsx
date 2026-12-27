import type { ReactNode } from "react";
import type { SubagentKind } from "../../api/types";
import { fmtDuration } from "../../lib/format";

export const KIND_LABEL: Record<SubagentKind, string> = {
  builtin: "built-in",
  custom: "custom",
  plugin: "plugin",
  unknown: "unknown",
};

/** Types contain ':' and may be pseudo types like "(main loop)": always encode. */
export function typeHref(type: string): string {
  return `/subagents/types/${encodeURIComponent(type)}`;
}

export function userHref(email: string): string {
  return `/subagents/users/${encodeURIComponent(email)}`;
}

export function num(value: number): ReactNode {
  return <span className="tabular-nums">{value.toLocaleString()}</span>;
}

export function dur(seconds: number | null): ReactNode {
  return (
    <span className="tabular-nums text-muted">{fmtDuration(seconds)}</span>
  );
}
