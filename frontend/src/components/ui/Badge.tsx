import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "success" | "danger" | "warning" | "accent";

export interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-card-alt text-muted border-hairline",
  success: "bg-success-bg text-success border-transparent",
  danger: "bg-danger-bg text-danger border-transparent",
  warning: "bg-warning-bg text-warning border-transparent",
  accent: "bg-accent-bg text-accent border-transparent",
};

/** Pill badge — used for transport/status/tier chips throughout the tables (DESIGN-NOTES §1, §4). */
export function Badge({ tone = "neutral", children, className }: BadgeProps) {
  return (
    <span
      className={[
        "inline-flex items-center whitespace-nowrap rounded-full border px-2 py-0.5 text-[10.5px] font-semibold",
        TONE_CLASSES[tone],
        className ?? "",
      ].join(" ")}
    >
      {children}
    </span>
  );
}
