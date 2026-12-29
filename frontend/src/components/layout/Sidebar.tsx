import { useCallback, useEffect, useState } from "react";
import { NavLink, useSearchParams } from "react-router";
import {
  Activity,
  Building2,
  ChevronLeft,
  ChevronRight,
  DollarSign,
  GitBranch,
  GitPullRequest,
  LayoutGrid,
  Lightbulb,
  Monitor,
  Network,
  Plug,
  Settings,
  ShieldCheck,
  Sparkles,
  Target,
  Terminal,
  Ticket,
  UserCog,
  FileChartColumn,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { initials } from "../../lib/format";
import { useTelemetry } from "../../lib/telemetry";
import { useViewer } from "../../lib/viewer";

const STORAGE_KEY = "sidebar-collapsed";

/**
 * Derives a display name from an email's local part, e.g.
 * "alex.kim@example.org" -> "Alex Kim". Falls back to "Signed in"
 * when no email is available yet (viewer still loading, or /api/me
 * produced none).
 */
function displayNameFromEmail(email: string | null): string {
  if (!email) return "Signed in";
  const local = email.split("@")[0] ?? "";
  const segments = local
    .split(".")
    .filter(Boolean)
    .map((s) => s.slice(0, 1).toUpperCase() + s.slice(1));
  return segments.length > 0 ? segments.join(" ") : "Signed in";
}

interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  /** Matched with `end` so parent routes (e.g. "/") don't stay active on child routes. */
  end?: boolean;
  /**
   * Whether this route reads `?group=` (Overview, Users, Sessions, Seat
   * Adoption). ONLY these routes carry the group param across a sidebar
   * nav click -- every other route ignores `?group=` entirely, and
   * carrying it there would leave the URL saying `group=eng-platform`
   * while the page renders fleet-wide numbers, which is the exact
   * silently-wrong-number failure this whole feature exists to prevent.
   * A side effect: navigating Overview(group) -> Usage -> Users drops the
   * filter via the Usage detour; accepted, since Usage has no group
   * support to preserve it through anyway.
   */
  groupAware?: boolean;
}

interface NavGroup {
  label: string | null;
  items: NavItem[];
}

const publicTour = import.meta.env.MODE === "tour";

const NAV_GROUPS: NavGroup[] = [
  {
    label: null,
    items: [
      {
        label: "Overview",
        href: "/",
        icon: LayoutGrid,
        end: true,
        groupAware: true,
      },
    ],
  },
  {
    label: "Activity",
    items: [
      { label: "Users", href: "/users", icon: Users, groupAware: true },
      {
        label: "Sessions",
        href: "/sessions",
        icon: Terminal,
        groupAware: true,
      },
      ...(publicTour ? [] : [
      { label: "Personal usage", href: "/personal", icon: FileChartColumn },
      { label: "Telemetry Coverage", href: "/telemetry-coverage", icon: Activity },
      { label: "Connections", href: "/connections", icon: Settings },
      ]),
      { label: "Desktop", href: "/cowork", icon: Monitor },
    ],
  },
  {
    label: "Cost",
    items: [{ label: "Usage", href: "/usage", icon: DollarSign }],
  },
  {
    label: "Insights",
    items: [
      { label: "Findings", href: "/findings", icon: Lightbulb },
      { label: "Skills", href: "/skills", icon: Sparkles },
      {
        label: "Subagents",
        href: "/subagents",
        icon: Network,
        groupAware: true,
      },
      { label: "Repos & Context", href: "/repos", icon: GitBranch },
      { label: "Pull Requests", href: "/pull-requests", icon: GitPullRequest },
      { label: "Impact", href: "/impact", icon: Target },
      { label: "Tickets", href: "/tickets", icon: Ticket, groupAware: true },
      { label: "MCP Health", href: "/mcp-health", icon: Plug },
    ],
  },
  {
    label: "Security",
    items: [
      {
        label: "Security",
        href: "/security",
        icon: ShieldCheck,
        groupAware: true,
      },
    ],
  },
  {
    label: "Admin",
    items: [
      {
        label: "Workspace",
        href: "/workspace",
        icon: Building2,
      },
      {
        label: "Seat Adoption",
        href: "/seats",
        icon: UserCog,
        groupAware: true,
      },
      { label: "Extra Usage", href: "/extra-usage", icon: Wallet },
    ],
  },
];

