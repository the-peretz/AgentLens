import { DASHBOARD_ORIGIN } from "./config.js";
import { validateOrgs } from "./validate-orgs.js";
import {
  canRunNow,
  explain,
  nextRunText,
  orgChip,
  summarize,
} from "./status.js";

const orgRows = document.querySelector("#orgs");
const message = document.querySelector("#message");
const seatNames = [];
const usageNames = [];
const saveButton = document.querySelector("#save");
const runButton = document.querySelector("#run-now");
const ingestTokenInput = document.querySelector("#ingest-token");
const ingestTokenStatus = document.querySelector("#ingest-token-status");
let state = {
  config: { orgs: [], sliceEnabled: false },
  progress: [],
  lastResults: [],
  runStartedAt: null,
  lastRunDate: null,
  lastRunFinishedAt: null,
  lastSuccessByOrg: {},
  alarmTime: null,
};
let picklistsLoading = true;

function renderIngestTokenStatus(token) {
  ingestTokenStatus.textContent = token
    ? `Upload token: set (ends …${token.slice(-4)})`
    : "Upload token: not set — using your dashboard login";
}

async function loadIngestTokenStatus() {
  const { ingestToken } = await chrome.storage.local.get("ingestToken");
  renderIngestTokenStatus(ingestToken);
}

document
  .querySelector("#save-ingest-token")
  .addEventListener("click", async () => {
    const token = ingestTokenInput.value.trim();
    if (token) await chrome.storage.local.set({ ingestToken: token });
    else await chrome.storage.local.remove("ingestToken");
    ingestTokenInput.value = "";
    renderIngestTokenStatus(token);
  });

document
  .querySelector("#clear-ingest-token")
  .addEventListener("click", async () => {
    await chrome.storage.local.remove("ingestToken");
    ingestTokenInput.value = "";
    renderIngestTokenStatus("");
  });

// The dashboard stores seats names as typed and extra usage names in lowercase.
const seatsKey = (name) => name;
const usageKey = (name) => name.toLowerCase();

function suggest(id, names) {
  document
    .querySelector(`#${id}`)
    .replaceChildren(...names.map((name) => new Option(name, name)));
}

/** A text field with suggestions, so that a new installation can name its
 *  organizations. A hint flags names that would start a new one. */
function orgField(label, listId, names, key, value) {
  const input = document.createElement("input");
  input.setAttribute("list", listId);
  input.setAttribute("aria-label", label);
  input.autocomplete = "off";
  input.placeholder = "Organization name";
  input.value = value;
  const hint = document.createElement("div");
  hint.className = "muted";
  const check = () => {
    const name = key(input.value.trim());
    hint.textContent =
      name && names.length && !names.includes(name)
        ? "New name: starts a separate organization."
        : "";
  };
  input.addEventListener("input", check);
  input.addEventListener("check", check);
  check();
  return [input, hint];
}

function addOrg(org = {}) {
  const row = orgRows.insertRow();
  const uuid = document.createElement("input");
  uuid.className = "uuid";
  uuid.value = org.uuid ?? "";
  uuid.placeholder = "Claude organization UUID";
  uuid.setAttribute("aria-label", "Claude organization UUID");
  const label = document.createElement("input");
  label.value = org.label ?? "";
  label.placeholder = "Organization label";
  label.setAttribute("aria-label", "Organization label");
  const seats = orgField(
    "Seats organization",
    "seats-org-names",
    seatNames,
    seatsKey,
    org.seatsName ?? "",
  );
  const usage = orgField(
    "Extra usage organization",
    "usage-org-names",
    usageNames,
    usageKey,
    org.extraUsageName ?? "",
  );
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "Remove";
  remove.addEventListener("click", () => row.remove());
  for (const controls of [
    [uuid],
    [label],
    seats,
    usage,
    [document.createElement("span")],
    [remove],
  ])
    row.insertCell().append(...controls);
  row.cells[4].className = "status-cell";
  row.cells[4].dataset.uuid = org.uuid ?? "";
}

function currentOrgs() {
  return [...orgRows.rows].map((row) => ({
    uuid: row.cells[0].querySelector("input").value.trim(),
    label: row.cells[1].querySelector("input").value.trim(),
    seatsName: row.cells[2].querySelector("input").value.trim(),
    extraUsageName: row.cells[3].querySelector("input").value.trim(),
  }));
}

