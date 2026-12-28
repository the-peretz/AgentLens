import type { ReactNode } from "react";
import { useMe, useSignals } from "../api/hooks";
import { ViewerContext } from "./viewer";

export function ViewerProvider({ children }: { children: ReactNode }) {
  const me = useMe();
  const signals = useSignals(!!me.data && !me.data.demo);
  return (
    <ViewerContext.Provider
      value={{
        signals: signals.data,
        signalsFailed: me.isError || signals.isError,
        demo: me.data?.demo ?? false,
        email: typeof me.data?.email === "string" ? me.data.email : null,
        isAdmin: me.data?.is_admin ?? false,
        isSecurity: me.data?.is_security ?? false,
        isLoading: me.isPending,
      }}
    >
      {children}
    </ViewerContext.Provider>
  );
}
