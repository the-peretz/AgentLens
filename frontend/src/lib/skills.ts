import type { SkillSummary } from "../api/types";

/** `tool_invocation` is the only backend source that records success signals. */
export function hasSuccessSignal(skill: SkillSummary): boolean {
  return (skill.sources.tool_invocation?.invocations ?? 0) > 0;
}

export function successRateColor(rate: number): string {
  if (rate >= 0.9) return "var(--green)";
  if (rate >= 0.7) return "var(--amber)";
  return "var(--red)";
}
