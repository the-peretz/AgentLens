import { useState } from "react";
import { AlertTriangle, X } from "lucide-react";

export interface LiveBannerProps {
  visible: boolean;
}

/**
 * Amber degradation banner shown when a payload's `live_unavailable` is true.
 * Dismissal is per-mount only (component-local state, not persisted) — a
 * fresh mount (e.g. navigating away and back) shows it again if still
 * degraded, per DESIGN-NOTES §3.
 */
export function LiveBanner({ visible }: LiveBannerProps) {
  const [dismissed, setDismissed] = useState(false);

  if (!visible || dismissed) return null;

  return (
    <div
      role="alert"
      className="flex items-center gap-2.5 bg-warning-bg px-6 py-[9px] text-[12.5px] text-warning"
    >
      <AlertTriangle size={14} strokeWidth={1.6} className="flex-none" />
      <span className="flex-1">
        Live data temporarily unavailable — showing daily rollups
      </span>
      <button
        type="button"
        onClick={() => setDismissed(true)}
        aria-label="Dismiss"
        className="flex-none text-warning hover:opacity-70"
      >
        <X size={14} strokeWidth={1.6} />
      </button>
    </div>
  );
}
