/**
 * Thin typed fetch wrapper for the `/api/*` backend. All data fetching in the
 * app goes through this module (and `hooks.ts` on top of it) — no raw `fetch`
 * calls in components.
 */

/** Thrown for any non-2xx response. `status` is the HTTP status; `detail` is
 * the backend's error message (verbatim from a 422/404 JSON body when present). */
export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function buildUrl(
  path: string,
  params?: Record<string, string | number | undefined>,
): string {
  if (!params) return path;
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined) continue;
    search.set(key, String(value));
  }
  const qs = search.toString();
  return qs ? `${path}?${qs}` : path;
}

async function extractDetail(res: Response): Promise<string> {
  try {
    const body = (await res.clone().json()) as unknown;
    if (
      body &&
      typeof body === "object" &&
      "detail" in body &&
      typeof (body as { detail: unknown }).detail === "string"
    ) {
      return (body as { detail: string }).detail;
    }
  } catch {
  }
  return res.statusText || `Request failed with status ${res.status}`;
}

/** GETs `path` (with optional query params) and returns the JSON body typed as `T`. */
export async function apiGet<T>(
  path: string,
  params?: Record<string, string | number | undefined>,
): Promise<T> {
  const res = await fetch(buildUrl(path, params));
  if (!res.ok) {
    throw new ApiError(res.status, await extractDetail(res));
  }
  return (await res.json()) as T;
}

/** POSTs a multipart `FormData` body to `path` and returns the parsed JSON body. */
export async function apiUpload<T>(path: string, form: FormData): Promise<T> {
  const res = await fetch(path, { method: "POST", body: form });
  if (!res.ok) {
    throw new ApiError(res.status, await extractDetail(res));
  }
  return (await res.json()) as T;
}

/**
 * Extracts a safe filename from a `Content-Disposition: attachment;
 * filename="…"` header value. Returns `null` when the header is absent or
 * has no parseable filename, so the caller can fall back to its own name.
 *
 * The extracted value is server-controlled text that ends up as
 * `link.download` (effectively a filesystem-adjacent write target), so it is
 * sanitized: any path separator or leading dot is stripped rather than
 * trusted verbatim.
 */
function filenameFromContentDisposition(header: string | null): string | null {
  if (!header) return null;
  const match = /filename\*?=(?:"([^"]+)"|([^;]+))/i.exec(header);
  const raw = match?.[1] ?? match?.[2];
  if (!raw) return null;
  const cleaned = raw
    .trim()
    .replace(/^UTF-8''/i, "")
    .replace(/[/\\]/g, "_")
    .replace(/^\.+/, "");
  return cleaned || null;
}

/**
 * GETs `path` (with optional query params), turns the response body into a
 * Blob, and triggers a browser download — used for the server-side export
 * endpoints (`/api/export/*`). No `Authorization` header: the browser
 * authenticates through oauth2-proxy's identity header, not a bearer token
 * (decision 8) — adding one here would be wrong and would not work.
 *
 * Prefers the filename the server sends via `Content-Disposition` over the
 * `filename` argument, so a caller's static guess never overrides the name
 * the API actually computed (e.g. one that embeds the requested date range).
 */
export async function apiDownload(
  path: string,
  params?: Record<string, string | number | undefined>,
  filename?: string,
): Promise<void> {
  const res = await fetch(buildUrl(path, { ...params, measured_only: "true" }));
  if (!res.ok) {
    throw new ApiError(res.status, await extractDetail(res));
  }
  const blob = await res.blob();
  const resolvedName =
    filenameFromContentDisposition(res.headers.get("Content-Disposition")) ??
    filename ??
    "download";
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = resolvedName;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  } finally {
    URL.revokeObjectURL(url);
  }
}
