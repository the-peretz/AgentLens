import type { ReactNode } from "react";
import { ShieldAlert } from "lucide-react";
import { useViewer } from "../../lib/viewer";

export function RequireAdmin({ children }: { children: ReactNode }) {
  const { isAdmin, isLoading } = useViewer();
  if (isLoading) return null;
  if (!isAdmin) {
    return (
      <div className="flex flex-col items-center gap-3 py-24 text-center">
        <ShieldAlert size={28} strokeWidth={1.4} className="text-faint" />
        <h1 className="text-[15px] font-semibold text-primary">Admins only</h1>
        <p className="max-w-sm text-[13px] text-muted">
          This page shows cost data that is restricted to dashboard admins.
        </p>
      </div>
    );
  }
  return <>{children}</>;
}
