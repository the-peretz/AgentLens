import { classify } from "./classify.js";
import { utcToday, windowStart } from "./dates.js";

const CLAUDE_ORIGIN = "https://claude.ai";
const WINDOWS = [30, 60, 90];

function responseData(response, text) {
  return {
    status: response.status,
    contentType: response.headers?.get?.("content-type"),
    url: response.url ?? "",
    text,
  };
}

function scrubServerResult(value, token) {
  if (!token) return value;
  if (typeof value === "string") return value.split(token).join("[redacted]");
  if (Array.isArray(value))
    return value.map((item) => scrubServerResult(item, token));
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value).map(([key, item]) => [
        key,
        scrubServerResult(item, token),
      ]),
    );
  return value;
}

function stateForDashboard(response, text, tokenUsed = false) {
  const contentType = response.headers?.get?.("content-type") ?? "";
  if (tokenUsed && response.status === 401)
    return { state: "bad_token", service: "dashboard" };
  if (tokenUsed && response.status === 503) {
    let detail;
    try {
      detail = JSON.parse(text).detail;
    } catch {
      detail = undefined;
    }
    if (detail === "ingest disabled")
      return { state: "ingest_disabled", service: "dashboard" };
  }
  if (
    tokenUsed &&
    response.status === 403 &&
    contentType.toLowerCase().includes("text/html")
  )
    return {
      state: "ingest_disabled",
      service: "dashboard",
      detail: "ingest route not reachable",
    };
  if (
    response.type === "opaqueredirect" ||
    response.status === 302 ||
    (response.status === 403 && contentType.toLowerCase().includes("text/html"))
  ) {
    return { state: "needs_login", service: "dashboard" };
  }
  if (response.status === 429 || response.status >= 500)
    return {
      state: "unavailable",
      detail: `HTTP ${response.status}`,
      service: "dashboard",
    };
  if (!response.ok) {
    let detail;
    try {
      detail = JSON.parse(text).detail;
    } catch {
      detail = undefined;
    }
    return {
      state: "bad_format",
      ...(detail === undefined ? {} : { detail }),
      service: "dashboard",
    };
  }
  return { state: "uploaded", service: "dashboard" };
}

function formData(fileText, filename, fields) {
  const body = new FormData();
  body.append("file", new Blob([fileText], { type: "text/csv" }), filename);
  for (const [name, value] of Object.entries(fields)) body.append(name, value);
  return body;
}

export async function runSync({
  fetch,
  orgs,
  dashboardOrigin,
  now,
  sliceEnabled,
  onResult,
  ingestToken,
}) {
  const token = typeof ingestToken === "string" ? ingestToken.trim() : "";
  const tokenUsed = token.length > 0;
  const today = utcToday(now);
  const results = [];

  for (const org of orgs) {
    const seatsName = (org.seatsName ?? "").trim();
    const extraUsageName = (org.extraUsageName ?? "").trim();
    let stopped = false;
    const record = async (step, value) => {
      results.push({ orgUuid: org.uuid, step, ...value });
      await onResult?.(results.at(-1), [...results]);
      if (value.state !== "uploaded" && value.state !== "unmapped")
        stopped = true;
    };
    const getClaude = async (step, path, kind) => {
      let response;
      try {
        response = await fetch(
          `${CLAUDE_ORIGIN}/api/organizations/${org.uuid}/${path}`,
          { credentials: "include" },
        );
        const text = await response.text();
        const classified = classify(responseData(response, text), kind);
        if (classified.state !== "ok") {
          await record(
            step,
            scrubServerResult(
              { ...classified, service: "claude" },
              tokenUsed ? token : "",
            ),
          );
          return null;
        }
        return text;
      } catch {
        await record(step, { state: "network_error", service: "claude" });
        return null;
      }
    };
    const postDashboard = async (step, path, init) => {
      try {
        const response = await fetch(`${dashboardOrigin}${path}`, {
          ...init,
          ...(tokenUsed
            ? {
                credentials: "omit",
                headers: { ...init.headers, Authorization: `Bearer ${token}` },
              }
            : { credentials: "include" }),
          redirect: "manual",
        });
        const text = await response.text();
        const result = scrubServerResult(
          stateForDashboard(response, text, tokenUsed),
          tokenUsed ? token : "",
        );
        await record(step, result);
      } catch {
        await record(step, { state: "network_error", service: "dashboard" });
      }
    };

    if (!seatsName) {
      await record("seats", { state: "unmapped" });
    } else if (!stopped) {
      const text = await getClaude("seats", "members/export", "members");
      if (text !== null && !stopped) {
        const body = formData(text, "members.csv", {
          org_name: seatsName,
          org_uuid: org.uuid,
          commit: "true",
        });
        await postDashboard(
          "seats",
          tokenUsed ? "/api/ingest/seats" : "/api/seats/upload",
          {
            method: "POST",
            body,
          },
        );
      }
    }

    const windows = [...WINDOWS, ...(sliceEnabled ? [1] : [])];
    for (const days of windows) {
      const step = `activity:${days === 1 ? "1" : days}`;
      if (stopped) break;
      if (!extraUsageName) {
        await record(step, { state: "unmapped" });
        continue;
      }
      const start =
        days === 1 ? windowStart(today, 2) : windowStart(today, days);
      const path = `analytics/activity/users/export?start_date=${start}&sort=chats&order=desc`;
      const text = await getClaude(step, path, "activity");
      if (text !== null && !stopped) {
        const body = formData(text, "activity.csv", {
          org_name: extraUsageName,
          window_days: String(days),
          commit: "true",
        });
        await postDashboard(
          step,
          tokenUsed ? "/api/ingest/extra-usage" : "/api/extra-usage/upload",
          {
            method: "POST",
            body,
          },
        );
      }
    }

    if (stopped) continue;
    if (!extraUsageName) {
      await record("budget", { state: "unmapped" });
      continue;
    }
    const text = await getClaude("budget", "overage_spend_limit", "budget");
    if (text !== null && !stopped) {
      let payload;
      try {
        payload = JSON.parse(text);
      } catch {
        await record("budget", {
          state: "bad_format",
          detail: "Budget response is not valid JSON",
          service: "claude",
        });
        continue;
      }
      await postDashboard(
        "budget",
        tokenUsed ? "/api/ingest/budget" : "/api/extra-usage/budget",
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ org_name: extraUsageName, payload }),
        },
      );
    }
  }

  return results;
}