async function getOrgNames(path) {
  const response = await fetch(`${DASHBOARD_ORIGIN}${path}`, {
    credentials: "include",
    redirect: "manual",
  });
  if (
    !response.ok ||
    response.type === "opaqueredirect" ||
    response.status >= 300
  )
    throw new Error(
      "Dashboard login required or organization list unavailable. Log in to the dashboard and try again.",
    );
  const body = await response.json();
  if (!Array.isArray(body.orgs))
    throw new Error("Dashboard returned an unexpected organization list.");
  return body.orgs;
}

async function loadPicklists() {
  const results = await Promise.allSettled([
    getOrgNames("/api/seats/orgs"),
    getOrgNames("/api/extra-usage/orgs"),
  ]);
  const errors = [];
  for (const [index, name, label] of [
    [0, seatNames, "Seats"],
    [1, usageNames, "Extra usage"],
  ]) {
    const result = results[index];
    if (result.status === "fulfilled") {
      name.splice(0, name.length, ...result.value);
    } else {
      const detail =
        result.reason instanceof Error
          ? result.reason.message
          : "organization list unavailable.";
      errors.push(`${label}: ${detail}`);
    }
  }
  suggest("seats-org-names", seatNames);
  suggest("usage-org-names", usageNames);
  for (const input of orgRows.querySelectorAll("input[list]"))
    input.dispatchEvent(new Event("check"));
  return errors;
}

async function save() {
  if (picklistsLoading) return false;
  const orgs = currentOrgs();
  if (!orgs.length) {
    message.textContent = "Add at least one organization before saving.";
    return false;
  }
  const validationError = validateOrgs(orgs);
  if (validationError) {
    message.textContent = validationError;
    return false;
  }
  const existing = await chrome.storage.local.get("config");
  const config = {
    orgs,
    sliceEnabled: existing.config?.sliceEnabled ?? false,
  };
  await chrome.storage.local.set({ config });
  state.config = config;
  renderStatus();
  message.textContent = "Mapping saved.";
  return true;
}

function showResults(results = []) {
  const target = document.querySelector("#last-results");
  target.replaceChildren();
  for (const result of results) {
    const org = currentOrgs().find(
      (candidate) => candidate.uuid === result.orgUuid,
    );
    const row = target.insertRow();
    const explanation = explain(result);
    for (const value of [org?.label || result.orgUuid, result.step]) {
      const cell = row.insertCell();
      cell.textContent = value;
    }
    const stateCell = row.insertCell();
    stateCell.className = `tone-${explanation.tone}`;
    stateCell.textContent = `${explanation.title} (${result.state})`;
    const actionCell = row.insertCell();
    actionCell.textContent = explanation.action;
    const detailCell = row.insertCell();
    detailCell.textContent = result.detail ?? "";
  }
}

function renderStatus() {
  const summary = summarize({
    ...state,
    orgs: state.config.orgs,
    sliceEnabled: state.config.sliceEnabled,
  });
  const headline = document.querySelector("#status-headline");
  headline.textContent = summary.headline;
  headline.className = `tone-${summary.phase === "running" ? "running" : summary.phase === "ok" ? "ok" : summary.phase === "partial" ? "warn" : "error"}`;
  const progress = document.querySelector("#sync-progress");
  progress.hidden = summary.phase !== "running";
  progress.max = summary.total;
  progress.value = summary.done;
  document.querySelector("#next-run").textContent = nextRunText(
    state.alarmTime,
  );
  for (const cell of orgRows.querySelectorAll(".status-cell")) {
    const uuid = cell.parentElement.cells[0]
      .querySelector("input")
      .value.trim();
    cell.dataset.uuid = uuid;
    const chip = orgChip(state.lastResults, uuid);
    const success = state.lastSuccessByOrg[uuid];
    cell.replaceChildren();
    const badge = document.createElement("span");
    badge.className = `tone-${chip.tone}`;
    badge.textContent = chip.text;
    cell.append(badge);
    if (success) {
      const last = document.createElement("div");
      last.className = "muted";
      last.textContent = `Last success: ${new Date(success).toLocaleString()}`;
      cell.append(last);
    }
  }
  const permission = canRunNow({
    orgs: currentOrgs(),
    savedOrgs: state.config.orgs,
    running: summary.phase === "running",
  });
  runButton.disabled = !permission.ok;
  document.querySelector("#run-reason").textContent = permission.reason ?? "";
}

