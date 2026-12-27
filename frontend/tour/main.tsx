import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HashRouter, Routes, Route, Link, NavLink, useLocation, useParams, Navigate } from "react-router";
import { useEffect, useRef } from "react";
import { Play, ArrowUpRight, X } from "lucide-react";
import { Overview } from "../src/pages/Overview";
import { Skills } from "../src/pages/Skills";
import { SkillDetail } from "../src/pages/SkillDetail";
import { Mcp } from "../src/pages/Mcp";
import { McpDetail } from "../src/pages/McpDetail";
import { Usage } from "../src/pages/Usage";
import { ThemeToggle } from "../src/components/layout/ThemeToggle";
import { PageHeaderProvider } from "../src/components/layout/PageHeaderContext";
import { ViewerContext } from "../src/lib/viewer";
import { usePageHeader, usePageTitle } from "../src/lib/usePageHeader";
import { useDateRange } from "../src/lib/useDateRange";
import { initTheme } from "../src/lib/theme";
import { period, windows } from "./offline";
import sample from "./sample.json";
import "../src/styles/globals.css";
import "./tour.css";

const repo = "https://github.com/the-peretz/AgentLens";
const routes = [
  ["/", "Overview", "Select a group to compare team activity."],
  ["/usage", "Usage", "Compare model costs or switch to a breakdown by user."],
  ["/skills", "Skills", "Open a skill to see who uses it and explore its flow."],
  ["/mcp-health", "MCP Health", "Select a server to inspect failures and latency."],
];

function Member() {
  const { email } = useParams();
  const { from, to } = useDateRange();
  const rows = sample[period(from,to)]["usage/user"].series.filter(r => r.key === email);
  usePageTitle("Sample user");
  if (!rows.length) return <Navigate to="/" replace />;
  return <article className="profile"><Link to="/usage">← Usage</Link><h2>{email}</h2>
    <table><thead><tr><th>Day</th><th>Input tokens</th><th>Output tokens</th><th>Cost</th></tr></thead>
    <tbody>{rows.map(r => <tr key={r.date}><td>{r.date}</td><td>{r.input_tokens.toLocaleString()}</td>
      <td>{r.output_tokens.toLocaleString()}</td><td>${r.cost_usd.toFixed(2)}</td></tr>)}</tbody></table></article>;
}

function Tour() {
  const { pathname, search } = useLocation();
  const header = usePageHeader();
  const range = useDateRange();
  const days = period(range.from,range.to);
  const player = useRef<HTMLDialogElement>(null);
  const tip = routes.find(([path]) => path === pathname)?.[2];
  useEffect(() => { window.scrollTo(0,0); }, [pathname]);
  return <>
    <header className="top">
      <Link to="/" className="brand"><img src="./agentlens.svg" alt="" width="32" />AgentLens</Link>
      <nav>{routes.map(([path,label]) => <NavLink key={path} to={{pathname:path,search}}>{label}</NavLink>)}</nav>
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
          <h1>{header?.title || "AgentLens"}</h1>
          {tip && <p>{tip}</p>}</div>
        <div className="period">{windows.map(day => <button key={day} aria-pressed={day===days}
           onClick={() => range.preset(Number(day))}>{day} days</button>)}</div>
      </div>
      <div className="workspace">
        <Routes>
          <Route path="/" element={<Overview />} /><Route path="/usage" element={<Usage />} />
          <Route path="/skills" element={<Skills />} /><Route path="/skills/:name" element={<SkillDetail />} />
          <Route path="/mcp-health" element={<Mcp />} /><Route path="/mcp-health/:server" element={<McpDetail />} />
          <Route path="/users/:email" element={<Member />} /><Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
      <footer>Sample period ending {sample.date} · All activity is fictional.
        <a href={repo+"#try-the-demo"}>Self-host AgentLens ↗</a></footer>
    </main>
    <dialog ref={player} aria-label="AgentLens walkthrough" onClose={e => e.currentTarget.querySelector("video")?.pause()}>
      <button aria-label="Close walkthrough" onClick={() => player.current?.close()}><X/></button>
      <video controls playsInline preload="none" src="./walkthrough.mp4" aria-label="Silent 27-second tour of activity, skills and MCP health"/>
    </dialog>
  </>;
}
initTheme();
const query = new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={query}><HashRouter>
    <ViewerContext.Provider value={{demo:true,isAdmin:true,isSecurity:false,isLoading:false,email:"demo@example.org"}}>
      <PageHeaderProvider><Tour/></PageHeaderProvider>
    </ViewerContext.Provider>
  </HashRouter></QueryClientProvider>
);
