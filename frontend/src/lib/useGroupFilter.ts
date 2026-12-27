import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router";

export interface GroupFilter {
  /** Current `?group=` value, or `null` when absent ("All groups"). */
  group: string | null;
  /**
   * Sets the `group` URL param. Passing `null` (or the empty string --
   * "All groups" is `<option value="">`) REMOVES the param entirely rather
   * than setting it to `""`, so an unfiltered URL never carries a
   * meaningless `?group=`.
   */
  setGroup(group: string | null): void;
}

/**
 * Reads/writes the global group filter from the URL search params
 * (`?group=`), mirroring `useDateRange`'s shape. Absence means "no filter",
 * matching the backend's `emails is None` convention (never conflate with
 * an empty string).
 */
export function useGroupFilter(): GroupFilter {
  const [searchParams, setSearchParams] = useSearchParams();

  const group = useMemo(() => searchParams.get("group"), [searchParams]);

  const setGroup = useCallback(
    (next: string | null) => {
      setSearchParams((prev) => {
        const nextParams = new URLSearchParams(prev);
        if (!next) {
          nextParams.delete("group");
        } else {
          nextParams.set("group", next);
        }
        return nextParams;
      });
    },
    [setSearchParams],
  );

  return { group, setGroup };
}