function readStoredCollapsed(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function Sidebar() {
  const { email, isAdmin, isSecurity, demo } = useViewer();
  const displayName = displayNameFromEmail(email);
  const [searchParams] = useSearchParams();
  const activeGroup = searchParams.get("group");
  const [storedCollapsed, setCollapsed] = useState<boolean>(() =>
    readStoredCollapsed(),
  );
  const [narrow, setNarrow] = useState(() => window.innerWidth < 768);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 767px)");
    const sync = () => setNarrow(media.matches);
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  const collapsed = storedCollapsed || narrow;

  function destination(item: NavItem) {
    const query = new URLSearchParams();
    if (item.groupAware && activeGroup) query.set("group", activeGroup);
    if (publicTour || item.href === "/telemetry-coverage") {
      for (const name of ["from", "to"]) {
        const value = searchParams.get(name);
        if (value) query.set(name, value);
      }
    }
    return { pathname: item.href, search: query.toString() };
  }
  const { supports } = useTelemetry();
  const visibleGroups = NAV_GROUPS.filter(
    (group) =>
      (group.label !== "Admin" || isAdmin) &&
      (group.label !== "Security" || isSecurity),
  ).map((group) => ({
    ...group,
    items: group.items.filter((item) =>
      supports(item.href) && (item.href !== "/workspace" || (!demo && !publicTour)),
    ),
  })).filter((group) => group.items.length > 0);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, String(storedCollapsed));
    } catch {
    }
  }, [storedCollapsed]);

  const toggleCollapsed = useCallback(() => setCollapsed((c) => !c), []);

  return (
    <nav
      className="sticky top-0 flex h-screen flex-col border-r border-hairline bg-card transition-[width] duration-150"
      style={{
        width: collapsed ? 56 : 216,
        flex: `0 0 ${collapsed ? 56 : 216}px`,
      }}
      aria-label="Primary"
    >
      <div className="flex items-center gap-2.5 px-3.5 pb-3.5 pt-4">
        <div className="flex h-7 w-7 flex-none items-center justify-center rounded-lg border border-hairline bg-accent-bg text-accent">
          <LayoutGrid size={16} strokeWidth={1.6} />
        </div>
        {!collapsed && (
          <div className="flex min-w-0 flex-col gap-px">
            <span className="truncate text-[13px] font-semibold tracking-tight text-primary">
              AgentLens
            </span>
            <span className="truncate text-[10.5px] tracking-wide text-faint">
              {demo ? "SYNTHETIC DEMO" : "SELF-HOSTED"}
            </span>
          </div>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-0.5 overflow-auto px-2.5 py-1">
        {visibleGroups.map((group) => (
          <div key={group.label ?? "root"} className="flex flex-col gap-0.5">
            {group.label && !collapsed && (
              <div className="px-2.5 pb-1 pt-3.5 text-[10.5px] font-semibold uppercase tracking-wider text-faint">
                {group.label}
              </div>
            )}
            {group.items.map((item) => (
              <NavLink
                key={item.href}
                to={destination(item)}
                end={item.end}
                aria-label={item.label}
                title={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  [
                    "relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13px] font-medium no-underline transition-colors",
                    isActive
                      ? "bg-card-alt text-primary ring-1 ring-inset ring-hairline"
                      : "text-muted hover:bg-card-alt hover:text-primary",
                    collapsed ? "justify-center" : "",
                  ].join(" ")
                }
              >
                <item.icon
                  size={16}
                  strokeWidth={1.4}
                  className="flex-none opacity-85"
                />
                {!collapsed && <span>{item.label}</span>}
              </NavLink>
            ))}
          </div>
        ))}
      </div>

      <div className="flex items-center gap-2.5 border-t border-hairline p-2.5">
        <div
          className="flex h-[26px] w-[26px] flex-none items-center justify-center rounded-full text-[10.5px] font-semibold"
          style={{ background: "hsl(196 45% 32%)", color: "#dff2f8" }}
        >
          {initials(displayName)}
        </div>
        {!collapsed && (
          <div className="flex min-w-0 flex-1 flex-col">
            <span className="truncate text-[12px] font-medium text-primary">
              {displayName}
            </span>
            <span className="text-[10.5px] text-faint">
              {publicTour ? "Public demo" : demo ? "Local demo" : isAdmin ? "Admin · SSO" : "Member · SSO"}
            </span>
          </div>
        )}
        <button
          type="button"
          onClick={toggleCollapsed}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-pressed={collapsed}
          className="hidden md:flex h-6 w-6 flex-none items-center justify-center rounded-md text-faint hover:bg-card-alt hover:text-primary"
        >
          {collapsed ? (
            <ChevronRight size={14} strokeWidth={1.4} />
          ) : (
            <ChevronLeft size={14} strokeWidth={1.4} />
          )}
        </button>
      </div>
    </nav>
  );
}
