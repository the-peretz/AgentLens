import { runSync } from "./sync.js";
import { utcToday } from "./dates.js";
import { DASHBOARD_ORIGIN } from "./config.js";
import { isStaleRun } from "./stale-run.js";
import { explain, summarize } from "./status.js";

const ALARM_NAME = "daily-sync";
let inflight = null;

function nextSevenLocal() {
  const next = new Date();
  next.setHours(7, 0, 0, 0);
  if (next <= new Date()) next.setDate(next.getDate() + 1);
  return next.getTime();
}

async function readConfig() {
  const { config } = await chrome.storage.local.get("config");
  return {
    orgs: Array.isArray(config?.orgs) ? config.orgs : [],
    sliceEnabled: config?.sliceEnabled ?? false,
  };
}

async function ensureAlarm() {
  const alarm = await chrome.alarms.get(ALARM_NAME);
  if (!alarm)
    await chrome.alarms.create(ALARM_NAME, {
      when: nextSevenLocal(),
      periodInMinutes: 1440,
    });
}

async function reportFailure(title, message) {
  await chrome.action.setBadgeBackgroundColor({ color: "#c62828" });
  await chrome.action.setBadgeText({ text: "!" });
  await chrome.notifications.create("daily-sync-failure", {
    type: "basic",
    iconUrl: chrome.runtime.getURL("notification.png"),
    title,
    message,
  });
}

function maybeRun(force = false) {
  if (inflight) return inflight;
  inflight = (async () => {
    const today = utcToday(new Date());
    const stored = await chrome.storage.local.get([
      "runStartedAt",
      "lastRunDate",
    ]);
    if (isStaleRun(stored)) {
      await reportFailure(
        "Claude Admin Sync needs attention",
        "Previous run did not finish",
      );
      await chrome.storage.local.remove("runStartedAt");
    }
    if (!force && stored.lastRunDate === today) return;
    const runStartedAt = new Date().toISOString();
    await chrome.storage.local.set({ runStartedAt, syncProgress: [] });
    await chrome.action.setTitle({ title: "Syncing…" });
    const config = await readConfig();
    const { ingestToken } = await chrome.storage.local.get("ingestToken");
    let results = await runSync({
      fetch: globalThis.fetch.bind(globalThis),
      orgs: config.orgs,
      dashboardOrigin: DASHBOARD_ORIGIN,
      now: new Date(),
      sliceEnabled: config.sliceEnabled,
      ingestToken,
      onResult: async (_item, progress) => {
        await chrome.storage.local.set({
          syncProgress: { runStartedAt, results: progress },
        });
      },
    });
    if (!config.orgs.length)
      results = [
        {
          orgUuid: "",
          step: "mapping",
          state: "error",
          detail: "No orgs mapped — open the options page",
        },
      ];
    const failures = results.filter((item) => item.state !== "uploaded");
    const previous = await chrome.storage.local.get("lastSuccessByOrg");
    const lastSuccessByOrg = { ...(previous.lastSuccessByOrg ?? {}) };
    for (const org of config.orgs) {
      const orgResults = results.filter((item) => item.orgUuid === org.uuid);
      if (
        orgResults.length &&
        orgResults.every((item) => item.state === "uploaded")
      )
        lastSuccessByOrg[org.uuid] = new Date().toISOString();
    }
    await chrome.storage.local.set({
      lastRunDate: today,
      lastResults: results,
      lastRunFinishedAt: new Date().toISOString(),
      lastSuccessByOrg,
    });
    await chrome.storage.local.remove("runStartedAt");
    const titleState = await chrome.storage.local.get([
      "lastResults",
      "lastRunFinishedAt",
      "lastRunDate",
    ]);
    await chrome.action.setTitle({
      title: summarize({
        ...titleState,
        orgs: config.orgs,
        sliceEnabled: config.sliceEnabled,
      }).headline,
    });
    if (failures.length) {
      await chrome.action.setBadgeBackgroundColor({ color: "#c62828" });
      await chrome.action.setBadgeText({ text: "!" });
      const lines = failures.slice(0, 3).map((item) => {
        const org = config.orgs.find(
          (candidate) => candidate.uuid === item.orgUuid,
        );
        const label = org?.label?.trim() || item.orgUuid;
        return `${label || "Organization"}: ${explain(item).title} — ${explain(item).action}`;
      });
      if (failures.length > 3) lines.push(`+${failures.length - 3} more`);
      chrome.notifications
        .create("daily-sync-results", {
          type: "basic",
          iconUrl: chrome.runtime.getURL("notification.png"),
          title: `Claude Admin Sync — ${failures.length} issue(s)`,
          message: lines.join("\n"),
        })
        .catch((error) =>
          console.error("Could not create sync notification", error),
        );
    } else {
      await chrome.action.setBadgeText({ text: "" });
    }
  })()
    .catch(async (error) => {
      console.error("Claude Admin Sync crashed", error);
      const detail = error instanceof Error ? error.message : String(error);
      await chrome.storage.local.remove("runStartedAt");
      await chrome.action.setTitle({
        title: "❌ Previous run did not finish — click Run now to retry",
      });
      await reportFailure("Claude Admin Sync crashed", detail);
    })
    .finally(() => {
      inflight = null;
    });
  return inflight;
}

chrome.runtime.onInstalled.addListener(() => {
  void ensureAlarm().catch((error) =>
    console.error("Could not ensure daily alarm", error),
  );
});
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM_NAME) void maybeRun();
});
chrome.runtime.onStartup.addListener(async () => {
  await ensureAlarm().catch((error) =>
    console.error("Could not ensure daily alarm", error),
  );
  void maybeRun();
});
chrome.runtime.onMessage.addListener((message) => {
  if (message === "run-now") void maybeRun(true);
});
chrome.action.onClicked.addListener(() => chrome.runtime.openOptionsPage());
