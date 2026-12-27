import { createContext, useContext, useEffect } from "react";

export interface PageHeader {
  title: string;
  /** Optional small pill/badge next to the title (e.g. Users: "118 active"). */
  pill?: string;
}

export interface PageHeaderContextValue {
  header: PageHeader | null;
  setHeader: (header: PageHeader | null) => void;
}

export const PageHeaderContext = createContext<PageHeaderContextValue | null>(
  null,
);

/** Read-only access to the current page header, used by the Topbar. */
export function usePageHeader(): PageHeader | null {
  const ctx = useContext(PageHeaderContext);
  if (!ctx) {
    throw new Error("usePageHeader must be used within a PageHeaderProvider");
  }
  return ctx.header;
}

/**
 * Called by a page component to set the Topbar's title (and optional pill).
 * Sets on mount/whenever `title`/`pill` change, clears on unmount so
 * navigating away doesn't leave a stale title showing.
 */
export function usePageTitle(title: string, pill?: string): void {
  const ctx = useContext(PageHeaderContext);
  if (!ctx) {
    throw new Error("usePageTitle must be used within a PageHeaderProvider");
  }
  const { setHeader } = ctx;

  useEffect(() => {
    setHeader({ title, pill });
    return () => setHeader(null);
  }, [setHeader, title, pill]);
}
