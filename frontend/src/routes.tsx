import type { RouteObject } from "react-router";
import { AppShell } from "./components/layout/AppShell";
import { Connections } from "./pages/Connections";
import { Personal } from "./pages/Personal";
import { analyticsRoutes } from "./analyticsRoutes";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <AppShell />,
    children: [
      ...analyticsRoutes,
      { path: "connections", element: <Connections /> },
      { path: "personal", element: <Personal /> },
    ],
  },
];
