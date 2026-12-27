import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HashRouter, useLocation, useRoutes, Navigate } from "react-router";
import { useEffect, useRef, useState } from "react";
import { Play, ArrowUpRight, X, Menu } from "lucide-react";
import { analyticsRoutes } from "../src/analyticsRoutes";
import { Sidebar } from "../src/components/layout/Sidebar";
import { ThemeToggle } from "../src/components/layout/ThemeToggle";
import { PageHeaderProvider } from "../src/components/layout/PageHeaderContext";
import { ViewerContext } from "../src/lib/viewer";
import { usePageHeader, usePageTitle } from "../src/lib/usePageHeader";
import { useDateRange } from "../src/lib/useDateRange";
import { initTheme } from "../src/lib/theme";
import { usePullRequests } from "../src/api/hooks";
import { ClaudePrsQuery } from "../src/components/ClaudePrsQuery";
import { ClaudePrsCard } from "../src/components/ClaudePrsCard";
import { ClaudePrsImpactCard } from "../src/components/ClaudePrsImpactCard";
import { period, windows } from "./offline";
import "../src/styles/globals.css";
import "./tour.css";

const repo = "https://github.com/the-peretz/AgentLens";
const tips: Record<string,string> = {
  "/": "Select a group to compare team activity.",
  "/usage": "Compare model costs or switch to a breakdown by user.",
  "/skills": "Open a skill to see who uses it and explore its flow.",
  "/mcp-health": "Select a server to inspect failures and latency.",
  "/security": "Expand a user in the inventory to inspect tools, command families and MCP activity.",
  "/seats": "Compare active and inactive seats across the two sample teams.",
  "/extra-usage": "Explore a fictional 30-day billing report.",
  "/pull-requests": "Open a pull request to trace its sessions, costs, models and tickets.",
  "/sessions": "Switch to history for the selected period. Open a session to see its timeline.",
  "/tickets": "Follow a ticket key to its pull requests and coding sessions.",
  "/users": "Open a user to explore models, projects and pull requests.",
  "/repos": "Select a repository to explore its contributors and pull requests.",
};

function PullRequests() {
  usePageTitle("Pull Requests");
  const prs = usePullRequests(useDateRange());
  return <ClaudePrsQuery query={prs}>{data => <div className="pr-list">
    <ClaudePrsImpactCard data={data} />
    <ClaudePrsCard rows={data.pull_requests} trackingSince={data.tracking_since} showAuthor showRepo />
  </div>}</ClaudePrsQuery>;
}

function Tour() {
  const location = useLocation();
  const {pathname} = location;
  const header = usePageHeader();
  const range = useDateRange();
  const days = period(range.from,range.to);
  const player = useRef<HTMLDialogElement>(null);
  const [open,setOpen] = useState(false);
  const content = useRoutes([...analyticsRoutes,
    {path:"/pull-requests",element:<PullRequests />},
    {path:"*",element:<Navigate to="/" replace />},
  ]);
  useEffect(() => {
    setOpen(false);
    window.scrollTo(0,0);
  }, [location.key]);
  const fixedPeriod = /^\/(extra-usage|sessions\/|tickets\/|pull-requests\/)/.test(pathname);
  return <div className="tour-shell" onKeyDown={e => { if (e.key === "Escape") setOpen(false); }}>
    <aside id="navigation" className={open ? "opened" : ""}><Sidebar /></aside>
    {open && <button className="shade" aria-label="Close navigation" onClick={() => setOpen(false)} />}
    <div className="tour-content">
      <header className="top">
        <button className="menu" aria-controls="navigation" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Menu size={19} /> Menu
        </button>
        <h1>{header?.title || "AgentLens"}</h1>
        <div className="tools">
          <ThemeToggle />
          <button onClick={() => {player.current?.showModal(); void player.current?.querySelector("video")?.play()}}>
            <Play size={14}/> Walkthrough</button>
          <a href={repo}>GitHub <ArrowUpRight size={16}/></a>
        </div>
      </header>
      <main className="tour-main">
        <div className="intro">
          <div><div className="eyebrow">Interactive demo · Synthetic data</div>
            {tips[pathname] && <p>{tips[pathname]}</p>}</div>
          {!fixedPeriod && <div className="period">{windows.map(day =>
            <button key={day} aria-pressed={day===days} onClick={() => range.preset(Number(day))}>{day} days</button>
          )}</div>}
        </div>
        <div className="workspace">{content}</div>
        <footer>Sample period ending {import.meta.env.VITE_TOUR_DATE} · All activity is fictional.
          <a href={repo+"#try-the-demo"}>Self-host AgentLens ↗</a></footer>
      </main>
    </div>
    <dialog ref={player} aria-label="AgentLens walkthrough" onClose={e => e.currentTarget.querySelector("video")?.pause()}>
      <button aria-label="Close walkthrough" onClick={() => player.current?.close()}><X/></button>
      <video controls playsInline preload="none" src="./walkthrough.mp4" aria-label="Silent 27-second tour of activity, skills and MCP health"/>
    </dialog>
  </div>;
}
initTheme();
const query = new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={query}><HashRouter>
    <ViewerContext.Provider value={{demo:true,isAdmin:true,isSecurity:true,isLoading:false,email:"demo@example.org"}}>
      <PageHeaderProvider><Tour/></PageHeaderProvider>
    </ViewerContext.Provider>
  </HashRouter></QueryClientProvider>
);
