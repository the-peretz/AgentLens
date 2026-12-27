import { utcToday } from "./dates.js";

export function isStaleRun({ runStartedAt, lastRunDate }) {
  return Boolean(
    runStartedAt && lastRunDate !== utcToday(new Date(runStartedAt)),
  );
}
