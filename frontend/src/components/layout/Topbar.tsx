import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useLocation } from "react-router";
import { useDateRange } from "../../lib/useDateRange";
import { fmtRelative, initials, hueFromEmail } from "../../lib/format";
import { DateRangePicker } from "./DateRangePicker";
import { ThemeToggle } from "./ThemeToggle";
import { usePageHeader } from "../../lib/usePageHeader";

import { useViewer } from "../../lib/viewer";

type RangeControl = "custom" | "presets" | "none";

function rangeControlForPath(pathname: string): RangeControl {
  if (pathname === "/" || pathname === "/users" || pathname === "/telemetry-coverage") return "custom";
  if (
    pathname === "/sessions" ||
    pathname === "/usage" ||
    pathname === "/skills" ||
    pathname.startsWith("/skills/") ||
    pathname === "/subagents" ||
    pathname.startsWith("/subagents/") ||
    pathname === "/repos" ||
    pathname.startsWith("/repos/") ||
    pathname === "/impact" ||
    pathname === "/pull-requests" ||
    pathname === "/tickets" ||
    pathname === "/mcp-health" ||
    pathname === "/cowork" ||
    pathname.startsWith("/users/")
  ) {
    return "presets";
  }
  return "none";
}

/** Re-renders every 30s purely so the "Updated Nm ago" caption stays fresh. */
function useNowTick(intervalMs = 30_000): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

export function Topbar() {
  const { pathname } = useLocation();
  const range = useDateRange();
  const queryClient = useQueryClient();
  const now = useNowTick();
  const [lastUpdated, setLastUpdated] = useState(() => new Date());
  const header = usePageHeader();

  function handleRefresh() {
    void queryClient.invalidateQueries();
    setLastUpdated(new Date());
  }

  const { email, demo } = useViewer();
  const identity = email ?? "Viewer";
  const hue = hueFromEmail(identity);
  const rangeControl = rangeControlForPath(pathname);

  return (
    <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center gap-2 border-b border-hairline bg-card px-3 py-2 lg:gap-3 lg:px-6">
      <div className="flex min-w-0 flex-1 items-center gap-2">
        {header && (
          <>
            <h1 className="truncate text-[15px] font-semibold text-primary">
              {header.title}
            </h1>
            {header.pill && (
              <span className="flex-none rounded-full border border-hairline bg-card-alt px-2 py-0.5 text-[11px] font-medium text-muted">
                {header.pill}
              </span>
            )}
          </>
        )}
      </div>

      {demo && pathname !== "/personal" && <span className="text-xs text-accent">Synthetic data</span>}
      {rangeControl !== "none" && (
        <div className="max-lg:order-last max-lg:w-full max-lg:flex max-lg:justify-end">
          <DateRangePicker
            range={range}
            showCustomRange={rangeControl === "custom"}
          />
        </div>
      )}

      <div className="flex items-center gap-2 text-[12px] text-faint">
        <span className="hidden lg:inline">Updated {fmtRelative(lastUpdated.toISOString(), now)}</span>
        <button
          type="button"
          onClick={handleRefresh}
          aria-label="Refresh data"
          className="flex h-[26px] w-[26px] items-center justify-center rounded-[7px] border border-hairline text-muted hover:text-primary"
        >
          <RefreshCw size={13} strokeWidth={1.6} />
        </button>
      </div>

      <ThemeToggle />

      <div
        className="hidden sm:flex h-[26px] w-[26px] flex-none items-center justify-center rounded-full text-[10.5px] font-semibold"
        style={{ background: `hsl(${hue} 45% 32%)`, color: "#dff2f8" }}
        title={identity}
      >
        {initials(identity)}
      </div>
    </header>
  );
}
