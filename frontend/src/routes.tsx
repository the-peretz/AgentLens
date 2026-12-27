import type { RouteObject } from "react-router";
import { AppShell } from "./components/layout/AppShell";
import { RequireAdmin } from "./components/layout/RequireAdmin";
import { RequireSecurity } from "./components/layout/RequireSecurity";
import { Cowork } from "./pages/Cowork";
import { Findings } from "./pages/Findings";
import { Connections } from "./pages/Connections";
import { Personal } from "./pages/Personal";
import { Overview } from "./pages/Overview";
import { Impact } from "./pages/Impact";
import { Mcp } from "./pages/Mcp";
import { McpDetail } from "./pages/McpDetail";
import { PullRequestDetail } from "./pages/PullRequestDetail";
import { RepoDetail } from "./pages/RepoDetail";
import { Repos } from "./pages/Repos";
import { SessionDetail } from "./pages/SessionDetail";
import { Sessions } from "./pages/Sessions";
import { SkillDetail } from "./pages/SkillDetail";
import { Skills } from "./pages/Skills";
import { SubagentType } from "./pages/SubagentType";
import { SubagentUser } from "./pages/SubagentUser";
import { Subagents } from "./pages/Subagents";
import { UserDetail } from "./pages/UserDetail";
import { Users } from "./pages/Users";
import { Tickets } from "./pages/Tickets";
import { TicketDetail } from "./pages/TicketDetail";
import { Usage } from "./pages/Usage";
import { Security } from "./pages/Security";
import { Seats } from "./pages/Seats";
import { ExtraUsage } from "./pages/ExtraUsage";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <Overview /> },
      { path: "connections", element: <Connections /> },
      { path: "personal", element: <Personal /> },
      { path: "users", element: <Users /> },
      { path: "users/:email", element: <UserDetail /> },
      { path: "sessions", element: <Sessions /> },
      { path: "sessions/:id", element: <SessionDetail /> },
      { path: "usage", element: <Usage /> },
      { path: "findings", element: <Findings /> },
      { path: "skills", element: <Skills /> },
      { path: "skills/:name", element: <SkillDetail /> },
      { path: "subagents", element: <Subagents /> },
      { path: "subagents/types/:type", element: <SubagentType /> },
      { path: "subagents/users/:email", element: <SubagentUser /> },
      { path: "repos", element: <Repos /> },
      { path: "repos/:repo", element: <RepoDetail /> },
      { path: "pull-requests/:prUrl", element: <PullRequestDetail /> },
      { path: "tickets", element: <Tickets /> },
      { path: "tickets/:key", element: <TicketDetail /> },
      { path: "impact", element: <Impact /> },
      { path: "mcp-health", element: <Mcp /> },
      { path: "mcp-health/:server", element: <McpDetail /> },
      { path: "cowork", element: <Cowork /> },
      {
        path: "security",
        element: (
          <RequireSecurity>
            <Security />
          </RequireSecurity>
        ),
      },
      {
        path: "seats",
        element: (
          <RequireAdmin>
            <Seats />
          </RequireAdmin>
        ),
      },
      {
        path: "extra-usage",
        element: (
          <RequireAdmin>
            <ExtraUsage />
          </RequireAdmin>
        ),
      },
    ],
  },
];
