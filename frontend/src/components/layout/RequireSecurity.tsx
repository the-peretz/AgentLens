import type { ReactNode } from "react";
import { ShieldAlert } from "lucide-react";
import { useViewer } from "../../lib/viewer";

export function RequireSecurity({ children }: { children: ReactNode }) {
  const { isSecurity, isLoading } = useViewer();
  if (isLoading) return null;
  if (!isSecurity) {
    return (
      <div className="flex flex-col items-center gap-3 py-24 text-center">
        <ShieldAlert size={28} strokeWidth={1.4} className="text-faint" />
        <h1 className="text-[15px] font-semibold text-primary">
          Security team only
        </h1>
        <p className="max-w-sm text-[13px] text-muted">
          This page is restricted to the security team.
        </p>
      </div>
    );
  }
  return <>{children}</>;
}
