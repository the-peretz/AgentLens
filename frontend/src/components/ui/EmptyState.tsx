import { Inbox } from "lucide-react";
import type { ReactNode } from "react";

export interface EmptyStateProps {
  label: ReactNode;
  sub?: ReactNode;
  className?: string;
}

/**
 * Centered "nothing here" placeholder — used for a 404 detail page ("No
 * activity for this user in range"), an empty DataTable, or any section with
 * zero rows. Deliberately quiet (faint icon + muted text), no illustration,
 * consistent with the "no gratuitous gradients" brief.
 */
export function EmptyState({ label, sub, className }: EmptyStateProps) {
  return (
    <div
      className={[
        "flex flex-col items-center justify-center gap-2 px-6 py-12 text-center",
        className ?? "",
      ].join(" ")}
    >
      <Inbox size={22} strokeWidth={1.4} className="text-faint" />
      <span className="text-[12.5px] font-medium text-muted">{label}</span>
      {sub && <span className="text-[11px] text-faint">{sub}</span>}
    </div>
  );
}
