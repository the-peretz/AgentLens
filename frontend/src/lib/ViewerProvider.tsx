import type { ReactNode } from "react";
import { useMe } from "../api/hooks";
import { ViewerContext } from "./viewer";

export function ViewerProvider({ children }: { children: ReactNode }) {
  const me = useMe();
  return (
    <ViewerContext.Provider
      value={{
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
