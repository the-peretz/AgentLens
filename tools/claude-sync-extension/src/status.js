export const STEPS_PER_ORG = 5;

export function explain(result = {}) {
  const { state, service, detail } = result;
  if (state === "uploaded")
    return { tone: "ok", title: "Uploaded", action: "" };
  if (state === "bad_token")
    return {
      tone: "error",
      title: "Upload token rejected",
      action:
        "Paste the current upload token on the options page, then click Run now.",
    };
  if (state === "ingest_disabled")
    return {
      tone: "error",
      title: "Dashboard ingest not enabled",
      action:
        "The dashboard's upload token isn't configured yet — clear the token field to use your dashboard login, or finish the ingest rollout.",
    };
  if (state === "needs_login" && service === "claude")
    return {
      tone: "error",
      title: "Logged out of claude.ai",
      action: "Log in to claude.ai in this Chrome, then click Run now.",
    };
  if (state === "needs_login" && service === "dashboard")
    return {
      tone: "error",
      title: "Logged out of the dashboard",
      action: "Open the dashboard, log in with identity provider, then click Run now.",
    };
  if (state === "network_error" && service === "dashboard")
    return {
      tone: "error",
      title: "Can't reach the dashboard",
      action: "Connect to the VPN, then click Run now.",
    };
  if (state === "network_error" && service === "claude")
    return {
      tone: "error",
      title: "Can't reach claude.ai",
      action: "Check your internet connection, then click Run now.",
    };
  if (state === "unmapped")
    return {
      tone: "warn",
      title: "Not mapped",
      action:
        "Choose the Seats org and Extra usage org for this row, then Save mapping.",
    };
  if (state === "empty")
    return {
      tone: "warn",
      title: "Empty export — not uploaded",
      action:
        "claude.ai returned no rows; nothing was uploaded to protect existing data.",
    };
  if (state === "bad_format")
    return {
      tone: "error",
      title: "Unexpected format",
      action: `The claude.ai export or dashboard response changed; the parser may need an update.${detail ? ` Detail: ${detail}` : ""}`,
    };
  if (state === "unavailable")
    return {
      tone: "warn",
      title:
        service === "dashboard"
          ? "Dashboard temporarily unavailable"
          : "claude.ai temporarily unavailable",
      action: "It will retry tomorrow, or click Run now later.",
    };
  return {
    tone: "error",
    title: detail || "Sync failed",
    action: "Open the options page and check the mapping, then click Run now.",
  };
}

const orgLabel = (orgs, uuid) =>
  orgs.find((org) => org.uuid === uuid)?.label?.trim() ||
  uuid ||
  "Organization";
const localTime = (value) =>
  new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });

export function summarize({
  progress = [],
  lastResults = [],
  runStartedAt,
  lastRunDate,
  lastRunFinishedAt,
  orgs = [],
  sliceEnabled = false,
  now = new Date(),
}) {
  const total = orgs.length * (STEPS_PER_ORG + (sliceEnabled ? 1 : 0));
  const progressResults = Array.isArray(progress)
    ? progress
    : (progress?.results ?? []);
  if (!orgs.length)
    return {
      phase: "failed",
      headline: "❌ No orgs mapped — add and save at least one org",
      done: 0,
      total,
    };
  const elapsed = runStartedAt
    ? now.getTime() - new Date(runStartedAt).getTime()
    : Infinity;
  if (runStartedAt && Number.isFinite(elapsed) && elapsed < 15 * 60 * 1000) {
    const done = progressResults.length;
    const last = progressResults.at(-1);
    const label = last
      ? orgLabel(orgs, last.orgUuid)
      : orgLabel(orgs, orgs[0]?.uuid);
    const step = last?.step || "starting";
    return {
      phase: "running",
      headline: `Syncing ${label}: ${step} (${done} of ${total})…`,
      done,
      total,
      current: { label, step },
    };
  }
  if (runStartedAt && Number.isFinite(elapsed))
    return {
      phase: "failed",
      headline: "❌ Previous run did not finish — click Run now to retry",
      done: progressResults.length,
      total,
    };
  if (!lastResults.length)
    return { phase: "never", headline: "No sync has run yet.", done: 0, total };
  const expected = STEPS_PER_ORG + (sliceEnabled ? 1 : 0);
  const mappedResults = lastResults.filter((result) =>
    orgs.some((org) => org.uuid === result.orgUuid),
  );
  const n = mappedResults.length;
  const time = lastRunFinishedAt
    ? localTime(lastRunFinishedAt)
    : localTime(now);
  const complete =
    n > 0 &&
    orgs.every((org) => {
      const items = lastResults.filter((result) => result.orgUuid === org.uuid);
      return (
        items.length === expected &&
        items.every((result) => result.state === "uploaded")
      );
    });
  const uploaded = mappedResults.filter(
    (result) => result.state === "uploaded",
  );
  const attention = new Set(
    mappedResults
      .filter((result) => result.state !== "uploaded" && result.orgUuid)
      .map((result) => result.orgUuid),
  );
  const u = uploaded.length;
  const failed = attention.size;
  if (complete)
    return {
      phase: "ok",
      headline: `✅ Last run ${time} — all ${n} uploads succeeded`,
      done: lastResults.length,
      total,
    };
  if (lastResults.some((result) => result.state === "uploaded"))
    return {
      phase: "partial",
      headline: `⚠️ Last run ${time} — ${u} of ${n} uploaded, ${failed} org(s) need attention`,
      done: lastResults.length,
      total,
    };
  return {
    phase: "failed",
    headline: `❌ Last run ${time} — nothing uploaded`,
    done: lastResults.length,
    total,
  };
}

export function orgChip(results, orgUuid) {
  const items = results.filter((result) => result.orgUuid === orgUuid);
  if (!items.length) return { tone: "neutral", text: "— not run yet" };
  if (
    items.length >= STEPS_PER_ORG &&
    items.every((result) => result.state === "uploaded")
  )
    return { tone: "ok", text: "✅ 5/5" };
  const stopped = items.find((result) => result.state !== "uploaded");
  const explanation = explain(stopped ?? { state: "error" });
  return {
    tone: explanation.tone,
    text:
      explanation.tone === "warn"
        ? `⚠️ stopped at ${stopped.step}`
        : `❌ ${explanation.title}`,
  };
}

export function nextRunText(alarmScheduledTime, now = new Date()) {
  if (!alarmScheduledTime) return "No scheduled run";
  const date = new Date(alarmScheduledTime);
  const weekday = date.toLocaleDateString([], { weekday: "long" });
  const time = date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return `Next scheduled run: ${weekday} ${time}`;
}

export function canRunNow({ orgs = [], savedOrgs = [], running = false }) {
  if (running) return { ok: false, reason: "A sync is already running." };
  if (!orgs.length)
    return { ok: false, reason: "Add and save at least one org." };
  if (
    savedOrgs.some(
      (org) => !org.seatsName?.trim() || !org.extraUsageName?.trim(),
    )
  )
    return {
      ok: false,
      reason:
        "Map every row (Seats org and Extra usage org), then Save mapping.",
    };
  const fields = ["uuid", "label", "seatsName", "extraUsageName"];
  const normalized = (value) => String(value ?? "").trim();
  if (
    orgs.length !== savedOrgs.length ||
    orgs.some((org, index) =>
      fields.some(
        (field) =>
          normalized(org[field]) !== normalized(savedOrgs[index][field]),
      ),
    )
  )
    return { ok: false, reason: "Save your changes before running." };
  return { ok: true };
}
