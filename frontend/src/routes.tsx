import type { RouteObject } from "react-router";
import { AppShell } from "./components/layout/AppShell";
import { analyticsRoutes, lazyPage } from "./analyticsRoutes";
import { NotFound } from "./pages/NotFound";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <AppShell />,
    children: [
      ...analyticsRoutes,
      { path: "workspace", element: lazyPage(() => import("./pages/Workspace"), "Workspace") },
      { path: "telemetry-coverage", element: lazyPage(() => import("./pages/TelemetryCoverage"), "TelemetryCoverage") },
      { path: "connections", element: lazyPage(() => import("./pages/Connections"), "Connections") },
      { path: "personal", element: lazyPage(() => import("./pages/Personal"), "Personal") },
      { path: "*", element: <NotFound /> },
    ],
  },
];
