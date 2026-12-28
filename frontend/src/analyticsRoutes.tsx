import { lazy, Suspense, type ComponentType } from "react";
import { Link, useLocation } from "react-router";
import { useTelemetry } from "./lib/telemetry";
import type { RouteObject } from "react-router";
import { RequireAdmin } from "./components/layout/RequireAdmin";
import { RequireSecurity } from "./components/layout/RequireSecurity";
import { Overview } from "./pages/Overview";

function WithTelemetry({ children }: { children: React.ReactNode }) {
  const { supports, pending, signalsFailed } = useTelemetry();
  const { pathname } = useLocation();
  if (supports(pathname)) return children;
  if (pending) return <p role="status">Checking available telemetry…</p>;
  return (
    <div className="text-sm text-muted">
      <p>{signalsFailed ? "Couldn’t check telemetry availability." : "No matching telemetry has been received."}</p>
      <Link to="/" className="text-accent">Return to Overview</Link>
    </div>
  );
}

export function lazyPage<Name extends string>(
  load: () => Promise<Record<Name, ComponentType>>,
  name: Name,
) {
  const Page = lazy<ComponentType>(async () => ({ default: (await load())[name] }));
  return (
    <WithTelemetry>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <Page />
      </Suspense>
    </WithTelemetry>
  );
}

export const analyticsRoutes: RouteObject[] = [
  { index: true, element: <Overview /> },
  { path: "users", element: lazyPage(() => import("./pages/Users"), "Users") },
  { path: "users/:email", element: lazyPage(() => import("./pages/UserDetail"), "UserDetail") },
  { path: "sessions", element: lazyPage(() => import("./pages/Sessions"), "Sessions") },
  { path: "sessions/:id", element: lazyPage(() => import("./pages/SessionDetail"), "SessionDetail") },
  { path: "usage", element: lazyPage(() => import("./pages/Usage"), "Usage") },
  { path: "findings", element: lazyPage(() => import("./pages/Findings"), "Findings") },
  { path: "skills", element: lazyPage(() => import("./pages/Skills"), "Skills") },
  { path: "skills/:name", element: lazyPage(() => import("./pages/SkillDetail"), "SkillDetail") },
  { path: "subagents", element: lazyPage(() => import("./pages/Subagents"), "Subagents") },
  { path: "subagents/types/:type", element: lazyPage(() => import("./pages/SubagentType"), "SubagentType") },
  { path: "subagents/users/:email", element: lazyPage(() => import("./pages/SubagentUser"), "SubagentUser") },
  { path: "repos", element: lazyPage(() => import("./pages/Repos"), "Repos") },
  { path: "repos/:repo", element: lazyPage(() => import("./pages/RepoDetail"), "RepoDetail") },
  { path: "pull-requests", element: lazyPage(() => import("./pages/PullRequests"), "PullRequests") },
  { path: "pull-requests/:prUrl", element: lazyPage(() => import("./pages/PullRequestDetail"), "PullRequestDetail") },
  { path: "tickets", element: lazyPage(() => import("./pages/Tickets"), "Tickets") },
  { path: "tickets/:key", element: lazyPage(() => import("./pages/TicketDetail"), "TicketDetail") },
  { path: "impact", element: lazyPage(() => import("./pages/Impact"), "Impact") },
  { path: "mcp-health", element: lazyPage(() => import("./pages/Mcp"), "Mcp") },
  { path: "mcp-health/:server", element: lazyPage(() => import("./pages/McpDetail"), "McpDetail") },
  { path: "cowork", element: lazyPage(() => import("./pages/Cowork"), "Cowork") },
  {
    path: "security",
    element: (
      <RequireSecurity>
        {lazyPage(() => import("./pages/Security"), "Security")}
      </RequireSecurity>
    ),
  },
  {
    path: "seats",
    element: (
      <RequireAdmin>
        {lazyPage(() => import("./pages/Seats"), "Seats")}
      </RequireAdmin>
    ),
  },
  {
    path: "extra-usage",
    element: (
      <RequireAdmin>
        {lazyPage(() => import("./pages/ExtraUsage"), "ExtraUsage")}
      </RequireAdmin>
    ),
  },
];
