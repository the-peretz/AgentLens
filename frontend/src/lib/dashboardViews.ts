import { isValidIsoDate } from "./useDateRange";
import type { ViewerState } from "./viewer";

export const labels = {
  native: "Native Claude activity",
  today: "Today",
  operations: "Operations",
  kpis: "KPIs",
  charts: "Charts",
  rankings: "Top models and skills",
};

export type Section = keyof typeof labels;
export type Layout = { order: Section[]; hidden: Section[] };
export type View = {
  name: string;
  layout: Layout;
  from: string;
  to: string;
  group: string | null;
};
export type Preferences = { layout: Layout; views: View[] };

const sections = Object.keys(labels) as Section[];
export const defaultLayout: Layout = { order: sections, hidden: [] };

export function storageKey({ email, demo, isLoading }: ViewerState) {
  if (isLoading || !email || !/^[^\s@]+@[^\s@]+$/.test(email)) return null;
  const mode =
    import.meta.env.MODE === "tour" ? "tour" : demo ? "demo" : "live";
  return `agentlens:dashboard:v1:${mode}:${email.toLowerCase()}`;
}

function sectionList(value: unknown): value is Section[] {
  return (
    Array.isArray(value) &&
    value.every((id) => sections.includes(id)) &&
    new Set(value).size === value.length
  );
}

function readLayout(value: unknown): Layout | null {
  if (!value || typeof value !== "object") return null;
  const { order, hidden } = value as Partial<Layout>;
  if (
    !sectionList(order) ||
    !sectionList(hidden)
  )
    return null;
  // v1 layouts saved before native telemetry keep their previous order.
  if (order.length === sections.length - 1 && !order.includes("native")) {
    return { order: [...order, "native"], hidden };
  }
  return order.length === sections.length ? { order, hidden } : null;
}

function readView(value: unknown): View | null {
  if (!value || typeof value !== "object") return null;
  const { name, from, to, group } = value as Partial<View>;
  const layout = readLayout((value as Partial<View>).layout);
  if (
    !layout ||
    typeof name !== "string" ||
    !name.trim() ||
    name.length > 64 ||
    !isValidIsoDate(from) ||
    !isValidIsoDate(to) ||
    from > to ||
    !(group === null || (typeof group === "string" && group.trim()))
  )
    return null;
  return { name: name.trim(), layout, from, to, group };
}

export function loadPreferences(key: string | null) {
  const empty = { layout: defaultLayout, views: [] };
  if (!key) return { preferences: empty, persistent: false };
  let raw;
  try {
    raw = localStorage.getItem(key);
  } catch {
    return { preferences: empty, persistent: false };
  }
  try {
    const data = JSON.parse(raw ?? "{}");
    const views = new Map<string, View>();
    if (Array.isArray(data?.views)) {
      for (const entry of data.views) {
        const view = readView(entry);
        if (view) views.set(view.name, view);
      }
    }
    const layout = readLayout(data?.layout) ?? defaultLayout;
    return {
      preferences: { layout, views: [...views.values()] },
      persistent: true,
    };
  } catch {
    return { preferences: empty, persistent: true };
  }
}

export function savePreferences(key: string | null, preferences: Preferences) {
  if (!key) return false;
  try {
    localStorage.setItem(key, JSON.stringify(preferences));
    return true;
  } catch {
    return false;
  }
}
