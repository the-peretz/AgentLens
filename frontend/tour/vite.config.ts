import { defineConfig } from "vite";
import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

const sample = JSON.parse(readFileSync(new URL("./sample.json", import.meta.url), "utf8"));
const { date, groups, details, "overview/today": today, ...other } = sample;
const initial: Record<string, unknown> = { date, groups, "overview/today": today };
const modules = new Map<string, unknown>([
  ["virtual:tour/sample-overview", initial],
  ["virtual:tour/sample-details", details],
]);
for (const days of ["7", "14", "30"]) {
  const overview: Record<string, unknown> = {};
  const secondary: Record<string, unknown> = {};
  for (const [key, data] of Object.entries(other[days])) {
    const target = key === "overview" || key.startsWith("overview/") ? overview : secondary;
    target[key] = data;
  }
  initial[days] = overview;
  modules.set(`virtual:tour/sample-${days}`, secondary);
  delete other[days];
}
modules.set("virtual:tour/sample-common", other);

// This entry point alone swaps the API transport for a fixed public snapshot.
export default defineConfig({
  base: "./",
  define: { "import.meta.env.VITE_TOUR_DATE": JSON.stringify(date) },
  plugins: [react(), {
    name: "tour-offline-data",
    enforce: "pre",
    resolveId(id, importer) {
      if (id === "./client" && importer?.endsWith("/src/api/hooks.ts"))
        return fileURLToPath(new URL("./offline.ts", import.meta.url));
      if (modules.has(id)) return "\0" + id;
    },
    load(id) {
      if (!id.startsWith("\0virtual:tour/")) return;
      const json = JSON.stringify(modules.get(id.slice(1)));
      return `export default JSON.parse(${JSON.stringify(json)});`;
    },
  }],
});
