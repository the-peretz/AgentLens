import { csvHeader, dataRowCount } from "./csv.js";

export const REQUIRED = {
  members: ["Name", "Email", "Role", "Status", "Seat Tier"],
  activity: [
    "Name",
    "Email",
    "Role",
    "Seat Tier",
    "Last Active",
    "Days Active",
    "Chats",
    "Messages",
    "Projects Created",
    "Projects Used",
    "Pull Requests",
    "Code sessions",
    "File Edits",
    "Cowork Sessions",
    "Cowork Messages",
    "Artifacts Created",
    "Estimated Spend (USD)",
  ],
};

const result = (state, detail) => (detail ? { state, detail } : { state });

export function classify(resp, kind) {
  if (
    resp.url.includes("/login") ||
    resp.status === 401 ||
    resp.status === 403 ||
    (resp.status >= 300 && resp.status < 400)
  ) {
    return result(
      "needs_login",
      "Authentication required or HTML response received",
    );
  }

  if (resp.status === 429 || resp.status >= 500)
    return result("unavailable", `HTTP ${resp.status}`);

  if ((resp.contentType ?? "").toLowerCase().includes("text/html"))
    return result(
      "needs_login",
      "Authentication required or HTML response received",
    );

  if (kind === "budget") {
    let data;
    try {
      data = JSON.parse(resp.text);
    } catch {
      return result("bad_format", "Budget response is not valid JSON");
    }
    if (data === null || typeof data !== "object" || Array.isArray(data))
      return result("bad_format", "Budget response is not a JSON object");
    const missing = ["used_credits", "period"].filter((key) => !(key in data));
    return missing.length
      ? result("bad_format", `Missing required fields: ${missing.join(", ")}`)
      : result("ok");
  }

  const header = csvHeader(resp.text);
  const missing = REQUIRED[kind].filter((column) => !header.includes(column));
  if (missing.length)
    return result(
      "bad_format",
      `Missing required columns: ${missing.join(", ")}`,
    );
  return dataRowCount(resp.text) === 0 ? result("empty") : result("ok");
}
