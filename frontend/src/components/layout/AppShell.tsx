import { Outlet, useLocation } from "react-router";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";
import { PageHeaderProvider } from "./PageHeaderContext";
import { ErrorBoundary } from "./ErrorBoundary";
import { ViewerProvider } from "../../lib/ViewerProvider";

/**
 * Root layout: sidebar + topbar shell wrapping every route via <Outlet/>.
 * Individual pages own their own LiveBanner({visible}) placement (its
 * visibility depends on page-specific query data), so it is rendered inside
 * each page rather than unconditionally here. PageHeaderProvider lets each
 * routed page set the Topbar's title/pill via usePageTitle without prop
 * drilling through AppShell.
 */
export function AppShell() {
  const { pathname } = useLocation();

  return (
    <ViewerProvider>
      <PageHeaderProvider>
        {/* WCAG 2.4.1 Bypass Blocks: the sidebar nav, date presets, refresh and
            theme toggle are 17 tab stops that repeat on every route before any
            page content. Visually hidden until focused. */}
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:border focus:border-hairline focus:bg-card focus:px-3 focus:py-2 focus:text-[12px] focus:font-medium focus:text-primary"
        >
          Skip to main content
        </a>
        <div className="flex min-h-screen bg-surface text-primary">
          <Sidebar />
          <div className="flex min-w-0 flex-1 flex-col">
            <Topbar />
            {/* No max-width/centering here: design/claude-design/*.dc.html's
                <main> is `width:100%` with a per-route max-width and no
                auto-margin (flush against the sidebar, not centered in the
                viewport) — each page sets its own max-width on its root
                element to match its mockup. */}
            <main
              id="main-content"
              tabIndex={-1}
              className="flex w-full flex-1 flex-col gap-4 px-6 pb-8 pt-5"
            >
              {/* Inner boundary: a throw in a routed page's render must not
                  take the Sidebar/Topbar down with it — only <main>'s content
                  degrades to the fallback. Keyed on the path so navigating to
                  another route clears the error: this boundary lives in a layout
                  route that does NOT remount between children, so without the
                  reset one page's throw would strand every route on the
                  fallback until a manual browser reload. */}
              <ErrorBoundary resetKey={pathname}>
                <Outlet />
              </ErrorBoundary>
            </main>
          </div>
        </div>
      </PageHeaderProvider>
    </ViewerProvider>
  );
}
