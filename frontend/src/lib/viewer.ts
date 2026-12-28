import { createContext, useContext } from "react";

export interface ViewerState {
  email: string | null;
  /** False while /api/me is loading — cost UI hides rather than flashes. */
  isAdmin: boolean;
  /** Security-team allow-list membership; false while loading. Admins do not inherit it. */
  isSecurity: boolean;
  demo: boolean;
  signals?: string[];
  signalsFailed?: boolean;
  /**
   * True until /api/me has produced its first result (success or final
   * error) — including through the whole default 3-retry backoff sequence.
   * Backed by React Query's `isPending`, not `isLoading`: v5 defines
   * `isLoading` as `isPending && isFetching`, and `isFetching` goes false
   * during the gap between retry attempts. Gating on `isLoading` would flap
   * this back to false mid-retry — a consumer keying a query on `isAdmin`
   * (as Users.tsx does) would mount with the wrong value, fire a request,
   * then unmount/remount once the retry sequence resolves.
   */
  isLoading: boolean;
}

/** Exported for ViewerProvider; consumers should go through useViewer. */
export const ViewerContext = createContext<ViewerState>({
  email: null,
  isAdmin: false,
  isSecurity: false,
  demo: false,
  isLoading: true,
});

export function useViewer(): ViewerState {
  return useContext(ViewerContext);
}