async function load() {
  const stored = await chrome.storage.local.get([
    "config",
    "lastResults",
    "syncProgress",
    "runStartedAt",
    "lastRunDate",
    "lastRunFinishedAt",
    "lastSuccessByOrg",
  ]);
  const { config, lastResults } = stored;
  state = {
    ...state,
    ...stored,
    config: {
      orgs: config?.orgs ?? [],
      sliceEnabled: config?.sliceEnabled ?? false,
    },
    progress: stored.syncProgress ?? [],
    lastResults: lastResults ?? [],
    lastSuccessByOrg: stored.lastSuccessByOrg ?? {},
  };
  for (const org of config?.orgs ?? []) addOrg(org);
  showResults(lastResults);
  try {
    const errors = await loadPicklists();
    picklistsLoading = false;
    saveButton.disabled = false;
    if (errors.length) message.textContent = errors.join(" ");
    else message.textContent = "";
    renderStatus();
  } catch (error) {
    picklistsLoading = false;
    saveButton.disabled = false;
    message.textContent =
      error instanceof Error
        ? error.message
        : "Could not load dashboard organizations.";
    renderStatus();
  }
}

saveButton.disabled = true;

document.querySelector("#add-org").addEventListener("click", () => {
  addOrg();
  renderStatus();
});
document.querySelector("#save").addEventListener("click", () => void save());
document.querySelector("#load-orgs").addEventListener("click", async () => {
  try {
    const response = await fetch("https://claude.ai/api/organizations", {
      credentials: "include",
    });
    if (!response.ok)
      throw new Error(
        "Claude login required. Log in to claude.ai and try again.",
      );
    const body = await response.json();
    if (!Array.isArray(body))
      throw new Error("Claude returned an unexpected organization list.");
    const current = new Map(currentOrgs().map((org) => [org.uuid, org]));
    orgRows.replaceChildren();
    for (const org of body.filter((item) => item.raven_type === "team")) {
      const old = current.get(org.uuid);
      addOrg({
        uuid: org.uuid,
        label: org.name,
        seatsName: old?.seatsName,
        extraUsageName: old?.extraUsageName,
      });
    }
    message.textContent =
      "Team organizations loaded. Save the mapping when ready.";
    renderStatus();
  } catch (error) {
    message.textContent =
      error instanceof Error
        ? error.message
        : "Could not load Claude organizations.";
  }
});
runButton.addEventListener("click", async () => {
  if (runButton.disabled) return;
  chrome.runtime.sendMessage("run-now");
});
orgRows.addEventListener("input", renderStatus);
orgRows.addEventListener("change", renderStatus);
orgRows.addEventListener("click", (event) => {
  if (event.target.closest("button")) queueMicrotask(renderStatus);
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  if (changes.ingestToken)
    renderIngestTokenStatus(changes.ingestToken.newValue);
  for (const key of [
    "syncProgress",
    "lastResults",
    "lastRunFinishedAt",
    "runStartedAt",
    "lastRunDate",
    "lastSuccessByOrg",
    "config",
  ])
    if (changes[key]) state[key] = changes[key].newValue;
  if (changes.config)
    state.config = {
      orgs: changes.config.newValue?.orgs ?? [],
      sliceEnabled: changes.config.newValue?.sliceEnabled ?? false,
    };
  if (changes.lastResults)
    state.lastResults = changes.lastResults.newValue ?? [];
  if (changes.syncProgress)
    state.progress = changes.syncProgress.newValue ?? [];
  const liveResults = Array.isArray(state.progress)
    ? state.progress
    : state.progress?.results;
  showResults(liveResults?.length ? liveResults : state.lastResults);
  renderStatus();
});
chrome.alarms.get("daily-sync").then((alarm) => {
  state.alarmTime = alarm?.scheduledTime;
  renderStatus();
});
runButton.disabled = true;
void load();
void loadIngestTokenStatus();
