import sample from "./sample.json";
export { ApiError } from "../src/api/client";

export const windows = ["7", "14", "30"] as const;
export function period(from?: string, to?: string) {
  const n = (Date.parse(to || "") - Date.parse(from || "")) / 86400000;
  return windows.find(day => Number(day) === n) ?? "30";
}

export async function apiGet(path: string, params: Record<string,string> = {}) {
  if (path === "/api/groups") return sample.groups;
  if (path === "/api/overview/today") return sample["overview/today"];
  const window = sample[period(params.from, params.to)];
  const key = [path.slice(5), params.group, params.group_by].filter(Boolean).join("/");
  if (!Object.hasOwn(window, key)) throw new Error("Outside the public sample");
  return window[key as keyof typeof window];
}
