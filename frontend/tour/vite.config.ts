import { defineConfig } from "vite";
import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

// This entry point alone swaps the API transport for a fixed public snapshot.
export default defineConfig({
  base: "./",
  define: {
    "import.meta.env.VITE_TOUR_DATE": JSON.stringify(
      JSON.parse(readFileSync(new URL("./sample.json", import.meta.url), "utf8")).date
    ),
  },
  plugins: [react(), {
    name: "tour-offline-data",
    enforce: "pre",
    resolveId(id, importer) {
      if (id === "./client" && importer?.endsWith("/src/api/hooks.ts"))
        return fileURLToPath(new URL("./offline.ts", import.meta.url));
    },
  }],
});
