import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router";
import App from "./App.tsx";
import { initTheme } from "./lib/theme.ts";
import { ErrorBoundary } from "./components/layout/ErrorBoundary.tsx";
import "./styles/globals.css";

initTheme();

const queryClient = new QueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Outer boundary: catches a throw in the shared chrome itself
        (Sidebar/Topbar), which sits outside AppShell's inner boundary — a
        chrome-level throw still degrades to a readable, shell-styled
        fallback instead of a blank document. */}
    <ErrorBoundary fullScreen>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </ErrorBoundary>
  </StrictMode>,
);
