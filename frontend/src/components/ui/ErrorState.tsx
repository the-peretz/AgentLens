import { AlertTriangle } from "lucide-react";
import type { ReactNode } from "react";

export interface ErrorStateProps {
  label: ReactNode;
  sub?: ReactNode;
  className?: string;
}


export function ErrorState({ label, sub, className }: ErrorStateProps) {
  return (
    <div
      role="alert"
      className={[
        "flex flex-col items-center justify-center gap-2 px-6 py-12 text-center",
        className ?? "",
      ].join(" ")}
    >
      <AlertTriangle size={22} strokeWidth={1.4} className="text-danger" />
      <span className="text-[12.5px] font-medium text-danger">{label}</span>
      {sub && <span className="text-[11px] text-faint">{sub}</span>}
    </div>
  );
}
