import type { ReactNode } from "react";

export interface CardProps {
  title?: ReactNode;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}

/**
 * Flat card container per DESIGN-NOTES §1: `--panel` background, 1px hairline
 * border, 10px radius, no shadow. `title`/`actions` render an optional header
 * row (e.g. "Cost trend" + a "View usage →" link on the right) matching the
 * mockups' `display:flex;align-items:baseline` header pattern.
 */
export function Card({ title, actions, className, children }: CardProps) {
  return (
    <div
      className={[
        "flex flex-col gap-3 rounded-card border border-hairline bg-card p-4",
        className ?? "",
      ].join(" ")}
    >
      {(title || actions) && (
        <div className="flex items-baseline gap-2.5">
          {title && (
            <span className="text-[13px] font-semibold text-primary">
              {title}
            </span>
          )}
          <div className="flex-1" />
          {actions}
        </div>
      )}
      {children}
    </div>
  );
}
