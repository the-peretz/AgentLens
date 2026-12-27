import { useMemo, useState, type ReactNode } from "react";
import { PageHeaderContext, type PageHeader } from "../../lib/usePageHeader";

/**
 * Provides the current page's title/pill to the Topbar (DESIGN-NOTES §3: a
 * 15px/600 title at the left, optional per-page pill, where the flex-1
 * spacer previously sat). Wraps the routed content inside AppShell so every
 * page can call `usePageTitle` (from `lib/usePageHeader`) without prop
 * drilling.
 */
export function PageHeaderProvider({ children }: { children: ReactNode }) {
  const [header, setHeader] = useState<PageHeader | null>(null);
  const value = useMemo(() => ({ header, setHeader }), [header]);
  return (
    <PageHeaderContext.Provider value={value}>
      {children}
    </PageHeaderContext.Provider>
  );
}
